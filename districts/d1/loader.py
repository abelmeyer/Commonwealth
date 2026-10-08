"""Pull District 1's pre-recording crypto history into the research cache
(Round 20 charter, D-196). The sibling of ``districts.d2.bars_loader``: network
on one machine, a capped local cache, nothing committed (``data/`` is
gitignored at the repo root, same as District 2's panels).

Kraken spot (BTC/ETH/SOL-USD) is the primary source for bars and trades --
D-036 already made it District 1's recording AND trading venue, so its
historical book calibrates the exact venue this project trades, the same
governing rule ``docs/D-006-venue-analysis.md`` states for whichever venue is
chosen ("Calibrate the cost model on the venue you trade"). Bybit funding-rate
history is a separate, clearly research-only tap for H1 -- see
``funding_source.py`` and ``docs/data-sources-crypto.md`` for why, and for the
big caveat that this worker could not verify either venue's reachability from
inside its own sandboxed container.

London Strategic Edge's 1-second candles (and, optionally, the raw tick tape)
are a third, separate source (Round 20 charter, W20; D-134, D-191, D-209) --
see ``lse_source.py``'s module docstring for the caveats (no venue field, no
depth) that make this a *research* cache, unattributed to any venue, until
``tools/lse_venue_check.py`` (C23) says otherwise.

Run it on the machine you want the cache to live on (today, the home node)::

    python -m districts.d1.loader --channel bars --symbols BTC-USD --start 2020-01-01 --end 2024-01-01
    python -m districts.d1.loader --channel funding --symbols BTC-USD,ETH-USD --venue bybit \\
        --start 2023-01-01 --end 2024-01-01 --dry-run
    python -m districts.d1.loader --channel d1_lse_bars_1s --symbols BTC-USD \\
        --start 2026-09-28 --end 2026-09-29 --dry-run
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence

import pandas as pd

from . import schemas as S
from .cache import CacheCapExceeded, DEFAULT_CACHE_ROOT, ResearchCache

CHANNEL_CHOICES = (
    S.CHANNEL_D1_SPOT_BARS,
    S.CHANNEL_D1_TRADES,
    S.CHANNEL_D1_FUNDING,
    S.CHANNEL_D1_LSE_BARS_1S,
    S.CHANNEL_D1_LSE_TICKS,
)

Progress = Callable[[str], None]


def pull_kraken(
    cache: ResearchCache,
    channel: str,
    venue: str,
    symbols: "Sequence[str]",
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    client: "Optional[Any]" = None,
    progress: "Optional[Progress]" = None,
) -> int:
    """Pull ``channel`` (bars or trades) for every symbol from Kraken into ``cache``.

    ``client`` is injectable (a ``kraken_client.KrakenClient`` or a test
    fake) so this function -- and therefore the CLI's actual code path -- is
    unit-testable with no network, mirroring
    ``cornucopia.kalshi.backfill.main``'s injectable ``client``/``writer``.
    """
    from . import kraken_source as K
    from .kraken_client import KrakenClient

    if channel not in (S.CHANNEL_D1_SPOT_BARS, S.CHANNEL_D1_TRADES):
        raise ValueError(f"Kraken source does not serve channel {channel!r}")
    progress = progress or (lambda _msg: None)
    live_client = client or KrakenClient()
    total = 0
    for symbol in symbols:
        if channel == S.CHANNEL_D1_SPOT_BARS:
            resume = cache.resume_cursor(channel, venue, symbol, ts_column=S.EVENT_TS)
            resume_since = int(resume.timestamp()) if resume is not None else None
            frame = K.fetch_bars(live_client, venue, symbol, start, end, resume_since=resume_since, progress=progress)
        else:
            resume = cache.resume_cursor(channel, venue, symbol, ts_column=S.EVENT_TS)
            resume_since = str(int(resume.timestamp() * 1e9)) if resume is not None else None
            frame = K.fetch_trades(live_client, venue, symbol, start, end, resume_since=resume_since, progress=progress)
        if frame.empty:
            progress(f"  {symbol}: no new rows")
            continue
        path = cache.write(channel, venue, symbol, frame)
        total += len(frame)
        progress(f"  {symbol}: wrote {len(frame)} row(s) -> {path}")
    return total


def pull_lse(
    cache: ResearchCache,
    channel: str,
    venue: str,
    symbols: "Sequence[str]",
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    client: "Optional[Any]" = None,
    progress: "Optional[Progress]" = None,
) -> int:
    """Pull ``channel`` (LSE 1-second bars or ticks) for every symbol into ``cache``.

    ``client`` is injectable (an ``lse_client.LSEClient`` or a test fake) so
    this function -- and therefore the CLI's actual code path -- is
    unit-testable with no network and no ``lse-data`` install, mirroring
    :func:`pull_kraken` and :func:`pull_bybit_funding`.
    """
    from . import lse_source as L
    from .lse_client import LSEClient

    if channel not in (S.CHANNEL_D1_LSE_BARS_1S, S.CHANNEL_D1_LSE_TICKS):
        raise ValueError(f"LSE source does not serve channel {channel!r}")
    progress = progress or (lambda _msg: None)
    live_client = client or LSEClient()
    total = 0
    for symbol in symbols:
        if channel == S.CHANNEL_D1_LSE_BARS_1S:
            resume = cache.resume_cursor(channel, venue, symbol, ts_column=S.EVENT_TS)
            frame = L.fetch_bars_1s(live_client, venue, symbol, start, end, resume_since=resume, progress=progress)
        else:
            resume = cache.resume_cursor(channel, venue, symbol, ts_column=S.EVENT_TS)
            frame = L.fetch_ticks(live_client, venue, symbol, start, end, resume_since=resume, progress=progress)
        if frame.empty:
            progress(f"  {symbol}: no new rows")
            continue
        path = cache.write(channel, venue, symbol, frame)
        total += len(frame)
        progress(f"  {symbol}: wrote {len(frame)} row(s) -> {path}")
    return total


def pull_bybit_funding(
    cache: ResearchCache,
    venue: str,
    symbols: "Sequence[str]",
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    client: "Optional[Any]" = None,
    progress: "Optional[Progress]" = None,
) -> int:
    """Pull funding-rate history for every symbol from Bybit into ``cache``."""
    from .funding_source import BybitFundingClient, fetch_funding

    progress = progress or (lambda _msg: None)
    live_client = client or BybitFundingClient()
    total = 0
    for symbol in symbols:
        frame = fetch_funding(live_client, venue, symbol, start, end, progress=progress)
        if frame.empty:
            progress(f"  {symbol}: no new rows")
            continue
        path = cache.write(S.CHANNEL_D1_FUNDING, venue, symbol, frame)
        total += len(frame)
        progress(f"  {symbol}: wrote {len(frame)} row(s) -> {path}")
    return total


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--channel", required=True, choices=CHANNEL_CHOICES)
    parser.add_argument("--symbols", required=True, help="comma-separated, e.g. BTC-USD,ETH-USD,SOL-USD")
    parser.add_argument("--venue", default=None, help="default: kraken for bars/trades, bybit for funding")
    parser.add_argument("--start", required=True, help="UTC date/time, inclusive of the window's lower edge")
    parser.add_argument("--end", required=True, help="UTC date/time; refused if in the future")
    parser.add_argument("--cache-root", default=str(DEFAULT_CACHE_ROOT))
    parser.add_argument(
        "--dry-run", action="store_true",
        help="resolve the plan and print it; open no connection, write nothing",
    )
    return parser


def main(argv: "Optional[Sequence[str]]" = None) -> int:
    args = _parser().parse_args(argv)

    start = pd.Timestamp(args.start, tz="UTC") if pd.Timestamp(args.start).tzinfo is None else pd.Timestamp(args.start)
    end = pd.Timestamp(args.end, tz="UTC") if pd.Timestamp(args.end).tzinfo is None else pd.Timestamp(args.end)
    if end < start:
        print(f"refusing: --end {end} precedes --start {start}", file=sys.stderr)
        return 2
    if end > pd.Timestamp.now(tz="UTC"):
        print(f"refusing: --end {end} is in the future", file=sys.stderr)
        return 2

    symbols: "List[str]" = [s.strip() for s in args.symbols.split(",") if s.strip()]
    if not symbols:
        print("refusing: --symbols resolved to an empty list", file=sys.stderr)
        return 2

    if args.channel == S.CHANNEL_D1_FUNDING:
        default_venue = "bybit"
    elif args.channel in (S.CHANNEL_D1_LSE_BARS_1S, S.CHANNEL_D1_LSE_TICKS):
        default_venue = "lse"
    else:
        default_venue = "kraken"
    venue = args.venue or default_venue
    cache = ResearchCache(source=venue, root=Path(args.cache_root))

    print(f"D1 {args.channel} pull: venue={venue} symbols={symbols} {start} -> {end}")
    if args.dry_run:
        print("dry run -- no connection opened, nothing written")
        return 0

    try:
        if venue == "kraken" and args.channel in (S.CHANNEL_D1_SPOT_BARS, S.CHANNEL_D1_TRADES):
            total = pull_kraken(cache, args.channel, venue, symbols, start, end, progress=print)
        elif venue == "bybit" and args.channel == S.CHANNEL_D1_FUNDING:
            total = pull_bybit_funding(cache, venue, symbols, start, end, progress=print)
        elif venue == "lse" and args.channel in (S.CHANNEL_D1_LSE_BARS_1S, S.CHANNEL_D1_LSE_TICKS):
            total = pull_lse(cache, args.channel, venue, symbols, start, end, progress=print)
        else:
            print(f"refusing: no source wired for venue={venue!r} channel={args.channel!r}", file=sys.stderr)
            return 2
    except CacheCapExceeded as exc:
        print(f"{exc}", file=sys.stderr)
        return 2

    print(f"done: {total} row(s) written")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
