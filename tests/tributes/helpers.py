"""Shared synthetic-event builders for the tribute strategy tests.

Everything here is hand-planted synthetic data. Nothing reads fixtures/,
the VPS store, or any recorded frame — evaluating a slate hypothesis on
real data is the funnel's job, spends a trial, and is operator-gated
(Round 10 charter). ``tests/tributes/test_no_contamination.py`` enforces
that structurally.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

from arena.engine import EventContext
from arena.events import MarketEvent
from arena.portfolio import Portfolio
from cornucopia.recorder import schemas as S

T0 = pd.Timestamp("2026-01-01T00:00:00Z")
VENUE = "SYNTH"


def ts(seconds: float) -> pd.Timestamp:
    return T0 + pd.Timedelta(seconds=seconds)


def trade_ctx(
    symbol: str,
    *,
    side: str,
    price: float,
    size: float,
    known_ts: Optional[pd.Timestamp] = None,
    venue: str = VENUE,
) -> EventContext:
    """An EventContext wrapping one synthetic trade print."""
    when = known_ts if known_ts is not None else T0
    event = MarketEvent(
        channel=S.CHANNEL_TRADES,
        known_ts=when,
        event_ts=when,
        venue=venue,
        symbol=symbol,
        fields={S.SIDE: side, S.PRICE: price, S.SIZE: size, S.TRADE_ID: None},
    )
    return EventContext(
        event=event,
        known_ts=when,
        mid_prices={symbol: price},
        portfolio=Portfolio(1_000_000.0),
    )


def funding_ctx(
    symbol: str,
    *,
    rate: float,
    known_ts: Optional[pd.Timestamp] = None,
    mark_price: float = 100.0,
    venue: str = VENUE,
) -> EventContext:
    """An EventContext wrapping one synthetic funding observation."""
    when = known_ts if known_ts is not None else T0
    event = MarketEvent(
        channel=S.CHANNEL_FUNDING,
        known_ts=when,
        event_ts=when,
        venue=venue,
        symbol=symbol,
        fields={S.FUNDING_RATE: rate, S.MARK_PRICE: mark_price, S.NEXT_FUNDING_TS: None},
    )
    return EventContext(
        event=event,
        known_ts=when,
        mid_prices={symbol: mark_price},
        portfolio=Portfolio(1_000_000.0),
    )


def bar_ctx(
    symbol: str,
    *,
    close: float,
    volume: float,
    session: int = 0,
    venue: str = "ALPACA",
    lag: pd.Timedelta = pd.Timedelta(hours=1),
) -> EventContext:
    """An EventContext wrapping one synthetic District 2 daily bar.

    ``session`` indexes trading days from ``T0``; ``event_ts`` is that day's
    close and ``known_ts`` is the close plus a publication lag, so the
    two-timestamp rule is real in the synthetic data rather than assumed.
    """
    from districts.d2 import schemas as D2S

    event_ts = T0 + pd.Timedelta(days=session)
    known_ts = event_ts + lag
    event = MarketEvent(
        channel=D2S.CHANNEL_D2_BARS,
        known_ts=known_ts,
        event_ts=event_ts,
        venue=venue,
        symbol=symbol,
        fields={
            D2S.OPEN: close,
            D2S.HIGH: close,
            D2S.LOW: close,
            D2S.CLOSE: close,
            D2S.VOLUME: volume,
        },
    )
    return EventContext(
        event=event,
        known_ts=known_ts,
        mid_prices={symbol: close},
        portfolio=Portfolio(1_000_000.0),
    )
