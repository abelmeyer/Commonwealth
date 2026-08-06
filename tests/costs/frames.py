"""Hand-built schema-valid frames with paper-computable answers.

``known_ts`` is the honest clock: every builder sets ``event_ts = known_ts −
50ms`` so a function accidentally filtering on ``event_ts`` becomes visible
(rows would appear 50ms early) and the two-timestamp tests catch it.
"""
from __future__ import annotations

import pandas as pd

from cornucopia.recorder import schemas as S

VENUE = "KRAKEN"
SYMBOL = "BTC-USD"
T0 = pd.Timestamp("2026-08-01T00:00:00Z")


def ts(seconds: float) -> pd.Timestamp:
    """T0 + seconds, tz-aware UTC."""
    return T0 + pd.Timedelta(seconds=seconds)


def make_book_rows(
    rows: list[tuple[float, str, float, float, bool]],
    *,
    venue: str = VENUE,
    symbol: str = SYMBOL,
) -> pd.DataFrame:
    """Build a BOOK_SCHEMA frame from (t_seconds, side, price, size, is_snapshot)."""
    known = [ts(r[0]) for r in rows]
    df = pd.DataFrame(
        {
            S.VENUE: venue,
            S.SYMBOL: symbol,
            S.EVENT_TS: [k - pd.Timedelta(milliseconds=50) for k in known],
            S.KNOWN_TS: known,
            S.EVENT_TS_IMPUTED: False,
            S.SIDE: [r[1] for r in rows],
            S.PRICE: [r[2] for r in rows],
            S.SIZE: [r[3] for r in rows],
            S.IS_SNAPSHOT: [r[4] for r in rows],
        }
    )
    return S.validate(S.CHANNEL_BOOK, df)


def make_trade_rows(
    rows: list[tuple[float, str, float, float]],
    *,
    venue: str = VENUE,
    symbol: str = SYMBOL,
) -> pd.DataFrame:
    """Build a TRADES_SCHEMA frame from (t_seconds, taker_side, price, size)."""
    known = [ts(r[0]) for r in rows]
    df = pd.DataFrame(
        {
            S.VENUE: venue,
            S.SYMBOL: symbol,
            S.EVENT_TS: [k - pd.Timedelta(milliseconds=50) for k in known],
            S.KNOWN_TS: known,
            S.EVENT_TS_IMPUTED: False,
            S.TRADE_ID: [f"t{i}" for i in range(len(rows))],
            S.SIDE: [r[1] for r in rows],
            S.PRICE: [r[2] for r in rows],
            S.SIZE: [r[3] for r in rows],
        }
    )
    return S.validate(S.CHANNEL_TRADES, df)


def make_funding_rows(
    rows: list[tuple[float, float]],
    *,
    venue: str = VENUE,
    symbol: str = SYMBOL,
) -> pd.DataFrame:
    """Build a FUNDING_SCHEMA frame from (t_seconds, funding_rate).

    Here ``event_ts`` is the venue's funding timestamp (the accrual clock) and
    ``known_ts`` arrives 50ms later, mirroring a real feed.
    """
    event = [ts(r[0]) for r in rows]
    df = pd.DataFrame(
        {
            S.VENUE: venue,
            S.SYMBOL: symbol,
            S.EVENT_TS: event,
            S.KNOWN_TS: [e + pd.Timedelta(milliseconds=50) for e in event],
            S.EVENT_TS_IMPUTED: False,
            S.FUNDING_RATE: [r[1] for r in rows],
            S.MARK_PRICE: 100.0,
            S.NEXT_FUNDING_TS: [e + pd.Timedelta(hours=8) for e in event],
        }
    )
    return S.validate(S.CHANNEL_FUNDING, df)


def simple_book_frame() -> pd.DataFrame:
    """Snapshot at t=0: bids 99@2, 98@5; asks 100@1, 101@2, 102@10.

    At t=10: level ask@100 removed (size 0) and bid 99.5@1 added.
    Knowable mid: 99.5 for 0 <= t < 10, then 100.25.
    """
    return make_book_rows(
        [
            (0, "bid", 99.0, 2.0, True),
            (0, "bid", 98.0, 5.0, True),
            (0, "ask", 100.0, 1.0, True),
            (0, "ask", 101.0, 2.0, True),
            (0, "ask", 102.0, 10.0, True),
            (10, "ask", 100.0, 0.0, False),
            (10, "bid", 99.5, 1.0, False),
        ]
    )
