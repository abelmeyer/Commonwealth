"""Pull District 2's daily price panel from CRSP to ``data/``, and serve it.

The sibling of :mod:`districts.d2.universe_loader`. That module answers "which
names existed on this date, delisted ones included"; this one answers "what did
they trade at". Together they are District 2's real data, and neither ships a
single row: both write under ``data/``, which is gitignored, and both refuse to
write anywhere else (D-142 — the WRDS academic licence is research-only, and
redistributing one CRSP row would breach it).

**Why a file and a small store rather than ArcticDB.** The recorder's store is
for streamed channels: ``cornucopia/recorder/storage.py`` creates one ArcticDB
library per entry in the recorder's schema registry, and the nightly QC audit
walks that same registry looking for feeds that have gone quiet. A District 2
daily bar is not streamed — it is pulled from CRSP on demand, in one shot, and
then it is simply *there* — so putting it in that registry would make the audit
report an equities feed as permanently silent and the Capitol's Data page show
a dead recorder channel. Both would be false, so D2 keeps its own registry
(``districts.d2.schemas.SCHEMAS``) and its own small store, and
:class:`~cornucopia.loaders.pit.PITLoader` takes the registry as a parameter.
Everything else — the ``known_ts`` window discipline, the two-timestamp guard,
the holdout clamp — is the loader's, unchanged.

**The holdout is refused twice.** ``WRDSEquityDataSource`` already raises
before any SQL leaves the machine when a requested window touches
2024-07-01 → 2026-06-30 (RULES §1). This module additionally defaults its
``--end`` to the day before that window opens, so the ordinary run never has to
be refused in the first place. A refusal you never trip is better than one you
learn to work around.

Run it on the machine with WRDS credentials::

    python -m districts.d2.bars_loader --dry-run
    python -m districts.d2.bars_loader --max-symbols 500 --start 2004-01-01

The on-disk format is gzipped CSV for the same reason the membership table is:
a parquet engine is a large dependency nothing else here needs, and ``pandas``
reads and writes this anywhere, home node and CI alike.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

import pandas as pd

from . import schemas as S
from .schemas import CHANNEL_D2_BARS
from .universe_loader import (
    DEFAULT_TABLE_PATH as UNIVERSE_TABLE_PATH,
    LicenceViolation,
    REPO_ROOT,
    _guard_path,
    read_table as read_universe_table,
    username_from_env_file,
)
from .wrds_source import D2_HOLDOUT_START

#: Under ``data/`` because ``data/`` is gitignored — the licence rule is
#: structural here, not documentary.
DEFAULT_TABLE_PATH = REPO_ROOT / "data" / "d2" / "bars.csv.gz"

COLUMNS = (
    S.SYMBOL,
    S.VENUE,
    S.EVENT_TS,
    S.KNOWN_TS,
    S.OPEN,
    S.HIGH,
    S.LOW,
    S.CLOSE,
    S.VOLUME,
)

#: The last session a research pull may reach: the day before D2's locked
#: holdout opens (RULES §1). Not a default that can be nudged forward — the
#: source refuses past it regardless, and this only keeps the ordinary run
#: from having to be refused.
RESEARCH_END = D2_HOLDOUT_START - pd.Timedelta(days=1)

#: How many tickers go into one ``crsp.dsf`` query. CRSP's daily file is tens
#: of millions of rows; asking for a few hundred names at a time keeps each
#: round trip bounded without turning the pull into per-symbol chatter.
DEFAULT_CHUNK_SIZE = 100

#: A deliberately modest default. The panel is one row per name per session,
#: so 500 names over twenty years is ~2.5M rows — large enough to be real
#: research, small enough to pull in one sitting and hold in memory.
DEFAULT_MAX_SYMBOLS = 500


# ---------------------------------------------------------------------------
# Choosing which names to pull
# ---------------------------------------------------------------------------


def select_symbols(
    universe: pd.DataFrame,
    asof: pd.Timestamp,
    max_symbols: "Optional[int]" = DEFAULT_MAX_SYMBOLS,
) -> "List[str]":
    """Names listed at ``asof``, alphabetically, capped at ``max_symbols``.

    **The ordering is alphabetical on purpose, and it is not a good stock
    screen — that is the point.** The obvious alternative is "the most liquid
    N names", which would require reading prices and volumes *before* deciding
    what to study, and would bake a liquidity screen into the dataset where no
    manifest declared one. H7 is a volume-conditioned hypothesis: its liquidity
    condition belongs in the registered strategy, where it is pre-committed and
    swept, not in the loader, where it would be invisible.

    So this function is dumb by design. It takes every common-share listing
    open at ``asof`` and slices the front of a stable sort. A cap chosen this
    way is a statement about how much data to pull, not about which names are
    interesting, and it cannot smuggle in a selection nobody registered.

    Delisted names are excluded here only because a name that had already
    stopped trading before ``asof`` has no bars in the window; survivorship is
    handled where it belongs, by ``D2Universe``'s point-in-time membership at
    each decision date.
    """
    asof = pd.Timestamp(asof)
    if asof.tzinfo is None:
        raise ValueError("asof must be tz-aware (UTC)")
    if universe.empty:
        return []
    listed = pd.to_datetime(universe["listed_ts"], utc=True)
    delisted = pd.to_datetime(universe["delisted_ts"], utc=True, errors="coerce")
    open_at = (listed <= asof) & (delisted.isna() | (delisted > asof))
    symbols = sorted({str(s) for s in universe.loc[open_at, "symbol"]})
    if max_symbols is not None and max_symbols > 0:
        symbols = symbols[:max_symbols]
    return symbols


def chunked(symbols: "Sequence[str]", size: int = DEFAULT_CHUNK_SIZE) -> "List[Tuple[str, ...]]":
    """``symbols`` split into query-sized batches, order preserved."""
    if size < 1:
        raise ValueError(f"chunk size must be >= 1, got {size!r}")
    return [tuple(symbols[i : i + size]) for i in range(0, len(symbols), size)]


# ---------------------------------------------------------------------------
# The table on disk
# ---------------------------------------------------------------------------


def write_table(frame: pd.DataFrame, path: "Path" = DEFAULT_TABLE_PATH) -> "Tuple[Path, pd.DataFrame]":
    """Write the bar panel; returns ``(path, frame)``. Refuses non-``data/`` targets."""
    target = _guard_path(path)
    frame = frame.reindex(columns=list(COLUMNS))
    target.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(target, index=False, compression="infer")
    return target, frame


def read_table(path: "Path" = DEFAULT_TABLE_PATH) -> pd.DataFrame:
    """The panel back off disk, timestamps restored to UTC and schema-checked."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(
            f"no D2 bar panel at {target} — run `python -m districts.d2.bars_loader` on the "
            "machine with WRDS credentials (the panel is never committed: D-142)"
        )
    frame = pd.read_csv(target, compression="infer")
    for column in (S.EVENT_TS, S.KNOWN_TS):
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], utc=True, errors="coerce")
    if frame.empty:
        return frame.reindex(columns=list(COLUMNS))
    return S.validate(CHANNEL_D2_BARS, frame)


