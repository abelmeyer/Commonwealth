#!/usr/bin/env python3
"""Synthetic L2/trade data generator (SPEC §5, Track E).

The Arena and the lookahead audit suite need a data source that does not
depend on running the recorder against a live venue. This module generates
frames for every channel in ``cornucopia.recorder.schemas.SCHEMAS`` — the
canonical registry is imported, never redefined — with:

* deterministic, seeded random walks for price/size,
* controllable gaps (silent stretches in the timeline, like a stalled feed),
* a "planted leak" mode that deliberately violates the two-timestamp rule
  (``known_ts < event_ts`` for a fraction of rows — i.e. rows that claim to be
  known *before* they happened) so the lookahead audit suite has a
  known-should-fail fixture to test itself against.

Every generated frame is validated against its channel's pandera schema
before being returned (``cornucopia.recorder.schemas.validate``), *except*
under planted-leak mode: the schema itself does not encode the two-timestamp
ordering invariant (that is the lookahead suite's job), so a planted-leak
frame still passes schema validation by design — the leak is a semantic
violation, not a structural one.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.recorder import schemas as S  # noqa: E402

DEFAULT_VENUE = "SYNTH"
DEFAULT_SYMBOL = "BTC-USDT-PERP"
_FEED_LATENCY = pd.Timedelta(milliseconds=50)


def _rng(seed: Optional[int]) -> np.random.Generator:
    return np.random.default_rng(seed)


def _event_timestamps(
    start: pd.Timestamp,
    periods: int,
    freq: str,
    *,
    gap_every: Optional[int] = None,
    gap_len: int = 0,
) -> pd.DatetimeIndex:
    """Build a UTC timestamp index, optionally punching silent gaps into it.

    Every ``gap_every``-th timestamp, ``gap_len`` consecutive ticks are
    skipped (the feed goes silent for that stretch) rather than shifting the
    remaining schedule — this mimics a real feed stall, not a faster clock.
    """
    full = pd.date_range(start=start, periods=periods, freq=freq, tz="UTC")
    if not gap_every or gap_len <= 0:
        return full
    keep = np.ones(periods, dtype=bool)
    for gap_start in range(gap_every, periods, gap_every):
        keep[gap_start:gap_start + gap_len] = False
    return full[keep]


def _apply_planted_leak(
    df: pd.DataFrame, rng: np.random.Generator, leak_frac: float
) -> pd.DataFrame:
    """Corrupt a fraction of rows so ``known_ts < event_ts`` (a lookahead leak).

    Marks the corrupted rows nowhere else in the frame — the leak must be
    findable only by comparing the two timestamp columns, same as it would be
    in a real recorder bug, so the audit suite is genuinely exercised.
    """
    if leak_frac <= 0:
        return df
    n = len(df)
    n_leak = max(1, int(round(n * leak_frac))) if n else 0
    if n_leak == 0:
        return df
    idx = rng.choice(n, size=min(n_leak, n), replace=False)
    df = df.copy()
    known_ts = df[S.KNOWN_TS].to_numpy(copy=True)
    known_ts[idx] = (df.iloc[idx][S.EVENT_TS] - pd.Timedelta(seconds=1)).to_numpy()
    df[S.KNOWN_TS] = known_ts
    return df


def _base_frame(
    ts_index: pd.DatetimeIndex, venue: str, symbol: str
) -> pd.DataFrame:
    event_ts = ts_index
    known_ts = ts_index + _FEED_LATENCY
    return pd.DataFrame(
        {
            S.VENUE: venue,
            S.SYMBOL: symbol,
            S.EVENT_TS: event_ts,
            S.KNOWN_TS: known_ts,
            S.EVENT_TS_IMPUTED: False,
        }
    )


def generate_book(
    *,
    periods: int = 500,
    start: str | pd.Timestamp = "2026-01-01T00:00:00Z",
    freq: str = "100ms",
    venue: str = DEFAULT_VENUE,
    symbol: str = DEFAULT_SYMBOL,
    mid_price: float = 50_000.0,
    tick: float = 0.5,
    depth_levels: int = 5,
    seed: Optional[int] = None,
    gap_every: Optional[int] = None,
    gap_len: int = 0,
    planted_leak: bool = False,
    leak_frac: float = 0.05,
) -> pd.DataFrame:
    """Generate a synthetic L2 book-delta frame valid against ``BOOK_SCHEMA``."""
    rng = _rng(seed)
    ts_index = _event_timestamps(pd.Timestamp(start), periods, freq, gap_every=gap_every, gap_len=gap_len)
    n = len(ts_index)
    walk = rng.normal(0, tick, size=n).cumsum()
    mids = mid_price + walk

    rows = []
    for i, m in enumerate(mids):
        for level in range(depth_levels):
            rows.append((i, "bid", round(m - tick * (level + 1), 2), float(rng.uniform(0.1, 5.0))))
            rows.append((i, "ask", round(m + tick * (level + 1), 2), float(rng.uniform(0.1, 5.0))))
    expanded_idx = ts_index[[r[0] for r in rows]]
    df = _base_frame(pd.DatetimeIndex(expanded_idx), venue, symbol)
    df[S.SIDE] = [r[1] for r in rows]
    df[S.PRICE] = [r[2] for r in rows]
    df[S.SIZE] = [r[3] for r in rows]
    df[S.IS_SNAPSHOT] = [i == 0 for i, *_ in rows]

    df = _apply_planted_leak(df, rng, leak_frac) if planted_leak else df
    return S.validate(S.CHANNEL_BOOK, df)


def generate_trades(
    *,
    periods: int = 500,
    start: str | pd.Timestamp = "2026-01-01T00:00:00Z",
    freq: str = "250ms",
    venue: str = DEFAULT_VENUE,
    symbol: str = DEFAULT_SYMBOL,
    mid_price: float = 50_000.0,
    tick: float = 0.5,
    seed: Optional[int] = None,
    gap_every: Optional[int] = None,
    gap_len: int = 0,
    planted_leak: bool = False,
    leak_frac: float = 0.05,
) -> pd.DataFrame:
    """Generate a synthetic trade-print frame valid against ``TRADES_SCHEMA``."""
    rng = _rng(seed)
    ts_index = _event_timestamps(pd.Timestamp(start), periods, freq, gap_every=gap_every, gap_len=gap_len)
    n = len(ts_index)
    walk = rng.normal(0, tick, size=n).cumsum()
    prices = mid_price + walk

    df = _base_frame(ts_index, venue, symbol)
    df[S.TRADE_ID] = [f"synth-{i}" for i in range(n)]
    df[S.SIDE] = rng.choice(["buy", "sell"], size=n)
    df[S.PRICE] = np.round(prices, 2)
    df[S.SIZE] = rng.uniform(0.01, 3.0, size=n)

    df = _apply_planted_leak(df, rng, leak_frac) if planted_leak else df
    return S.validate(S.CHANNEL_TRADES, df)


def generate_funding(
    *,
    periods: int = 30,
    start: str | pd.Timestamp = "2026-01-01T00:00:00Z",
    freq: str = "8h",
    venue: str = DEFAULT_VENUE,
    symbol: str = DEFAULT_SYMBOL,
    mid_price: float = 50_000.0,
    seed: Optional[int] = None,
    gap_every: Optional[int] = None,
    gap_len: int = 0,
    planted_leak: bool = False,
    leak_frac: float = 0.05,
) -> pd.DataFrame:
    """Generate a synthetic funding-rate frame valid against ``FUNDING_SCHEMA``."""
    rng = _rng(seed)
    ts_index = _event_timestamps(pd.Timestamp(start), periods, freq, gap_every=gap_every, gap_len=gap_len)
    n = len(ts_index)

    df = _base_frame(ts_index, venue, symbol)
    df[S.FUNDING_RATE] = rng.normal(0.0001, 0.00005, size=n)
    df[S.MARK_PRICE] = mid_price + rng.normal(0, 50, size=n).cumsum()
    df[S.NEXT_FUNDING_TS] = ts_index + pd.Timedelta(hours=8)

    df = _apply_planted_leak(df, rng, leak_frac) if planted_leak else df
    return S.validate(S.CHANNEL_FUNDING, df)


def generate_open_interest(
    *,
    periods: int = 200,
    start: str | pd.Timestamp = "2026-01-01T00:00:00Z",
    freq: str = "5min",
    venue: str = DEFAULT_VENUE,
    symbol: str = DEFAULT_SYMBOL,
    base_oi: float = 1_000_000.0,
    seed: Optional[int] = None,
    gap_every: Optional[int] = None,
    gap_len: int = 0,
    planted_leak: bool = False,
    leak_frac: float = 0.05,
) -> pd.DataFrame:
    """Generate a synthetic open-interest frame valid against ``OPEN_INTEREST_SCHEMA``."""
    rng = _rng(seed)
    ts_index = _event_timestamps(pd.Timestamp(start), periods, freq, gap_every=gap_every, gap_len=gap_len)
    n = len(ts_index)

    df = _base_frame(ts_index, venue, symbol)
    df[S.OPEN_INTEREST] = np.clip(base_oi + rng.normal(0, base_oi * 0.01, size=n).cumsum(), 0, None)

    df = _apply_planted_leak(df, rng, leak_frac) if planted_leak else df
    return S.validate(S.CHANNEL_OPEN_INTEREST, df)


def generate_kalshi_book(
    *,
    periods: int = 200,
    start: str | pd.Timestamp = "2026-01-01T00:00:00Z",
    freq: str = "1min",
    venue: str = "KALSHI",
    symbol: str = "KXTEST-26AUG-T3.0",
    yes_price: int = 50,
    depth_levels: int = 3,
    seed: Optional[int] = None,
    gap_every: Optional[int] = None,
    gap_len: int = 0,
    planted_leak: bool = False,
    leak_frac: float = 0.05,
) -> pd.DataFrame:
    """Generate a synthetic Kalshi book frame valid against ``KALSHI_BOOK_SCHEMA``."""
    rng = _rng(seed)
    ts_index = _event_timestamps(pd.Timestamp(start), periods, freq, gap_every=gap_every, gap_len=gap_len)
    walk = np.clip(yes_price + rng.integers(-1, 2, size=len(ts_index)).cumsum(), 1, 99)

    rows = []
    for i, p in enumerate(walk):
        for level in range(depth_levels):
            yes_p = int(np.clip(p - level, 1, 99))
            no_p = int(np.clip(100 - p - level, 1, 99))
            rows.append((i, "yes", yes_p, int(rng.integers(1, 200))))
            rows.append((i, "no", no_p, int(rng.integers(1, 200))))
    expanded_idx = ts_index[[r[0] for r in rows]]
    df = _base_frame(pd.DatetimeIndex(expanded_idx), venue, symbol)
    df[S.SIDE] = [r[1] for r in rows]
    df[S.PRICE] = [r[2] for r in rows]
    df[S.SIZE] = [r[3] for r in rows]
    df[S.IS_SNAPSHOT] = [i == 0 for i, *_ in rows]

    df = _apply_planted_leak(df, rng, leak_frac) if planted_leak else df
    return S.validate(S.CHANNEL_KALSHI_BOOK, df)


def generate_kalshi_trades(
    *,
    periods: int = 100,
    start: str | pd.Timestamp = "2026-01-01T00:00:00Z",
    freq: str = "2min",
    venue: str = "KALSHI",
    symbol: str = "KXTEST-26AUG-T3.0",
    yes_price: int = 50,
    seed: Optional[int] = None,
    gap_every: Optional[int] = None,
    gap_len: int = 0,
    planted_leak: bool = False,
    leak_frac: float = 0.05,
) -> pd.DataFrame:
    """Generate a synthetic Kalshi trades frame valid against ``KALSHI_TRADES_SCHEMA``."""
    rng = _rng(seed)
    ts_index = _event_timestamps(pd.Timestamp(start), periods, freq, gap_every=gap_every, gap_len=gap_len)
    n = len(ts_index)
    walk = np.clip(yes_price + rng.integers(-1, 2, size=n).cumsum(), 1, 99)

    df = _base_frame(ts_index, venue, symbol)
    df[S.TRADE_ID] = [f"synth-kalshi-{i}" for i in range(n)]
    df[S.SIDE] = rng.choice(S.KALSHI_SIDE_VALUES, size=n)
    df[S.PRICE] = walk.astype(int)
    df[S.SIZE] = rng.integers(1, 50, size=n)

    df = _apply_planted_leak(df, rng, leak_frac) if planted_leak else df
    return S.validate(S.CHANNEL_KALSHI_TRADES, df)


GENERATORS = {
    S.CHANNEL_BOOK: generate_book,
    S.CHANNEL_TRADES: generate_trades,
    S.CHANNEL_FUNDING: generate_funding,
    S.CHANNEL_OPEN_INTEREST: generate_open_interest,
    S.CHANNEL_KALSHI_BOOK: generate_kalshi_book,
    S.CHANNEL_KALSHI_TRADES: generate_kalshi_trades,
}


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("channel", choices=sorted(GENERATORS), help="which channel to generate")
    parser.add_argument("--periods", type=int, default=500)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--gap-every", type=int, default=None, help="punch a gap every N ticks")
    parser.add_argument("--gap-len", type=int, default=0, help="ticks skipped per gap")
    parser.add_argument("--planted-leak", action="store_true", help="corrupt known_ts < event_ts on a fraction of rows")
    parser.add_argument("--leak-frac", type=float, default=0.05)
    parser.add_argument("--out", type=str, default=None, help="write CSV here instead of printing a summary")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse_args(argv)
    gen = GENERATORS[args.channel]
    df = gen(
        periods=args.periods,
        seed=args.seed,
        gap_every=args.gap_every,
        gap_len=args.gap_len,
        planted_leak=args.planted_leak,
        leak_frac=args.leak_frac,
    )
    if args.out:
        df.to_csv(args.out, index=False)
        print(f"  OK wrote {len(df)} rows of {args.channel} to {args.out}")
    else:
        print(f"  OK generated {len(df)} rows of {args.channel}, schema-valid")
        print(df.head())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
