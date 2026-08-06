"""Tests for tools/storage_bench.py (SPEC §5, D-011).

Two groups:

* **Pure tests** — encode/decode bijections, the tz restoration, and the
  round-trip *checker itself*. These need only pandas and run in CI, which
  deliberately does not install arcticdb (D-031).
* **Storage tests** — the real thing: write to a throwaway ArcticDB store
  under ``tmp_path``, read back, verify. Skipped when arcticdb is absent.

The load-bearing tests here are the **negative controls**
(``TestRoundTripCheckerCatchesCorruption``). D-011's invariant is that a
storage saving must never silently alter a price, a size or a timestamp; that
guarantee rests entirely on ``round_trip_report`` being able to *fail*. A
checker that always returns True would make every variant in the benchmark
look exactly round-trippable, which is the precise failure this suite exists
to make impossible. So each corruption a real encoding bug would produce —
one ULP on a price, a truncated timestamp, a flipped side, a narrowed dtype —
is injected and asserted to be caught.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.recorder import schemas as S  # noqa: E402
from tools import storage_bench as B  # noqa: E402

# Small frames: these tests check correctness, not throughput.
PERIODS = 40


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    """One indexed book frame, exactly as ArcticWriter would index it."""
    df = B.make_frames(PERIODS)[0]
    return B._indexed(df)


# --------------------------------------------------------------------------
# Pure tests: no arcticdb required.
# --------------------------------------------------------------------------


@pytest.mark.parametrize("variant", B.VARIANTS, ids=lambda v: v.name)
def test_encode_decode_is_a_bijection(variant, frame):
    """decode(encode(df)) == df, with ArcticDB out of the loop.

    Isolates the encoding from storage: if this fails, the candidate is
    mathematically lossy and no measurement of it is meaningful.
    """
    recovered = variant.decode(variant.encode(frame))
    recovered = recovered[list(frame.columns)]
    pd.testing.assert_frame_equal(frame, recovered, check_dtype=True, check_exact=True)


@pytest.mark.parametrize("variant", B.VARIANTS, ids=lambda v: v.name)
def test_encode_preserves_row_count(variant, frame):
    assert len(variant.encode(frame)) == len(frame)


def test_side_codes_cover_the_schema_values():
    """The int8/bool maps must cover exactly the sides the schema permits.

    Pinned against the schema rather than a literal, so widening BOOK_SCHEMA's
    side values (e.g. a venue adding a third) fails here instead of silently
    encoding the new value as NaN.
    """
    allowed = set()
    for check in S.BOOK_SCHEMA.columns[S.SIDE].checks:
        for value in (getattr(check, "statistics", None) or {}).values():
            if isinstance(value, (list, tuple, set, frozenset)):
                allowed |= set(value)
    assert allowed, "BOOK_SCHEMA side check no longer exposes its allowed values"
    assert allowed == set(B.SIDE_CODES)


def test_side_decode_inverts_side_codes():
    assert {B.SIDE_DECODE[v]: v for v in B.SIDE_DECODE} == B.SIDE_CODES


def test_restore_arctic_tz_is_lossless(frame):
    """Localizing a naive UTC column back is exactly inverse at ns resolution."""
    naive = frame.copy()
    for col in B._UTC_COLUMNS:
        naive[col] = naive[col].dt.tz_localize(None)
    restored = B.restore_arctic_tz(naive)
    for col in B._UTC_COLUMNS:
        assert np.array_equal(B._ns(frame[col]), B._ns(restored[col]))
        assert restored[col].dtype == frame[col].dtype


def test_restore_arctic_tz_leaves_tz_aware_columns_untouched(frame):
    """Idempotent: a frame that kept its tz must not be double-localized."""
    pd.testing.assert_frame_equal(frame, B.restore_arctic_tz(frame), check_dtype=True)


def test_round_trip_report_passes_on_an_untouched_frame(frame):
    ok, detail = B.round_trip_report(frame, frame, B._identity)
    assert ok, detail
    assert detail == "exact"


def test_round_trip_report_passes_on_the_tz_drop_arcticdb_actually_does(frame):
    """The documented baseline behaviour must not be reported as corruption."""
    as_arctic_returns_it = frame.copy()
    for col in B._UTC_COLUMNS:
        as_arctic_returns_it[col] = as_arctic_returns_it[col].dt.tz_localize(None)
    ok, detail = B.round_trip_report(frame, as_arctic_returns_it, B._identity)
    assert ok, detail


class TestRoundTripCheckerCatchesCorruption:
    """Negative controls: every one of these MUST be reported as a failure.

    Without these, ``round_trip_report`` returning True is not evidence of
    anything. Each case is a corruption a plausible encoding bug would cause.
    """

    def test_catches_one_ulp_price_change(self, frame):
        """The smallest representable change to a float64 price."""
        bad = frame.copy()
        bad[S.PRICE] = bad[S.PRICE].to_numpy().copy()
        bad.iloc[0, bad.columns.get_loc(S.PRICE)] = np.nextafter(
            frame[S.PRICE].iloc[0], np.inf
        )
        ok, detail = B.round_trip_report(frame, bad, B._identity)
        assert not ok, "a one-ULP price change was not caught"

    def test_catches_size_change(self, frame):
        bad = frame.copy()
        bad.iloc[0, bad.columns.get_loc(S.SIZE)] = frame[S.SIZE].iloc[0] + 1e-9
        ok, _ = B.round_trip_report(frame, bad, B._identity)
        assert not ok

    def test_catches_timestamp_truncated_to_microseconds(self, frame):
        """ns -> us truncation: the classic silent storage-precision loss."""
        bad = frame.copy()
        bad[S.EVENT_TS] = bad[S.EVENT_TS].dt.floor("us")
        shifted = frame.copy()
        shifted[S.EVENT_TS] = shifted[S.EVENT_TS] + pd.Timedelta(nanoseconds=500)
        ok, detail = B.round_trip_report(shifted, bad, B._identity)
        assert not ok, "a microsecond truncation was not caught"

    def test_catches_one_nanosecond_index_shift(self, frame):
        bad = frame.copy()
        bad.index = bad.index + pd.Timedelta(nanoseconds=1)
        ok, detail = B.round_trip_report(frame, bad, B._identity)
        assert not ok
        assert "index" in detail

    def test_catches_flipped_side(self, frame):
        """The exact failure a wrong bool/int8 code map would produce."""
        bad = frame.copy()
        bad[S.SIDE] = bad[S.SIDE].map({"bid": "ask", "ask": "bid"})
        ok, _ = B.round_trip_report(frame, bad, B._identity)
        assert not ok

    def test_catches_narrowed_float_dtype(self, frame):
        """float32 keeps the frame 'nearly' equal — and loses price precision."""
        bad = frame.copy()
        bad[S.PRICE] = bad[S.PRICE].astype(np.float32)
        ok, _ = B.round_trip_report(frame, bad, B._identity)
        assert not ok

    def test_catches_dropped_column_with_a_decoder_that_does_not_rebuild_it(self, frame):
        bad = frame.drop(columns=[S.EVENT_TS])
        ok, detail = B.round_trip_report(frame, bad, B._identity)
        assert not ok
        assert S.EVENT_TS in detail

    def test_catches_a_decoder_that_rebuilds_a_column_wrongly(self, frame):
        """A drop-and-rebuild variant whose rebuild is subtly wrong."""
        encoded = frame.drop(columns=[S.KNOWN_TS])

        def bad_decode(df: pd.DataFrame) -> pd.DataFrame:
            out = df.copy()
            out[S.KNOWN_TS] = out.index + pd.Timedelta(nanoseconds=1)
            return out

        ok, detail = B.round_trip_report(frame, encoded, bad_decode)
        assert not ok, "a wrong column rebuild was not caught"

    def test_catches_reordered_rows(self, frame):
        bad = frame.iloc[::-1]
        ok, _ = B.round_trip_report(frame, bad, B._identity)
        assert not ok


def test_format_table_withholds_size_for_a_failed_variant():
    """A variant that failed round-trip must never show a saving."""
    good = B.Measurement("baseline", "d", rows=100, round_trip_ok=True,
                         round_trip_detail="exact", data_bytes=1000)
    bad = B.Measurement("lossy", "d", rows=100, round_trip_ok=False,
                        round_trip_detail="price differs", data_bytes=1)
    table = B.format_table([good, bad])
    lossy_line = next(line for line in table.splitlines() if line.startswith("lossy"))
    assert "FAILED" in lossy_line
    assert "%" not in lossy_line, "a failed variant must not advertise a delta"
    assert "0.01" not in lossy_line


def test_format_table_flags_non_appendable_variants():
    m = B.Measurement("category", "d", rows=100, round_trip_ok=True,
                      round_trip_detail="exact", data_bytes=1000, appended=False)
    assert "NOT appendable" in B.format_table([m])


def test_variant_names_are_unique():
    names = [v.name for v in B.VARIANTS]
    assert len(names) == len(set(names))


def test_bench_writes_the_same_arctic_symbol_as_the_recorder():
    """The benchmark must model the real layout, not one of its own.

    Pinned against cornucopia/recorder/storage.py's ``{venue}.{symbol}``.
    """
    assert B._arctic_symbol("KRAKEN", "BTC/USD") == "KRAKEN.BTC/USD"


def test_make_frames_matches_the_finding_cardinality():
    """1 venue, 3 symbols, 2 sides — the cardinality the finding describes."""
    frames = B.make_frames(PERIODS)
    combined = pd.concat(frames, ignore_index=True)
    assert combined[S.VENUE].nunique() == 1
    assert combined[S.SYMBOL].nunique() == 3
    assert set(combined[S.SIDE].unique()) == set(B.SIDE_CODES)


def test_make_frames_are_schema_valid():
    for df in B.make_frames(PERIODS):
        S.validate(S.CHANNEL_BOOK, df)


def test_main_reports_cleanly_when_arcticdb_is_missing(monkeypatch, capsys):
    """CI has no arcticdb (D-031): the tool must say so, not traceback."""
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "arcticdb":
            raise ImportError("no arcticdb")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert B.main([]) == 2
    assert "arcticdb is not installed" in capsys.readouterr().out


# --------------------------------------------------------------------------
# Storage tests: real ArcticDB writes into tmp_path.
# --------------------------------------------------------------------------

try:  # a module-level importorskip would skip the pure tests above too
    import arcticdb  # noqa: F401

    HAS_ARCTICDB = True
except ImportError:  # pragma: no cover - depends on the installed environment
    HAS_ARCTICDB = False

requires_arcticdb = pytest.mark.skipif(
    not HAS_ARCTICDB,
    reason="arcticdb is a heavy native dep CI does not install (D-031)",
)


@pytest.fixture(scope="module")
def frames() -> list[pd.DataFrame]:
    return B.make_frames(PERIODS)


@requires_arcticdb
@pytest.mark.parametrize("variant", B.VARIANTS, ids=lambda v: v.name)
def test_variant_round_trips_through_a_real_arctic_store(variant, frames, tmp_path):
    """THE invariant (D-011): every candidate must survive storage exactly.

    Not a sampled check — ``measure_variant`` verifies every feed it wrote.
    """
    m = B.measure_variant(variant, frames, tmp_path, batch_rows=200)
    assert m.round_trip_ok, f"{variant.name} failed round-trip: {m.round_trip_detail}"
    assert m.round_trip_detail == "exact"


@requires_arcticdb
@pytest.mark.parametrize("variant", B.VARIANTS, ids=lambda v: v.name)
def test_variant_reports_positive_bytes_and_all_rows(variant, frames, tmp_path):
    m = B.measure_variant(variant, frames, tmp_path, batch_rows=200)
    assert m.rows == sum(len(f) for f in frames)
    assert m.data_bytes > 0 and m.total_bytes >= m.data_bytes
    assert m.bytes_per_row > 0
    assert m.file_bytes > 0


@requires_arcticdb
def test_categorical_columns_cannot_be_appended(tmp_path):
    """Pins the finding that disqualifies `category` for the live recorder.

    ArcticDB rejects appends to a symbol holding categorical columns, and the
    recorder's write path is append-only (cornucopia/recorder/storage.py). If
    a future ArcticDB lifts this, this test fails and the recommendation in
    the benchmark's notes should be revisited — which is why it asserts the
    behaviour rather than merely documenting it.
    """
    from arcticdb import Arctic

    lib = Arctic(f"lmdb://{tmp_path / 'cat'}").get_library("L", create_if_missing=True)
    df = B._indexed(B.make_frames(PERIODS)[0])
    encoded = B._enc_category(df)
    half = len(encoded) // 2
    lib.write("X", encoded.iloc[:half])
    with pytest.raises(Exception) as excinfo:
        lib.append("X", encoded.iloc[half:])
    assert "categorical" in str(excinfo.value).lower()


def test_category_variant_is_declared_non_appendable():
    """The declaration must match the measured ArcticDB behaviour above."""
    category = next(v for v in B.VARIANTS if v.name == "category")
    assert category.appendable is False
    assert category.note


@requires_arcticdb
def test_measure_variant_records_non_appendable_variants_honestly(frames, tmp_path):
    category = next(v for v in B.VARIANTS if v.name == "category")
    m = B.measure_variant(category, frames, tmp_path, batch_rows=200)
    assert m.appended is False
    assert "NOT appendable" in B.format_table([m])


@requires_arcticdb
def test_smaller_append_batches_cost_more_per_row(frames, tmp_path):
    """The benchmark's headline: segment count dominates column encoding.

    If this inverts, the batch-size conclusion in the report is wrong and the
    recommendation to compact must be re-derived.
    """
    sweep = B.measure_batch_sweep(frames, tmp_path, batch_sizes=(100, 1_000))
    small = next(m for b, m in sweep if b == 100)
    large = next(m for b, m in sweep if b == 1_000)
    assert small.round_trip_ok and large.round_trip_ok
    assert small.bytes_per_row > large.bytes_per_row


@requires_arcticdb
def test_compaction_shrinks_a_fragmented_store_without_changing_data(frames, tmp_path):
    """The remedy must save space AND still round-trip exactly.

    ``batch_rows`` is chosen so each feed lands well past ArcticDB's
    ``COMPACTION_MIN_SEGMENTS`` threshold; otherwise compaction refuses.
    """
    rows_per_feed = len(frames[0])
    batch = max(1, rows_per_feed // (B.COMPACTION_MIN_SEGMENTS + 20))
    before, after = B.measure_defragmented(frames, tmp_path, batch_rows=batch)
    assert before.round_trip_ok and after.round_trip_ok
    assert after.round_trip_detail == "exact"
    assert after.rows == before.rows
    assert after.bytes_per_row < before.bytes_per_row


@requires_arcticdb
def test_compaction_refuses_a_store_that_is_not_fragmented_enough(frames, tmp_path):
    """Guard the threshold explicitly rather than letting ArcticDB assert."""
    with pytest.raises(ValueError, match="will not compact"):
        B.measure_defragmented(frames, tmp_path, batch_rows=len(frames[0]))


@requires_arcticdb
def test_string_headroom_bounds_the_whole_prize(frames, tmp_path):
    """The finding's ceiling: deleting the strings outright is the best case.

    Also the positive control — a high-cardinality symbol must cost markedly
    more, which is what shows the per-segment string pool is already
    de-duplicating the low-cardinality columns.
    """
    head = B.measure_string_headroom(frames, tmp_path, batch_rows=200)
    base = head["baseline"].bytes_per_row
    assert head["deleted"].bytes_per_row < base
    assert head["high_cardinality"].bytes_per_row > base
    # The ceiling is small; the control is not. If this ever inverts, the
    # benchmark's central conclusion needs re-deriving.
    assert (base - head["deleted"].bytes_per_row) / base < 0.10
    assert (head["high_cardinality"].bytes_per_row - base) / base > 0.10


@requires_arcticdb
def test_destructive_probes_are_reported_as_failing_round_trip(frames, tmp_path):
    """They get sizes only because the gate was explicitly waived."""
    head = B.measure_string_headroom(frames, tmp_path, batch_rows=200)
    assert head["deleted"].round_trip_ok is False
    assert head["deleted"].data_bytes > 0


@requires_arcticdb
def test_round_trip_gate_is_on_by_default_and_withholds_sizes(frames, tmp_path):
    """A lossy variant measured normally must report NO size at all (D-011)."""
    lossy = B.Variant(
        name="lossy",
        description="drops side and never rebuilds it",
        encode=lambda df: df.drop(columns=[S.SIDE]),
        decode=B._identity,
    )
    m = B.measure_variant(lossy, frames, tmp_path, batch_rows=200)
    assert m.round_trip_ok is False
    assert m.data_bytes == 0 and m.total_bytes == 0
    assert "FAILED" in B.format_table([m])


@requires_arcticdb
def test_run_benchmark_end_to_end(tmp_path):
    res = B.run_benchmark(periods=PERIODS, batch_rows=200, tmp_path=tmp_path,
                          batch_sweep=False)
    assert len(res["variants"]) == len(B.VARIANTS)
    assert all(m.round_trip_ok for m in res["variants"])
    assert "baseline" in B.format_table(res["variants"])


@requires_arcticdb
def test_cli_runs(capsys):
    assert B.main(["--periods", "20", "--no-batch-sweep"]) == 0
    out = capsys.readouterr().out
    assert "baseline" in out and "round-trip" in out