# ---------------------------------------------------------------------------
# Serving it to the funnel
# ---------------------------------------------------------------------------


class D2BarStore:
    """The panel behind the duck-typed store contract the PIT loaders read.

    Same two methods, same semantics, as ``MemoryStore``/``ArcticStore``:
    ``read`` windows inclusively on ``known_ts`` and ``list_feeds`` names the
    feeds that actually carry rows. Pair it with the D2 registry::

        store = D2BarStore.from_file()
        loader = PITLoader(store, schemas=districts.d2.schemas.SCHEMAS)

    It holds the whole panel in memory, which is the right trade at this size
    (a few million short rows) and the reason the loader's default symbol cap
    is modest. A panel large enough to need out-of-core reads is a reason to
    revisit the storage choice, not a reason to make this class lazy.
    """

    def __init__(self, frame: pd.DataFrame) -> None:
        frame = frame.reindex(columns=list(COLUMNS))
        self._feeds = {}
        if not frame.empty:
            for (venue, symbol), feed in frame.groupby([S.VENUE, S.SYMBOL], sort=False):
                indexed = feed.set_index(S.KNOWN_TS, drop=False).sort_index()
                self._feeds[(str(venue), str(symbol))] = indexed

    @classmethod
    def from_file(cls, path: "Path" = DEFAULT_TABLE_PATH) -> "D2BarStore":
        return cls(read_table(path))

    def list_feeds(self, channel: str) -> "List[Tuple[str, str]]":
        if channel != CHANNEL_D2_BARS:
            return []
        return sorted(self._feeds)

    def read(
        self,
        channel: str,
        venue: str,
        symbol: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> "Optional[pd.DataFrame]":
        if channel != CHANNEL_D2_BARS:
            return None
        feed = self._feeds.get((str(venue), str(symbol)))
        if feed is None:
            return None
        mask = (feed.index >= pd.Timestamp(start)) & (feed.index <= pd.Timestamp(end))
        return feed.loc[mask].copy()


# ---------------------------------------------------------------------------
# Pulling it
# ---------------------------------------------------------------------------


def summarize(frame: pd.DataFrame) -> str:
    """Counts and spans only — never a row, never a price (D-142)."""
    if frame.empty:
        return "0 bars"
    sessions = frame[S.EVENT_TS]
    return (
        f"{len(frame):,} bars · {frame[S.SYMBOL].nunique():,} symbols · "
        f"{sessions.min().date()} → {sessions.max().date()} · "
        f"{sessions.dt.normalize().nunique():,} sessions"
    )


def load_from_wrds(
    symbols: "Sequence[str]",
    start: pd.Timestamp,
    end: pd.Timestamp,
    connection: "Optional[Any]" = None,
    username: "Optional[str]" = None,
    venue: str = "ALPACA",
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    progress: "Optional[Any]" = None,
) -> pd.DataFrame:
    """Every declared symbol's bars over ``[start, end]``, one frame.

    ``connection`` is injectable so the tests drive the whole path against a
    fake; the default opens a real WRDS session. The holdout guard lives in
    ``WRDSEquityDataSource`` and fires before any SQL is sent.
    """
    from .wrds_source import WRDSEquityDataSource

    if connection is None:
        source = WRDSEquityDataSource.connect(username=username, venue=venue)
    else:
        source = WRDSEquityDataSource(connection, venue=venue)

    batches: "List[pd.DataFrame]" = []
    chunks = chunked(symbols, chunk_size)
    for i, chunk in enumerate(chunks, start=1):
        if progress is not None:
            progress(f"  chunk {i}/{len(chunks)} ({len(chunk)} symbols)")
        batch = source.daily_bars(chunk, start, end)
        if not batch.empty:
            batches.append(batch)
    if not batches:
        return pd.DataFrame(columns=list(COLUMNS))
    frame = pd.concat(batches, ignore_index=True)
    return frame.sort_values([S.SYMBOL, S.EVENT_TS], kind="stable").reset_index(drop=True)


def main(argv: "Optional[Sequence[str]]" = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pull District 2's daily bars from CRSP into data/ (never committed).",
    )
    parser.add_argument("--start", default="2004-01-01", help="first session (UTC date)")
    parser.add_argument(
        "--end",
        default=RESEARCH_END.date().isoformat(),
        help=f"last session (UTC date); must precede D2's holdout ({D2_HOLDOUT_START.date()})",
    )
    parser.add_argument(
        "--max-symbols",
        type=int,
        default=DEFAULT_MAX_SYMBOLS,
        help="cap on names pulled (0 = no cap); alphabetical, NOT a liquidity screen",
    )
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)
    parser.add_argument("--universe", default=str(UNIVERSE_TABLE_PATH))
    parser.add_argument("--out", default=str(DEFAULT_TABLE_PATH))
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="resolve the symbol list and print the plan; open no connection, write nothing",
    )
    args = parser.parse_args(argv)

    start = pd.Timestamp(args.start, tz="UTC")
    end = pd.Timestamp(args.end, tz="UTC")
    if end >= D2_HOLDOUT_START:
        print(
            f"refusing: --end {end.date()} reaches D2's locked holdout "
            f"({D2_HOLDOUT_START.date()} → 2026-06-30). RULES §1 fixes it; it is not "
            "readable before a tribute's single final judgment run.",
            file=sys.stderr,
        )
        return 2
    if end < start:
        print(f"refusing: --end {end.date()} precedes --start {start.date()}", file=sys.stderr)
        return 2

    try:
        universe = read_universe_table(Path(args.universe))
    except FileNotFoundError as exc:
        print(f"{exc}", file=sys.stderr)
        return 2

    cap = None if args.max_symbols == 0 else args.max_symbols
    symbols = select_symbols(universe, end, cap)
    if not symbols:
        print(f"no names listed as of {end.date()} in {args.universe}", file=sys.stderr)
        return 2

    print(f"D2 bar pull: {len(symbols):,} symbols · {start.date()} → {end.date()}")
    if args.dry_run:
        print(f"dry run — no connection opened, nothing written. Target would be {args.out}")
        print(f"  {len(chunked(symbols, args.chunk_size))} query chunk(s) of {args.chunk_size}")
        return 0

    try:
        frame = load_from_wrds(
            symbols,
            start,
            end,
            username=username_from_env_file(),
            chunk_size=args.chunk_size,
            progress=print,
        )
    except Exception as exc:  # noqa: BLE001 - the CLI's job is to report, not to raise
        print(f"WRDS read failed: {exc}", file=sys.stderr)
        return 1

    try:
        target, frame = write_table(frame, Path(args.out))
    except LicenceViolation as exc:
        print(f"{exc}", file=sys.stderr)
        return 2

    print(f"wrote {target}")
    print(f"  {summarize(frame)}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
