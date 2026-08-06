#!/usr/bin/env python3
"""Rolling-window archive tool for the ArcticDB recorder store (SPEC §5).

Copies recorded data older than a cutoff out of the live ArcticDB store into a
portable, compressed archive (one gzip-free zstd parquet file per chunk,
"shard", plus a JSON manifest per feed recording each shard's checksum and
row/time range). This is what makes a rolling-window store sustainable: old
data leaves the hot store without being lost.

Deletion is the dangerous half and is gated hard:

* With no flags this tool NEVER writes or deletes anything — it is a dry run
  that reports what WOULD be archived and an estimate of the live-store space
  that would be freed.
* ``--archive`` actually writes archive shards. It never touches the live
  store.
* ``--prune`` is the only flag that deletes from the live store, and it only
  ever deletes the longest verified-in-this-run contiguous prefix of a feed's
  archived shards, up to ``--cutoff``. Verification (checksum re-check +
  re-read + schema re-validation) always runs fresh inside ``--prune``,
  regardless of whether ``--verify`` was also passed — a shard's manifest
  record from a previous run is never trusted blindly. The first shard that
  fails verification stops the prefix there; nothing at or after it is
  deleted, and if the very first unpruned shard fails, nothing is deleted for
  that feed at all.
* Passing verification is necessary but **not sufficient** to delete. The
  prefix must also *cover* what it is about to remove: deletion runs from the
  beginning of time up to the prefix's end, so a manifest that is entirely
  intact but does not describe the whole store — an archive migrated off-box
  with its earliest records dropped, or two feeds sharing one directory — would
  otherwise take unarchived rows with it. Coverage is therefore checked against
  the live store itself before any delete.

Archiving is resumable: each feed's manifest records a watermark (the end of
its last shard), and every run only reads and writes what is not yet
archived. Shard files are written to a temp path and atomically renamed into
place, so a run interrupted mid-shard leaves no partial shard for the next
run to trip over.

Usage:
    python tools/archive_store.py --cutoff 2026-06-01                    # dry run
    python tools/archive_store.py --cutoff 2026-06-01 --archive          # write shards
    python tools/archive_store.py --cutoff 2026-06-01 --archive --prune  # archive then prune
    python tools/archive_store.py --verify                               # audit existing archive
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.recorder import schemas as S  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARCTIC_URI = f"lmdb://{REPO_ROOT / 'data' / 'arctic'}"
DEFAULT_ARCHIVE_DIR = REPO_ROOT / "data" / "archive"
DEFAULT_CHUNK_DAYS = 7.0

MANIFEST_FILENAME = "manifest.json"


# --- small timestamp / hashing helpers ---------------------------------


def _parse_cutoff(value: str) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _iso(ts: pd.Timestamp) -> str:
    return ts.isoformat()


def _fmt_ts_for_filename(ts: pd.Timestamp) -> str:
    # Full ns precision so two shards can never collide on a filename.
    return ts.strftime("%Y%m%dT%H%M%S") + f".{ts.microsecond:06d}{ts.nanosecond:03d}Z"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _restore_utc(df: pd.DataFrame) -> pd.DataFrame:
    """ArcticDB can hand back tz-naive datetimes even though everything was
    written tz-aware UTC (recorder/storage.py always indexes on aware UTC
    known_ts). Re-attaching UTC is lossless and required for cutoff math."""
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_datetime64_any_dtype(series) and getattr(series.dt, "tz", None) is None:
            df[col] = series.dt.tz_localize("UTC")
    if isinstance(df.index, pd.DatetimeIndex) and df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    return df


def _restore_ts(ts) -> Optional[pd.Timestamp]:
    if ts is None or pd.isna(ts):
        return None
    ts = pd.Timestamp(ts)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


# --- manifest model -------------------------------------------------------


@dataclass
class ShardRecord:
    file: str
    start_ts: str
    end_ts: str
    row_count: int
    sha256: str
    archived_at: str
    cutoff_at_archive: str
    pruned: bool = False
    pruned_at: Optional[str] = None


@dataclass
class FeedManifest:
    channel: str
    venue: str
    symbol: str
    arctic_symbol: str
    columns: List[str] = field(default_factory=list)
    shards: List[ShardRecord] = field(default_factory=list)


def _feed_dir(archive_dir: Path, channel: str, venue: str, symbol: str) -> Path:
    safe_venue = venue.replace("/", "_")
    safe_symbol = symbol.replace("/", "_")
    return Path(archive_dir) / channel / f"{safe_venue}__{safe_symbol}"


def _load_manifest(feed_dir: Path) -> Optional[FeedManifest]:
    path = feed_dir / MANIFEST_FILENAME
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    shards = [ShardRecord(**s) for s in data["shards"]]
    return FeedManifest(
        channel=data["channel"],
        venue=data["venue"],
        symbol=data["symbol"],
        arctic_symbol=data["arctic_symbol"],
        columns=data.get("columns", []),
        shards=shards,
    )


def _save_manifest(feed_dir: Path, manifest: FeedManifest) -> None:
    feed_dir.mkdir(parents=True, exist_ok=True)
    path = feed_dir / MANIFEST_FILENAME
    tmp = path.with_suffix(path.suffix + ".tmp")
    payload = {
        "channel": manifest.channel,
        "venue": manifest.venue,
        "symbol": manifest.symbol,
        "arctic_symbol": manifest.arctic_symbol,
        "columns": manifest.columns,
        "shards": [asdict(s) for s in manifest.shards],
    }
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _atomic_write_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_parquet(tmp, engine="pyarrow", compression="zstd", index=False)
    os.replace(tmp, path)


def _last_shard_end(manifest: FeedManifest) -> Optional[pd.Timestamp]:
    if not manifest.shards:
        return None
    return max(pd.Timestamp(s.end_ts) for s in manifest.shards)


# --- live store wrapper ----------------------------------------------------


class LiveStore:
    """Thin wrapper over the recorder's ArcticDB store — enumerate, read
    ranges, and (only under --prune) delete a verified prefix.

    ``arcticdb`` is imported lazily so this module — and everything except
    actually touching a store — imports cleanly on a machine without the
    native dependency, matching the lazy-import convention already used by
    ``cornucopia/recorder/storage.py`` and ``cornucopia/qc/arctic_reader.py``.
    """

    def __init__(self, arctic_uri: str) -> None:
        import arcticdb  # lazy: heavy native dep, only needed to touch a real store

        self._arctic = arcticdb.Arctic(arctic_uri)

    def has_channel(self, channel: str) -> bool:
        return self._arctic.has_library(channel)

    def feeds(self, channel: str) -> List[Tuple[str, str, str]]:
        if not self.has_channel(channel):
            return []
        lib = self._arctic[channel]
        out = []
        for arctic_symbol in lib.list_symbols():
            venue, _, symbol = arctic_symbol.partition(".")
            out.append((venue, symbol, arctic_symbol))
        return sorted(out)

    def description(self, channel: str, arctic_symbol: str) -> Optional[Tuple[pd.Timestamp, pd.Timestamp, int]]:
        """(min_known_ts, max_known_ts, row_count), or None if the feed is
        absent or currently empty (e.g. fully pruned already)."""
        lib = self._arctic[channel]
        if not lib.has_symbol(arctic_symbol):
            return None
        desc = lib.get_description(arctic_symbol)
        if not desc.row_count:
            return None
        lo, hi = desc.date_range
        lo, hi = _restore_ts(lo), _restore_ts(hi)
        if lo is None or hi is None:
            return None
        return lo, hi, int(desc.row_count)

    def read_range(self, channel: str, arctic_symbol: str, start: Optional[pd.Timestamp], end: pd.Timestamp) -> pd.DataFrame:
        lib = self._arctic[channel]
        result = lib.read(arctic_symbol, date_range=(start, end)).data
        return _restore_utc(result)

    def delete_through(self, channel: str, arctic_symbol: str, end_ts: pd.Timestamp) -> None:
        lib = self._arctic[channel]
        lib.delete_data_in_range(arctic_symbol, (None, end_ts))


# --- archiving --------------------------------------------------------


def plan_and_archive_feed(
    live: LiveStore,
    archive_dir: Path,
    channel: str,
    venue: str,
    symbol: str,
    arctic_symbol: str,
    cutoff: pd.Timestamp,
    chunk_days: float,
    *,
    write: bool,
) -> dict:
    """Archive (or, if ``write`` is False, merely measure) every not-yet-
    archived row with known_ts <= cutoff for one feed, in chunk_days-sized
    shards. Resumable: the feed's manifest watermark (its last shard's
    end_ts) picks up exactly where the previous run left off."""
    report = {
        "channel": channel,
        "venue": venue,
        "symbol": symbol,
        "rows_to_archive": 0,
        "bytes_estimate": 0,
        "shards_written": [],
    }

    desc = live.description(channel, arctic_symbol)
    if desc is None:
        return report
    feed_min, _feed_max, _row_count = desc
    if feed_min > cutoff:
        return report

    feed_dir = _feed_dir(archive_dir, channel, venue, symbol)
    manifest = _load_manifest(feed_dir) or FeedManifest(channel, venue, symbol, arctic_symbol)
    cursor = _last_shard_end(manifest)
    chunk_delta = pd.Timedelta(days=chunk_days)

    while True:
        if cursor is not None and cursor >= cutoff:
            break
        reference = cursor if cursor is not None else feed_min
        window_end = min(reference + chunk_delta, cutoff)
        if cursor is not None and window_end <= cursor:
            break

        raw = live.read_range(channel, arctic_symbol, cursor, window_end)
        if cursor is not None and not raw.empty:
            # date_range is inclusive at both ends; drop the row already
            # covered by the previous shard's end_ts rather than nudging the
            # query bound by an epsilon, which would silently drop any other
            # row sharing that exact known_ts (e.g. multiple book levels in
            # one snapshot).
            raw = raw[raw.index > cursor]

        if raw.empty:
            cursor = window_end
            continue

        start_ts = raw.index.min()
        end_ts = raw.index.max()
        row_count = len(raw)
        report["rows_to_archive"] += row_count
        report["bytes_estimate"] += int(raw.memory_usage(deep=True).sum())

        if write:
            flat = raw.reset_index(drop=True)
            fname = f"{_fmt_ts_for_filename(start_ts)}_{_fmt_ts_for_filename(end_ts)}.parquet"
            path = feed_dir / fname
            _atomic_write_parquet(flat, path)
            shard = ShardRecord(
                file=fname,
                start_ts=_iso(start_ts),
                end_ts=_iso(end_ts),
                row_count=row_count,
                sha256=_sha256_file(path),
                archived_at=_iso(pd.Timestamp.now(tz="UTC")),
                cutoff_at_archive=_iso(cutoff),
            )
            manifest.columns = list(flat.columns)
            manifest.shards.append(shard)
            _save_manifest(feed_dir, manifest)  # after every shard: resumable on interrupt
            report["shards_written"].append(fname)

        cursor = end_ts

    return report


# --- verification -------------------------------------------------------


def verify_shard(feed_dir: Path, manifest: FeedManifest, shard: ShardRecord) -> Tuple[bool, str]:
    """Re-read one archived shard from disk and confirm it matches its
    manifest record: file present, byte-identical (checksum), same row
    count and time range, and still schema-valid."""
    path = feed_dir / shard.file
    if not path.is_file():
        return False, f"archive file missing: {shard.file}"

    actual_hash = _sha256_file(path)
    if actual_hash != shard.sha256:
        return False, f"checksum mismatch (manifest {shard.sha256[:12]}…, file {actual_hash[:12]}…)"

    try:
        df = pd.read_parquet(path)
    except Exception as exc:  # noqa: BLE001 - any unreadable file is a verification failure
        return False, f"failed to read parquet: {exc}"

    if len(df) != shard.row_count:
        return False, f"row_count mismatch (manifest {shard.row_count}, file {len(df)})"

    if S.KNOWN_TS not in df.columns:
        return False, f"{S.KNOWN_TS!r} column missing from archived shard"

    actual_min = _restore_ts(df[S.KNOWN_TS].min())
    actual_max = _restore_ts(df[S.KNOWN_TS].max())
    if actual_min != pd.Timestamp(shard.start_ts) or actual_max != pd.Timestamp(shard.end_ts):
        return False, "start/end known_ts mismatch against manifest"

    try:
        S.validate(manifest.channel, df)
    except Exception as exc:  # noqa: BLE001 - schema drift is a verification failure
        return False, f"schema validation failed: {exc}"

    return True, "ok"


def verify_feed_shards(archive_dir: Path, channel: str, venue: str, symbol: str) -> List[Tuple[ShardRecord, bool, str]]:
    feed_dir = _feed_dir(archive_dir, channel, venue, symbol)
    manifest = _load_manifest(feed_dir)
    if manifest is None:
        return []
    ordered = sorted(manifest.shards, key=lambda s: s.start_ts)
    return [(shard, *verify_shard(feed_dir, manifest, shard)) for shard in ordered]


# --- pruning -------------------------------------------------------------


def _uncovered_live_rows(
    live: LiveStore,
    channel: str,
    arctic_symbol: str,
    prefix: List[ShardRecord],
) -> Optional[str]:
    """Return a refusal reason if any live row at or below the prefix's end is
    covered by no shard in the prefix, else None.

    Shards verifying is NOT the invariant that protects data. ``delete_through``
    deletes from the beginning of time, so what has to be true before deleting
    is that **every live row at or below prune_end sits inside a shard verified
    in this run** — a strictly stronger statement than "the shards I can see are
    intact". A manifest can be perfectly truthful about the shards it lists and
    still fail to describe the store: records get dropped when an archive is
    migrated off-box, and ``_feed_dir`` collapses ``/`` to ``_`` so two distinct
    feeds can share one manifest and one watermark. In both cases every shard
    verifies and the deletion still destroys rows held nowhere.

    Two things are checked, both cheap. The prefix must start at or before the
    oldest live row, and every gap between consecutive shards must be genuinely
    empty. Gaps are normal — the archiver skips windows with no data and leaves
    one — so a gap is not itself suspicious; a gap with rows *in* it means the
    manifest is not describing this store.
    """
    desc = live.description(channel, arctic_symbol)
    if desc is None:
        return None  # nothing live to delete; the caller's other guards apply
    feed_min = desc[0]

    first_start = pd.Timestamp(prefix[0].start_ts)
    if feed_min < first_start:
        return (
            f"live data begins at {_iso(feed_min)}, before the first archived shard "
            f"({_iso(first_start)}) — pruning would delete rows held in no archive"
        )

    prev_end = pd.Timestamp(prefix[0].end_ts)
    for shard in prefix[1:]:
        start_ts = pd.Timestamp(shard.start_ts)
        if start_ts > prev_end:
            span = live.read_range(channel, arctic_symbol, prev_end, start_ts)
            if not span.empty:
                # date_range is inclusive at both ends; the boundary rows belong
                # to the shards themselves, so only strictly-interior rows are
                # uncovered.
                span = span[(span.index > prev_end) & (span.index < start_ts)]
            if not span.empty:
                return (
                    f"{len(span)} live row(s) between {_iso(prev_end)} and "
                    f"{_iso(start_ts)} are covered by no archived shard"
                )
        prev_end = pd.Timestamp(shard.end_ts)
    return None


def prune_feed(
    live: LiveStore,
    archive_dir: Path,
    channel: str,
    venue: str,
    symbol: str,
    arctic_symbol: str,
    cutoff: pd.Timestamp,
) -> dict:
    """Delete from the live store the longest prefix of this feed's archived
    shards that (a) falls within cutoff, (b) is contiguous, (c) passes fresh
    verification in THIS call, and (d) demonstrably covers every live row it
    would delete. The first shard that fails verification (or breaks
    contiguity) stops the prefix there — nothing at or after it is ever
    deleted, and if the first unpruned shard fails, nothing is deleted for this
    feed at all this run. If the surviving prefix does not account for every
    live row below its end (see ``_uncovered_live_rows``), nothing is deleted
    either: an intact archive that does not describe the store is the case that
    destroys data quietly."""
    report = {
        "channel": channel,
        "venue": venue,
        "symbol": symbol,
        "pruned_through": None,
        "rows_deleted": 0,
        "refused_reason": None,
        "shard_results": [],
    }

    feed_dir = _feed_dir(archive_dir, channel, venue, symbol)
    manifest = _load_manifest(feed_dir)
    if manifest is None or not manifest.shards:
        report["refused_reason"] = "no archived shards for this feed"
        return report

    # `_feed_dir` collapses "/" to "_", so two distinct live feeds can resolve
    # to one manifest directory and thus to one watermark. The second feed then
    # archives nothing (the watermark says it is done) while the first feed's
    # shards vouch for deleting it. Their time ranges typically coincide, so
    # neither verification nor coverage catches it — only identity does. The
    # manifest already records which feed it belongs to; this makes it binding.
    if manifest.arctic_symbol != arctic_symbol:
        report["refused_reason"] = (
            f"manifest at {feed_dir} belongs to {manifest.arctic_symbol!r}, not "
            f"{arctic_symbol!r} — refusing to prune one feed against another's archive"
        )
        return report

    unpruned = sorted((s for s in manifest.shards if not s.pruned), key=lambda s: s.start_ts)
    if not unpruned:
        report["refused_reason"] = "all shards already pruned"
        return report

    verified_prefix: List[ShardRecord] = []
    prev_end: Optional[pd.Timestamp] = None
    for shard in unpruned:
        start_ts = pd.Timestamp(shard.start_ts)
        end_ts = pd.Timestamp(shard.end_ts)

        if end_ts > cutoff:
            break  # beyond the requested cutoff: not in scope this run, not verified, not pruned

        if prev_end is not None and start_ts <= prev_end:
            report["shard_results"].append((shard.file, False, "manifest gap/overlap: not contiguous"))
            break

        ok, reason = verify_shard(feed_dir, manifest, shard)
        report["shard_results"].append((shard.file, ok, reason))
        if not ok:
            break

        verified_prefix.append(shard)
        prev_end = end_ts

    if not verified_prefix:
        if report["refused_reason"] is None:
            report["refused_reason"] = "no shard verified within cutoff this run; refusing to prune"
        return report

    uncovered = _uncovered_live_rows(live, channel, arctic_symbol, verified_prefix)
    if uncovered:
        report["refused_reason"] = uncovered
        return report

    prune_end = pd.Timestamp(verified_prefix[-1].end_ts)
    live.delete_through(channel, arctic_symbol, prune_end)

    pruned_at = _iso(pd.Timestamp.now(tz="UTC"))
    for shard in verified_prefix:
        shard.pruned = True
        shard.pruned_at = pruned_at
    _save_manifest(feed_dir, manifest)

    report["pruned_through"] = _iso(prune_end)
    report["rows_deleted"] = sum(s.row_count for s in verified_prefix)
    return report


# --- CLI --------------------------------------------------------------


def _default_channels() -> List[str]:
    return sorted(S.SCHEMAS)


def _iter_live_feeds(live: LiveStore, channels: List[str]) -> Iterator[Tuple[str, str, str, str]]:
    for channel in channels:
        for venue, symbol, arctic_symbol in live.feeds(channel):
            yield channel, venue, symbol, arctic_symbol


def _iter_archived_feeds(archive_dir: Path, channels: List[str]) -> Iterator[Tuple[str, str, str, FeedManifest]]:
    for channel in channels:
        chan_dir = Path(archive_dir) / channel
        if not chan_dir.is_dir():
            continue
        for feed_dir in sorted(p for p in chan_dir.iterdir() if p.is_dir()):
            manifest = _load_manifest(feed_dir)
            if manifest is not None:
                yield channel, manifest.venue, manifest.symbol, manifest


def _print_archive_report(reports: List[dict], *, dry_run: bool) -> None:
    active = [r for r in reports if r["rows_to_archive"]]
    verb = "would archive" if dry_run else "archived"
    if not active:
        print(f"Nothing to archive (0 feeds have data at or before the cutoff not already archived).")
        return
    total_rows = sum(r["rows_to_archive"] for r in active)
    total_bytes = sum(r["bytes_estimate"] for r in active)
    for r in active:
        mb = r["bytes_estimate"] / (1024 * 1024)
        print(f"  {r['channel']}/{r['venue']}.{r['symbol']}: {verb} {r['rows_to_archive']} rows (~{mb:.2f} MB)")
    print(
        f"Total: {verb} {total_rows} rows across {len(active)} feed(s), "
        f"~{total_bytes / (1024 * 1024):.2f} MB estimated live-store space freed."
    )
    if dry_run:
        print("(dry run — nothing written; pass --archive to actually write shards)")


def _print_verify_results(label: str, results: List[Tuple[ShardRecord, bool, str]]) -> bool:
    any_failure = False
    for shard, ok, reason in results:
        status = "OK" if ok else "FAIL"
        print(f"  {status} {label}/{shard.file}: {reason}")
        if not ok:
            any_failure = True
    return any_failure


def _print_prune_report(reports: List[dict]) -> bool:
    any_failure = False
    acted = [r for r in reports if r["pruned_through"] or r["refused_reason"]]
    if not acted:
        print("Nothing to prune.")
        return False
    for r in acted:
        label = f"{r['channel']}/{r['venue']}.{r['symbol']}"
        for fname, ok, reason in r["shard_results"]:
            if not ok:
                print(f"  FAIL {label}/{fname}: {reason}")
                any_failure = True
        if r["pruned_through"]:
            print(f"  PRUNED {label}: deleted {r['rows_deleted']} rows through {r['pruned_through']}")
        elif r["refused_reason"]:
            print(f"  REFUSED {label}: {r['refused_reason']}")
            any_failure = True
    return any_failure


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--cutoff",
        required=True,
        help="Archive/prune data with known_ts <= this ISO date/datetime (naive values are treated as UTC)",
    )
    parser.add_argument("--arctic-uri", default=DEFAULT_ARCTIC_URI, help="ArcticDB URI of the live store")
    parser.add_argument("--archive-dir", default=str(DEFAULT_ARCHIVE_DIR), help="Destination directory for the archive")
    parser.add_argument(
        "--channel",
        action="append",
        dest="channels",
        choices=_default_channels(),
        help="Restrict to this channel (repeatable); default: every channel present in the store",
    )
    parser.add_argument("--chunk-days", type=float, default=DEFAULT_CHUNK_DAYS, help="Shard size in days (memory bound per read)")
    parser.add_argument("--archive", action="store_true", help="Actually write archive shards (default: dry run/report only)")
    parser.add_argument("--verify", action="store_true", help="Verify archive integrity (checksum + re-read + re-validate)")
    parser.add_argument(
        "--prune",
        action="store_true",
        help="Delete from the live store the verified-this-run archived prefix (never runs without fresh verification)",
    )
    return parser


def main(argv: List[str]) -> int:
    args = build_arg_parser().parse_args(argv)
    cutoff = _parse_cutoff(args.cutoff)
    archive_dir = Path(args.archive_dir)
    channels = args.channels or _default_channels()
    any_failure = False

    if args.verify and not args.archive and not args.prune:
        print(f"Verifying archive under {archive_dir} ...")
        for channel, venue, symbol, _manifest in _iter_archived_feeds(archive_dir, channels):
            results = verify_feed_shards(archive_dir, channel, venue, symbol)
            if _print_verify_results(f"{channel}/{venue}.{symbol}", results):
                any_failure = True
        return 1 if any_failure else 0

    live = LiveStore(args.arctic_uri)

    verb = "Archiving" if args.archive else "Dry run — scanning"
    print(f"{verb} data with known_ts <= {cutoff.isoformat()} ...")
    archive_reports = []
    for channel, venue, symbol, arctic_symbol in _iter_live_feeds(live, channels):
        archive_reports.append(
            plan_and_archive_feed(
                live, archive_dir, channel, venue, symbol, arctic_symbol, cutoff, args.chunk_days, write=args.archive
            )
        )
    _print_archive_report(archive_reports, dry_run=not args.archive)

    if args.archive and args.verify:
        print("Verifying newly-written archive ...")
        for r in archive_reports:
            if not r["shards_written"]:
                continue
            results = verify_feed_shards(archive_dir, r["channel"], r["venue"], r["symbol"])
            if _print_verify_results(f"{r['channel']}/{r['venue']}.{r['symbol']}", results):
                any_failure = True

    if args.prune:
        print("Pruning verified-this-run archived data from the live store ...")
        prune_reports = []
        for channel, venue, symbol, arctic_symbol in _iter_live_feeds(live, channels):
            prune_reports.append(prune_feed(live, archive_dir, channel, venue, symbol, arctic_symbol, cutoff))
        if _print_prune_report(prune_reports):
            any_failure = True

    return 1 if any_failure else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
