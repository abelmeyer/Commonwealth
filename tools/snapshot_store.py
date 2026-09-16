"""Copy the recorder's ArcticDB store into a fresh, consistent store (D-172).

Why a tool and not ``rsync``: the recorder's store is LMDB with a live writer.
Copying its files while the recorder appends can produce a torn copy that
opens fine and is silently missing pages — and the honest-empty rule says a
tape that cannot be read must never look like a tape with nothing in it.
Reading through ArcticDB instead gives a consistent view per read, and
writing each feed once into a *fresh* store gives a destination with one
version per symbol (D-094: versions, not data, are what made the live store
20 GB), so the copy is also far smaller than the original.

Where it runs: on the recorder node (the droplet), which is the only machine
that holds the live store. The destination directory is then ``rsync``-safe
because nothing writes to it, and the home node pulls it down to run the
funnel against a tape it could not otherwise see. Memory is bounded by
``--chunk-hours``: the droplet has 1 GB and no swap, and the recorder must
not be the process the kernel chooses to kill.

Every feed is isolated: a feed whose read fails is reported and the copy
continues, and the summary line counts failures separately from empties.

    python tools/snapshot_store.py --channels trades
    python tools/snapshot_store.py                      # every recorded channel
"""
from __future__ import annotations

import argparse
import logging
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, List, Optional, Protocol, Sequence, Tuple

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
# Scripts in tools/ run with tools/ as sys.path[0], not the repo root — the
# same line kalshi_count_probe.py and preflight_first_trial.py carry, so
# `python tools/snapshot_store.py` on the droplet finds `cornucopia`.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
DEFAULT_SRC = f"lmdb://{REPO_ROOT / 'data' / 'arctic'}"
DEFAULT_DEST = f"lmdb://{REPO_ROOT / 'data' / 'arctic-snapshot'}"
DEFAULT_CHUNK_HOURS = 1.0
#: Feeds at or under this many rows are copied in a SINGLE read.
#:
#: Chunking exists to bound memory on the 1 GB droplet, and nothing else.
#: Paying it on a feed that fits in memory anyway costs one ArcticDB query
#: per hour of tape — on 2026-09-16 that was ~2,900 queries for three
#: Kraken trade feeds that together fit in a few hundred MB. The row count
#: comes from the symbol description (metadata only, D-075), so asking is
#: free; a feed whose size cannot be read is chunked, because "unknown"
#: and "small" are not the same answer.
DEFAULT_SINGLE_READ_ROWS = 2_000_000

log = logging.getLogger("snapshot_store")


class Reader(Protocol):
    """What the tool needs from a source — ``cornucopia.qc.arctic_reader.ArcticReader`` satisfies it."""

    def list_feeds(self, channel: str) -> List[Tuple[str, str]]: ...
    def first_known_ts(self, channel: str, venue: str, symbol: str) -> Optional[pd.Timestamp]: ...
    def row_count(self, channel: str, venue: str, symbol: str) -> Optional[int]: ...
    def last_known_ts(self, channel: str, venue: str, symbol: str) -> Optional[pd.Timestamp]: ...
    def read_window(
        self, channel: str, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp
    ) -> Optional[pd.DataFrame]: ...


class Writer(Protocol):
    """One call per chunk; ``first`` is True for a feed's first chunk (replace, never append to a stale copy)."""

    def write(self, channel: str, venue: str, symbol: str, df: pd.DataFrame, *, first: bool) -> None: ...


@dataclass
class FeedResult:
    channel: str
    venue: str
    symbol: str
    rows: int = 0
    chunks: int = 0
    first_ts: Optional[pd.Timestamp] = None
    last_ts: Optional[pd.Timestamp] = None
    error: Optional[str] = None

    @property
    def state(self) -> str:
        if self.error:
            return "FAILED"
        return "copied" if self.rows else "empty"


@dataclass
class Summary:
    results: List[FeedResult] = field(default_factory=list)

    @property
    def copied(self) -> int:
        return sum(1 for r in self.results if r.state == "copied")

    @property
    def empty(self) -> int:
        return sum(1 for r in self.results if r.state == "empty")

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if r.state == "FAILED")

    @property
    def rows(self) -> int:
        return sum(r.rows for r in self.results)

    def line(self) -> str:
        return (
            f"snapshot done: feeds={len(self.results)} copied={self.copied} "
            f"empty={self.empty} FAILED={self.failed} rows={self.rows}"
        )


def chunk_bounds(
    first: pd.Timestamp, last: pd.Timestamp, chunk_hours: float
) -> Iterable[Tuple[pd.Timestamp, pd.Timestamp]]:
    """Consecutive [start, end] windows covering ``first``..``last`` inclusive.

    ArcticDB's ``date_range`` is inclusive at both ends, so each window ends
    one nanosecond before the next begins — a row on a boundary is copied
    exactly once.
    """
    # Explicit units on both: ``pd.Timedelta(nanoseconds=1)`` builds a NumPy
    # timedelta with the GENERIC unit, which NumPy 2 deprecates — and this
    # loop runs once per chunk, so on the live tape that warning printed
    # thousands of times and buried the tool's own output (2026-09-16).
    step = pd.Timedelta(chunk_hours, unit="h")
    tick = pd.Timedelta(1, unit="ns")
    start = first
    while start <= last:
        end = min(start + step - tick, last)
        yield start, end
        start = end + tick


