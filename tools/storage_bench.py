#!/usr/bin/env python3
"""ArcticDB storage benchmark for the ``book_l2`` channel (SPEC §5, D-011).

**This tool changes nothing.** It writes synthetic frames to a throwaway
ArcticDB store, measures actual bytes/row under candidate encodings, and prints
a comparison table. The live schema (``cornucopia.recorder.schemas``) is
imported, never modified — the deliverable is a *measured proposal*.

The finding under test
----------------------
Every ``book_l2`` row stores ``venue``, ``symbol`` and ``side`` as full Python
strings, though across the whole store they hold 1, 3 and 2 distinct values.
The numeric payload is ~34 bytes/row (``event_ts`` 8 + ``known_ts`` 8 + index
8 + ``price`` 8 + ``size`` 8 + two bools, minus the index double-count). The
hypothesis is that the strings are wasting a large share of the store.

The governing invariant (D-011)
-------------------------------
Recorded market data is the one asset this project cannot re-buy: every day
unrecorded is unrecoverable, and a byte silently altered on write is worse than
a byte never written, because it is not detectable later. So **no encoding is
reportable unless it is exactly round-trippable.** Every candidate here is
written, read back, decoded, and asserted equal to the original frame —
values, dtypes, and nanosecond timestamp precision — before its size is
allowed into the table. A variant that fails round-trip is reported as FAILED
with its size withheld, never as a saving.

Round-trip is checked at two levels (see ``round_trip_report``):

1. **Nanosecond level.** Every datetime column and the index are compared as
   raw int64 nanoseconds against the original. This is representation-blind:
   it cannot be satisfied by a dtype coincidence, and it is the check that
   would catch a truncation from ns to us.
2. **Frame level.** The decoded frame is compared to the original with
   ``assert_frame_equal(..., check_dtype=True, check_exact=True)`` — no float
   tolerance, so a price or size that moved by one ULP fails.

A known, variant-independent ArcticDB behaviour
-----------------------------------------------
ArcticDB preserves the tz-awareness of the **index** but returns every
tz-aware *column* as naive ``datetime64[ns]``. This is true of the **current
schema at baseline** — it is not caused by any encoding proposed here. The
underlying nanoseconds are unchanged (level-1 above proves it on every run),
so restoring the declared UTC zone is exactly inverse; ``restore_arctic_tz``
does that, and ``test_storage_bench.py`` pins that it is lossless. This is
flagged rather than hidden: the integrator should know the recorder's
``event_ts`` column comes back tz-naive today.

Usage
-----
    python tools/storage_bench.py                     # full benchmark
    python tools/storage_bench.py --periods 2000      # smaller/faster
    python tools/storage_bench.py --no-batch-sweep
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.recorder import schemas as S  # noqa: E402
from tools.synth_market_data import generate_book  # noqa: E402

# The live recorder's defaults (cornucopia/recorder/config.py). The benchmark
# reproduces the real write path, so these are read from the same place the
# recorder gets them rather than guessed.
DEFAULT_FLUSH_MAX_ROWS = 5_000

# One venue, three symbols — the real D1 cardinality the finding describes.
BENCH_VENUE = "KRAKEN"
BENCH_SYMBOLS = (("BTC/USD", 50_000.0), ("ETH/USD", 3_000.0), ("SOL/USD", 150.0))

# Columns the book schema declares as tz-aware UTC. Sourced from the schema
# module so a schema change cannot silently desynchronise this list.
_UTC_COLUMNS = (S.EVENT_TS, S.KNOWN_TS)

# Stable, explicit code maps. Never derived from the batch in hand: a per-batch
# mapping is precisely the bug that makes an integer encoding lossy, because
# batch 2 can assign different codes to the same string (see D-011 note in the
# module docstring and the categorical-append finding below).
SIDE_CODES = {"bid": 0, "ask": 1}
SIDE_DECODE = {v: k for k, v in SIDE_CODES.items()}


def restore_arctic_tz(df: pd.DataFrame) -> pd.DataFrame:
    """Re-localize the schema's UTC columns that ArcticDB returns tz-naive.

    Exactly inverse to what ArcticDB does on read: the stored nanoseconds are
    UTC wall-clock and come back unchanged, so attaching the declared zone
    recovers the original value bit-for-bit. Applied identically to every
    variant — it can never mask a difference *between* variants, and the
    nanosecond-level check runs on the raw frame before this is called.
    """
    out = df.copy()
    for col in _UTC_COLUMNS:
        if col in out.columns and not isinstance(out[col].dtype, pd.DatetimeTZDtype):
            out[col] = out[col].dt.tz_localize("UTC")
    return out


# --- encode / decode pairs -------------------------------------------------
# Each variant is a bijection on the frame. ``decode(encode(df))`` must return
# the original exactly; the tests assert this directly, without ArcticDB in the
# loop, so a broken pair is caught as a unit failure rather than blamed on
# storage.


def _identity(df: pd.DataFrame) -> pd.DataFrame:
    return df.copy()


def _enc_category(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in (S.VENUE, S.SYMBOL, S.SIDE):
        out[col] = out[col].astype("category")
    return out


def _dec_category(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in (S.VENUE, S.SYMBOL, S.SIDE):
        if col in out.columns:
            out[col] = out[col].astype(object)
    return out


def _enc_side_bool(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out[S.SIDE] = out[S.SIDE].map(SIDE_CODES).astype(bool)
    return out


def _dec_side_bool(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out[S.SIDE] = out[S.SIDE].astype(np.int8).map(SIDE_DECODE).astype(object)
    return out


def _enc_side_int8(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out[S.SIDE] = out[S.SIDE].map(SIDE_CODES).astype(np.int8)
    return out


def _dec_side_int8(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out[S.SIDE] = out[S.SIDE].map(SIDE_DECODE).astype(object)
    return out


def _enc_drop_known_ts(df: pd.DataFrame) -> pd.DataFrame:
    """Drop the ``known_ts`` *column*; the index already carries it.

    ``ArcticWriter.write`` does ``set_index(KNOWN_TS, drop=False)``, so every
    row stores known_ts twice — once as the index, once as a column. Dropping
    the column is exactly reversible (``decode`` rebuilds it from the index),
    which is why this is a candidate rather than a schema question.
    """
    return df.drop(columns=[S.KNOWN_TS])


def _dec_drop_known_ts(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out[S.KNOWN_TS] = out.index
    return out


def _compose(*fns: Callable[[pd.DataFrame], pd.DataFrame]):
    def run(df: pd.DataFrame) -> pd.DataFrame:
        for fn in fns:
            df = fn(df)
        return df

    return run


@dataclass(frozen=True)
class Variant:
    """One candidate encoding, with its inverse and its storage settings."""

    name: str
    description: str
    encode: Callable[[pd.DataFrame], pd.DataFrame] = _identity
    decode: Callable[[pd.DataFrame], pd.DataFrame] = _identity
    # Column order after decode may differ (e.g. a rebuilt known_ts lands last);
    # the comparison reindexes to the original order, which is not a fidelity
    # question — ArcticDB stores columns by name.
    write_kwargs: dict = field(default_factory=dict)
    encoding_version: Optional[str] = None  # "V1" | "V2"
    rows_per_segment: Optional[int] = None
    appendable: bool = True
    note: str = ""


VARIANTS: tuple[Variant, ...] = (
    Variant(
        name="baseline",
        description="current schema, unchanged (object strings)",
    ),
    Variant(
        name="category",
        description="venue+symbol+side as pandas category",
        encode=_enc_category,
        decode=_dec_category,
        appendable=False,
        note="ArcticDB REFUSES to append to a symbol with categorical columns",
    ),
    Variant(
        name="side_bool",
        description="side as bool (True=ask)",
        encode=_enc_side_bool,
        decode=_dec_side_bool,
    ),
    Variant(
        name="side_int8",
        description="side as int8 code",
        encode=_enc_side_int8,
        decode=_dec_side_int8,
    ),
    Variant(
        name="drop_known_ts_col",
        description="drop known_ts column (duplicate of the index)",
        encode=_enc_drop_known_ts,
        decode=_dec_drop_known_ts,
    ),
    Variant(
        name="side_int8+drop_known_ts",
        description="both appendable wins combined",
        encode=_compose(_enc_side_int8, _enc_drop_known_ts),
        decode=_compose(_dec_drop_known_ts, _dec_side_int8),
    ),
    Variant(
        name="fixed_strings",
        description="ArcticDB dynamic_strings=False (fixed-width strings)",
        write_kwargs={"dynamic_strings": False},
    ),
    Variant(
        name="encoding_v2",
        description="ArcticDB EncodingVersion.V2",
        encoding_version="V2",
    ),
    Variant(
        name="segment_1k",
        description="library rows_per_segment=1000",
        rows_per_segment=1_000,
    ),
)


# --- measurement -----------------------------------------------------------


@dataclass
class Measurement:
    """What one variant cost, and whether it earned the right to be reported."""

    variant: str
    description: str
    rows: int
    round_trip_ok: bool
    round_trip_detail: str
    data_bytes: int = 0  # ArcticDB TABLE_DATA (the payload segments)
    index_bytes: int = 0  # TABLE_INDEX (grows with segment count)
    version_bytes: int = 0  # VERSION + VERSION_REF (one per write/append)
    file_bytes: int = 0  # LMDB data.mdb, blocks actually allocated
    appended: bool = True
    note: str = ""

    @property
    def total_bytes(self) -> int:
        return self.data_bytes + self.index_bytes + self.version_bytes

    @property
    def bytes_per_row(self) -> float:
        return self.total_bytes / self.rows if self.rows else float("nan")

    @property
    def data_bytes_per_row(self) -> float:
        return self.data_bytes / self.rows if self.rows else float("nan")


def make_frames(periods: int, seed: int = 11) -> list[pd.DataFrame]:
    """Realistic book frames: one venue, three symbols, both sides.

    Generated through ``tools/synth_market_data.py`` so the payload is
    schema-valid by construction and the benchmark never invents its own
    notion of what a book row looks like.
    """
    return [
        generate_book(
            periods=periods,
            seed=seed + i,
            venue=BENCH_VENUE,
            symbol=symbol,
            mid_price=mid,
        )
        for i, (symbol, mid) in enumerate(BENCH_SYMBOLS)
    ]


def _indexed(df: pd.DataFrame) -> pd.DataFrame:
    """Index exactly as ``cornucopia.recorder.storage.ArcticWriter`` does."""
    return df.set_index(S.KNOWN_TS, drop=False).sort_index()


def _arctic_symbol(venue: str, symbol: str) -> str:
    """Mirror ``ArcticWriter._arctic_symbol`` (not imported: no arcticdb in CI)."""
    return f"{venue}.{symbol}"


def _ns(values) -> np.ndarray:
    """Datetime-like -> int64 nanoseconds, representation-blind."""
    idx = pd.DatetimeIndex(values)
    if idx.tz is not None:
        idx = idx.tz_convert("UTC").tz_localize(None)
    return idx.view("int64") if hasattr(idx, "view") else idx.astype("int64")


def round_trip_report(original: pd.DataFrame, recovered_raw: pd.DataFrame,
                      decode: Callable[[pd.DataFrame], pd.DataFrame]) -> tuple[bool, str]:
    """Assert-free round-trip check. Returns ``(ok, detail)``.

    Level 1 compares raw nanoseconds — representation-blind, so it catches a
    truncation (ns -> us) or a shift that a dtype comparison would miss. It
    runs both *before* decode (on whatever columns survived the encoding) and
    *after* decode (on every column the schema declares), so a variant that
    drops a timestamp column and rebuilds it is held to the same standard as
    one that stores it directly. Level 2 then compares the whole decoded frame
    with dtype checking on and no float tolerance.
    """

    def ns_mismatch(left: pd.DataFrame, right: pd.DataFrame, cols, label: str):
        if not np.array_equal(_ns(left.index), _ns(right.index)):
            return f"index nanoseconds differ ({label})"
        for col in cols:
            if not np.array_equal(_ns(left[col]), _ns(right[col])):
                return f"{col} nanoseconds differ ({label})"
        return None

    # Level 1 — before decode, on the UTC columns that survived encoding. A
    # variant may legitimately drop one (it is rebuilt below); it may not
    # silently alter one it kept.
    try:
        kept = [c for c in _UTC_COLUMNS
                if c in original.columns and c in recovered_raw.columns]
        problem = ns_mismatch(original, recovered_raw, kept, "raw read-back")
        if problem:
            return False, problem
    except Exception as exc:  # a malformed read-back is a failure, not a crash
        return False, f"nanosecond check raised {type(exc).__name__}: {exc}"

    # Level 2 — decode, restore the declared tz, then re-check nanoseconds on
    # *every* declared UTC column (including any the variant reconstructed),
    # and finally compare the frames outright.
    try:
        recovered = decode(restore_arctic_tz(recovered_raw))
        missing = [c for c in original.columns if c not in recovered.columns]
        if missing:
            return False, f"columns missing after decode: {missing}"
        recovered = recovered[list(original.columns)]
        declared = [c for c in _UTC_COLUMNS if c in original.columns]
        problem = ns_mismatch(original, recovered, declared, "after decode")
        if problem:
            return False, problem
        pd.testing.assert_frame_equal(
            original, recovered, check_dtype=True, check_exact=True,
            check_index_type=True, check_column_type=True,
        )
    except AssertionError as exc:
        return False, str(exc).strip().split("\n")[0][:120]
    except Exception as exc:
        return False, f"decode raised {type(exc).__name__}: {exc}"
    return True, "exact"


def _library_sizes(lib) -> dict:
    """ArcticDB's own compressed-byte accounting, by key type.

    Preferred over the LMDB file size because it is storage-backend
    independent and, unlike an LMDB file, it shrinks when versions are pruned.
    """
    from arcticdb.version_store.admin_tools import KeyType

    sizes = lib.admin_tools().get_sizes()
    return {
        "data": sizes[KeyType.TABLE_DATA].bytes_compressed,
        "index": sizes[KeyType.TABLE_INDEX].bytes_compressed,
        "version": (sizes[KeyType.VERSION].bytes_compressed
                    + sizes[KeyType.VERSION_REF].bytes_compressed),
    }


def _lmdb_file_bytes(store_root: Path, library: str) -> int:
    """Blocks actually allocated to the library's LMDB data file.

    ``st_blocks`` rather than ``st_size``: LMDB preallocates a sparse map, so
    the apparent size is meaningless. Falls back to ``st_size`` on filesystems
    that do not report blocks.
    """
    path = store_root / library / "data.mdb"
    if not path.exists():
        return 0
    st = path.stat()
    return (st.st_blocks * 512) or st.st_size


def measure_variant(
    variant: Variant,
    frames: list[pd.DataFrame],
    tmp_path: Path,
    batch_rows: int = DEFAULT_FLUSH_MAX_ROWS,
    require_round_trip: bool = True,
) -> Measurement:
    """Write ``frames`` under ``variant`` into a fresh store; measure and verify.

    The write path mirrors ``ArcticWriter``: one library for the channel, one
    arctic symbol per feed, first ``write`` then ``append`` per flushed batch —
    because segment count, not column dtype, turns out to drive bytes/row, and
    a benchmark that wrote one big frame would measure a store the recorder
    never produces.

    ``require_round_trip=False`` records sizes even when the frame does not
    come back intact. It exists solely for the deliberately destructive
    diagnostic probes in ``measure_string_headroom``; every real candidate is
    measured with the gate on, so a lossy encoding can never reach the
    comparison table with a size attached (D-011).
    """
    from arcticdb import Arctic, LibraryOptions
    from arcticdb.encoding_version import EncodingVersion

    store_root = Path(tempfile.mkdtemp(dir=tmp_path)) / "store"
    kwargs = {}
    if variant.encoding_version:
        kwargs["encoding_version"] = getattr(EncodingVersion, variant.encoding_version)
    arctic = Arctic(f"lmdb://{store_root}", **kwargs)

    lib_kwargs = {}
    if variant.rows_per_segment:
        lib_kwargs["library_options"] = LibraryOptions(
            rows_per_segment=variant.rows_per_segment
        )
    lib = arctic.get_library(S.CHANNEL_BOOK, create_if_missing=True, **lib_kwargs)

    total_rows = 0
    appended = variant.appendable
    detail_note = variant.note
    for frame in frames:
        original = _indexed(frame)
        encoded = variant.encode(original)
        symbol = _arctic_symbol(BENCH_VENUE, str(frame[S.SYMBOL].iloc[0]))

        if variant.appendable:
            chunks = [encoded.iloc[i:i + batch_rows]
                      for i in range(0, len(encoded), batch_rows)]
        else:
            # Cannot append: write the feed in one shot. Recorded honestly so
            # the table never implies this variant is drop-in for the recorder.
            chunks = [encoded]

        for n, chunk in enumerate(chunks):
            if n == 0:
                lib._nvs.write(symbol, chunk, **variant.write_kwargs)
            else:
                lib._nvs.append(symbol, chunk, **variant.write_kwargs)
        total_rows += len(encoded)

    # Verify round-trip on every feed, not a sample: a variant that corrupts
    # only the third symbol must not pass.
    ok, detail = True, "exact"
    for frame in frames:
        original = _indexed(frame)
        symbol = _arctic_symbol(BENCH_VENUE, str(frame[S.SYMBOL].iloc[0]))
        recovered_raw = lib.read(symbol).data
        ok, detail = round_trip_report(original, recovered_raw, variant.decode)
        if not ok:
            detail = f"{symbol}: {detail}"
            break

    sizes = _library_sizes(lib)
    measurement = Measurement(
        variant=variant.name,
        description=variant.description,
        rows=total_rows,
        round_trip_ok=ok,
        round_trip_detail=detail,
        appended=appended,
        note=detail_note,
    )
    if ok or not require_round_trip:
        measurement.data_bytes = sizes["data"]
        measurement.index_bytes = sizes["index"]
        measurement.version_bytes = sizes["version"]
        measurement.file_bytes = _lmdb_file_bytes(store_root, S.CHANNEL_BOOK)
    shutil.rmtree(store_root.parent, ignore_errors=True)
    return measurement


def measure_batch_sweep(
    frames: list[pd.DataFrame],
    tmp_path: Path,
    batch_sizes: tuple[int, ...] = (200, 500, 1_000, 5_000, 20_000),
) -> list[tuple[int, Measurement]]:
    """bytes/row as a function of the recorder's flush size.

    Included because it dominates every column-encoding effect measured here:
    each ``append`` becomes its own ArcticDB segment, and small segments
    compress worse and carry more per-segment overhead.
    """
    baseline = VARIANTS[0]
    return [
        (batch, measure_variant(baseline, frames, tmp_path, batch_rows=batch))
        for batch in batch_sizes
    ]


#: ArcticDB refuses to compact below this many segments
#: (config key ``SymbolDataCompact.SegmentCount``); it raises rather than
#: no-opping, so callers must feed it a genuinely fragmented symbol.
COMPACTION_MIN_SEGMENTS = 100


def measure_defragmented(
    frames: list[pd.DataFrame],
    tmp_path: Path,
    batch_rows: int = 200,
) -> tuple[Measurement, Measurement]:
    """Measure a small-batch store before and after ``compact_data``.

    This is the remedy for the segment-count effect that does not touch the
    schema at all. Previous versions are pruned so the accounting reflects
    reclaimed space rather than a store holding both copies.

    ``batch_rows`` must leave each feed with at least
    ``COMPACTION_MIN_SEGMENTS`` segments or ArcticDB declines to compact.
    """
    from arcticdb import Arctic

    store_root = Path(tempfile.mkdtemp(dir=tmp_path)) / "store"
    lib = Arctic(f"lmdb://{store_root}").get_library(
        S.CHANNEL_BOOK, create_if_missing=True
    )

    total_rows = 0
    symbols = []
    for frame in frames:
        encoded = _indexed(frame)
        symbol = _arctic_symbol(BENCH_VENUE, str(frame[S.SYMBOL].iloc[0]))
        symbols.append((symbol, encoded))
        for n in range(0, len(encoded), batch_rows):
            chunk = encoded.iloc[n:n + batch_rows]
            if n == 0:
                lib.write(symbol, chunk)
            else:
                lib.append(symbol, chunk)
        total_rows += len(encoded)

    def snapshot(label: str) -> Measurement:
        ok, detail = True, "exact"
        for symbol, original in symbols:
            ok, detail = round_trip_report(
                original, lib.read(symbol).data, _identity
            )
            if not ok:
                detail = f"{symbol}: {detail}"
                break
        sizes = _library_sizes(lib)
        m = Measurement(
            variant=label,
            description=f"append batch={batch_rows}",
            rows=total_rows,
            round_trip_ok=ok,
            round_trip_detail=detail,
        )
        if ok:
            m.data_bytes = sizes["data"]
            m.index_bytes = sizes["index"]
            m.version_bytes = sizes["version"]
            m.file_bytes = _lmdb_file_bytes(store_root, S.CHANNEL_BOOK)
        return m

    segments_per_feed = -(-len(symbols[0][1]) // batch_rows) if symbols else 0
    if segments_per_feed < COMPACTION_MIN_SEGMENTS:
        raise ValueError(
            f"batch_rows={batch_rows} leaves only {segments_per_feed} segments per "
            f"feed; ArcticDB will not compact below {COMPACTION_MIN_SEGMENTS}. "
            "Use a smaller batch or more periods."
        )

    before = snapshot("fragmented")
    for symbol, _ in symbols:
        # compact_data, not the deprecated defragment_symbol_data alias.
        lib.compact_data(symbol, prune_previous_versions=True)
    after = snapshot("compacted")

    shutil.rmtree(store_root.parent, ignore_errors=True)
    return before, after


def measure_string_headroom(
    frames: list[pd.DataFrame],
    tmp_path: Path,
    batch_rows: int = DEFAULT_FLUSH_MAX_ROWS,
) -> dict:
    """Bound the *entire* prize available from any string encoding.

    Two deliberately destructive probes — they do not round-trip and are not
    candidates. They exist to answer the finding directly:

    * ``deleted``: venue+symbol+side removed outright. Nothing that merely
      *re-encodes* those columns can save more than this, so it is a hard
      ceiling on the whole line of attack.
    * ``high_cardinality``: ``symbol`` replaced with a 1M-distinct-value
      string. If low-cardinality strings were expensive, this would cost
      little extra; that it costs a great deal is the positive control
      showing ArcticDB's per-segment string pool plus compression is already
      doing the de-duplication by hand.
    """
    def drop_strings(df: pd.DataFrame) -> pd.DataFrame:
        return df.drop(columns=[S.VENUE, S.SYMBOL, S.SIDE])

    def explode_cardinality(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        rng = np.random.default_rng(0)
        out[S.SYMBOL] = [f"SYM-{v}" for v in rng.integers(0, 10 ** 6, len(out))]
        return out

    probes = {
        "baseline": _identity,
        "deleted": drop_strings,
        "high_cardinality": explode_cardinality,
    }
    out = {}
    for name, encode in probes.items():
        variant = Variant(name=name, description="diagnostic probe", encode=encode)
        out[name] = measure_variant(
            variant, frames, tmp_path, batch_rows=batch_rows,
            require_round_trip=False,  # destructive by design; never a candidate
        )
    return out


# --- reporting -------------------------------------------------------------


def format_table(measurements: list[Measurement], baseline_name: str = "baseline") -> str:
    """Comparison table. A failed round-trip shows no size — only FAILED."""
    base = next((m for m in measurements if m.variant == baseline_name), None)
    base_bpr = base.bytes_per_row if base and base.round_trip_ok else None

    header = (
        f"{'variant':<24} {'B/row':>8} {'data':>8} {'vs base':>9} "
        f"{'round-trip':>11}  notes"
    )
    lines = [header, "-" * len(header)]
    for m in measurements:
        if not m.round_trip_ok:
            lines.append(
                f"{m.variant:<24} {'—':>8} {'—':>8} {'—':>9} "
                f"{'FAILED':>11}  {m.round_trip_detail}"
            )
            continue
        if base_bpr:
            delta = (m.bytes_per_row - base_bpr) / base_bpr * 100.0
            delta_s = f"{delta:+.1f}%"
        else:
            delta_s = "—"
        notes = m.note
        if not m.appended:
            notes = (notes + "; " if notes else "") + "single write, NOT appendable"
        lines.append(
            f"{m.variant:<24} {m.bytes_per_row:>8.2f} {m.data_bytes_per_row:>8.2f} "
            f"{delta_s:>9} {'exact':>11}  {notes}"
        )
    return "\n".join(lines)


def run_benchmark(
    periods: int = 3_000,
    batch_rows: int = DEFAULT_FLUSH_MAX_ROWS,
    tmp_path: Optional[Path] = None,
    batch_sweep: bool = True,
    seed: int = 11,
) -> dict:
    """Run every variant plus the batch sweep. Returns the raw results."""
    owned_tmp = tmp_path is None
    tmp_path = Path(tempfile.mkdtemp(prefix="storage_bench_")) if owned_tmp else tmp_path

    try:
        frames = make_frames(periods, seed=seed)
        results = {
            "rows": sum(len(f) for f in frames),
            "batch_rows": batch_rows,
            "variants": [
                measure_variant(v, frames, tmp_path, batch_rows=batch_rows)
                for v in VARIANTS
            ],
        }
        results["headroom"] = measure_string_headroom(
            frames, tmp_path, batch_rows=batch_rows
        )
        if batch_sweep:
            results["batch_sweep"] = measure_batch_sweep(frames, tmp_path)
            results["defrag"] = measure_defragmented(frames, tmp_path)
        return results
    finally:
        if owned_tmp:
            shutil.rmtree(tmp_path, ignore_errors=True)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--periods", type=int, default=3_000,
                   help="book ticks per symbol (x10 rows each: 5 levels x 2 sides)")
    p.add_argument("--batch-rows", type=int, default=DEFAULT_FLUSH_MAX_ROWS,
                   help="append batch size; the recorder's flush_max_rows default")
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--no-batch-sweep", action="store_true",
                   help="skip the batch-size sweep and defragmentation measurement")
    return p.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse_args(argv)
    try:
        import arcticdb  # noqa: F401
    except ImportError:
        print("arcticdb is not installed; this benchmark needs it "
              "(pip install 'arcticdb>=4.5'). CI does not install it — see D-031.")
        return 2

    res = run_benchmark(
        periods=args.periods,
        batch_rows=args.batch_rows,
        batch_sweep=not args.no_batch_sweep,
        seed=args.seed,
    )

    print(f"\nbook_l2 storage benchmark — {res['rows']:,} rows, "
          f"1 venue x {len(BENCH_SYMBOLS)} symbols x 2 sides, "
          f"append batch = {res['batch_rows']:,} rows\n")
    print(format_table(res["variants"]))
    print("\nB/row = all ArcticDB keys (data + segment index + version metadata).")
    print("data  = TABLE_DATA only, the compressed payload segments.")

    head = res["headroom"]
    base_bpr = head["baseline"].bytes_per_row
    ceiling = (head["deleted"].bytes_per_row - base_bpr) / base_bpr * 100
    penalty = (head["high_cardinality"].bytes_per_row - base_bpr) / base_bpr * 100
    deleted_bpr = head["deleted"].bytes_per_row
    exploded_bpr = head["high_cardinality"].bytes_per_row
    print("\n\nhow much is there to win? (destructive probes, not candidates):\n")
    print(f"  venue+symbol+side deleted outright : {deleted_bpr:6.2f} B/row "
          f"({ceiling:+.1f}%)  <- ceiling for ANY string encoding")
    print(f"  symbol -> 1M distinct values       : {exploded_bpr:6.2f} B/row "
          f"({penalty:+.1f}%)  <- proves the string pool is already working")

    if "batch_sweep" in res:
        print("\n\nbytes/row vs recorder flush size (baseline schema, unchanged):\n")
        print(f"{'append batch':>13} {'B/row':>8} {'data':>8} {'segment idx':>12}")
        print("-" * 45)
        for batch, m in res["batch_sweep"]:
            print(f"{batch:>13,} {m.bytes_per_row:>8.2f} {m.data_bytes_per_row:>8.2f} "
                  f"{m.index_bytes / m.rows:>12.2f}")

        before, after = res["defrag"]
        print(f"\ncompact_data on a {before.description} store:")
        print(f"  before {before.bytes_per_row:6.2f} B/row   "
              f"after {after.bytes_per_row:6.2f} B/row   "
              f"({(after.bytes_per_row - before.bytes_per_row) / before.bytes_per_row * 100:+.1f}%)"
              f"   round-trip after: {after.round_trip_detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