def _windows(
    reader: Reader, channel: str, venue: str, symbol: str,
    first: pd.Timestamp, last: pd.Timestamp, chunk_hours: float, single_read_rows: int,
) -> "Iterable[Tuple[pd.Timestamp, pd.Timestamp]]":
    """One window for a feed that fits in memory; hourly chunks otherwise."""
    rows = None
    getter = getattr(reader, "row_count", None)
    if getter is not None:
        try:
            rows = getter(channel, venue, symbol)
        except Exception:  # noqa: BLE001 - an unreadable size just means "chunk it"
            rows = None
    if rows is not None and rows <= single_read_rows:
        return [(first, last)]
    return chunk_bounds(first, last, chunk_hours)


def snapshot_feed(
    reader: Reader, writer: Writer, channel: str, venue: str, symbol: str,
    chunk_hours: float, single_read_rows: int = DEFAULT_SINGLE_READ_ROWS,
) -> FeedResult:
    result = FeedResult(channel, venue, symbol)
    try:
        first = reader.first_known_ts(channel, venue, symbol)
        last = reader.last_known_ts(channel, venue, symbol)
        if first is None or last is None:
            return result  # empty feed: reported as such, never invented
        for start, end in _windows(
            reader, channel, venue, symbol, first, last, chunk_hours, single_read_rows
        ):
            df = reader.read_window(channel, venue, symbol, start, end)
            if df is None or df.empty:
                continue
            writer.write(channel, venue, symbol, df, first=result.chunks == 0)
            result.chunks += 1
            result.rows += len(df)
            if result.first_ts is None:
                result.first_ts = pd.Timestamp(df.index.min())
            result.last_ts = pd.Timestamp(df.index.max())
    except Exception as exc:  # noqa: BLE001 - isolate one feed, report it, continue
        result.error = f"{type(exc).__name__}: {exc}"
        log.warning("%s %s.%s FAILED: %s", channel, venue, symbol, result.error)
    return result


def snapshot(
    reader: Reader,
    writer: Writer,
    channels: Sequence[str],
    chunk_hours: float = DEFAULT_CHUNK_HOURS,
    single_read_rows: int = DEFAULT_SINGLE_READ_ROWS,
    report: Callable[[str], None] = print,
) -> Summary:
    summary = Summary()
    for channel in channels:
        feeds = reader.list_feeds(channel)
        if not feeds:
            report(f"{channel}: no feeds in the source store")
            continue
        for venue, symbol in feeds:
            r = snapshot_feed(
                reader, writer, channel, venue, symbol, chunk_hours, single_read_rows
            )
            summary.results.append(r)
            span = f"{r.first_ts} .. {r.last_ts}" if r.rows else "-"
            report(f"{channel} {venue}.{symbol}: {r.state} rows={r.rows} chunks={r.chunks} {span}"
                   + (f" ({r.error})" if r.error else ""))
    report(summary.line())
    return summary


class ArcticSnapshotWriter:
    """Writes each feed once into a fresh library, one version per symbol."""

    def __init__(self, dest_uri: str) -> None:
        import arcticdb  # lazy: native dep, only on the recorder node

        self._arctic = arcticdb.Arctic(dest_uri)
        self._libs: dict = {}

    def _lib(self, channel: str):
        if channel not in self._libs:
            if not self._arctic.has_library(channel):
                self._arctic.create_library(channel)
            self._libs[channel] = self._arctic[channel]
        return self._libs[channel]

    def write(self, channel: str, venue: str, symbol: str, df: pd.DataFrame, *, first: bool) -> None:
        lib = self._lib(channel)
        sym = f"{venue}.{symbol}"
        if first:
            if lib.has_symbol(sym):
                lib.delete(sym)  # a stale copy is replaced whole, never appended to
            lib.write(sym, df, prune_previous_versions=True)
        else:
            lib.append(sym, df, validate_index=True, prune_previous_versions=True)


def _all_channels() -> List[str]:
    from cornucopia.recorder import schemas as S

    return list(S.SCHEMAS)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--src", default=DEFAULT_SRC, help="source ArcticDB URI (the live store)")
    parser.add_argument("--dest", default=DEFAULT_DEST, help="destination ArcticDB URI (fresh, no writer)")
    parser.add_argument("--channels", default="", help="comma-separated channels; default = every recorded channel")
    parser.add_argument("--single-read-rows", type=int, default=DEFAULT_SINGLE_READ_ROWS,
                        help="feeds at or under this many rows are copied in one read")
    parser.add_argument("--chunk-hours", type=float, default=DEFAULT_CHUNK_HOURS,
                        help="hours per read; bounds memory on the 1 GB droplet")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # Third-party chatter is per-write and drowns the per-feed report this
    # tool exists to print. Our own warnings still surface: the report names
    # every FAILED feed and the exit code is non-zero if any failed.
    logging.getLogger("arcticdb").setLevel(logging.WARNING)
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="tools.snapshot_store")

    src_path = args.src.replace("lmdb://", "", 1)
    if args.src.startswith("lmdb://") and not Path(src_path).is_dir():
        # arcticdb.Arctic() would CREATE the directory (D-149/D-156 trap).
        print(f"NO STORE at {src_path}: run this on the recorder node (the droplet)")
        return 7
    channels = [c.strip() for c in args.channels.split(",") if c.strip()] or _all_channels()

    from cornucopia.qc.arctic_reader import ArcticReader

    reader = ArcticReader(args.src)
    writer = ArcticSnapshotWriter(args.dest)
    summary = snapshot(
        reader, writer, channels,
        chunk_hours=args.chunk_hours, single_read_rows=args.single_read_rows,
    )
    return 1 if summary.failed else 0


if __name__ == "__main__":
    sys.exit(main())
