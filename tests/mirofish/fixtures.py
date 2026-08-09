"""Shared fixtures: schema-true recorded books, a controllable clock, real tickers.

The book frames here are built row-by-row and then pushed through the REAL
recorder schema (``cornucopia.recorder.schemas.KALSHI_BOOK_SCHEMA``), not a
local approximation of it. That is the point of them: the seam is proven
against the contract the live poller actually writes, so a schema change on the
recording side breaks these tests instead of silently changing what the market
benchmark means. Kalshi recording is live, so real books exist — but a test
suite that depends on a live venue is a test suite that goes red for reasons
that are not code, so the fixtures are synthetic and the contract is real.

Tickers are drawn from ``config/d3_universe.yaml`` so the economic-only door is
exercised as it will be used, not bypassed with an injected allowlist.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Optional, Sequence, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S
from mirofish.contracts import BaseRate, Category, ContractRef, Forecast

# Real series from the recorder's own D3 universe (economic only, SPEC §4).
CPI_TICKER = "KXCPIYOY-26AUG-T3.2"
FED_TICKER = "KXFED-26SEP-T4.50"
PAYROLLS_TICKER = "KXPAYROLLS-26AUG-T150"

T0 = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)

_BOOK_COLUMNS = [
    S.VENUE, S.SYMBOL, S.EVENT_TS, S.KNOWN_TS, S.EVENT_TS_IMPUTED,
    S.SIDE, S.PRICE, S.SIZE, S.IS_SNAPSHOT,
]


class StepClock:
    """A clock that advances a fixed step on each call, so tests are exact.

    Injected into :class:`~mirofish.record.ForecastRecord`. Note what it still
    cannot do: a caller supplies the clock, never an individual entry's
    timestamp, so no test here can write a forecast at a time of its choosing
    except by moving the whole clock forward — which is precisely the property
    under test.
    """

    def __init__(self, start: datetime = T0, step: timedelta = timedelta(minutes=1)) -> None:
        self.current = start
        self.step = step

    def __call__(self) -> datetime:
        value = self.current
        self.current = self.current + self.step
        return value

    def set(self, when: datetime) -> None:
        self.current = when


class FrozenClock:
    """A clock that returns the same instant until it is explicitly moved."""

    def __init__(self, at: datetime = T0) -> None:
        self.current = at

    def __call__(self) -> datetime:
        return self.current

    def advance(self, delta: timedelta) -> None:
        self.current = self.current + delta

    def set(self, when: datetime) -> None:
        self.current = when


def snapshot_rows(
    ticker: str,
    known_ts: datetime,
    yes_levels: Sequence[Tuple[int, int]] = ((40, 100), (39, 250)),
    no_levels: Sequence[Tuple[int, int]] = ((58, 120), (57, 300)),
) -> List[dict]:
    """One book snapshot as recorded rows: (price_cents, contracts) per side.

    Mirrors ``cornucopia.kalshi.normalize.normalize_book`` exactly, including
    ``event_ts = known_ts`` with ``event_ts_imputed = True`` — a polled venue
    has no exchange clock, and the fixtures must not pretend otherwise.
    """
    rows: List[dict] = []
    for side, levels in (("yes", yes_levels), ("no", no_levels)):
        for price, size in levels:
            rows.append(
                {
                    S.VENUE: "kalshi",
                    S.SYMBOL: ticker,
                    S.EVENT_TS: known_ts,
                    S.KNOWN_TS: known_ts,
                    S.EVENT_TS_IMPUTED: True,
                    S.SIDE: side,
                    S.PRICE: int(price),
                    S.SIZE: int(size),
                    S.IS_SNAPSHOT: True,
                }
            )
    return rows


def book_frame(rows: Iterable[dict]) -> pd.DataFrame:
    """Validate rows against the live recorder schema and hand back the frame."""
    frame = pd.DataFrame(list(rows), columns=_BOOK_COLUMNS)
    return S.validate(S.CHANNEL_KALSHI_BOOK, frame)


def simple_book(
    ticker: str = CPI_TICKER,
    known_ts: Optional[datetime] = None,
    yes_bid: int = 40,
    no_bid: int = 58,
) -> pd.DataFrame:
    """A one-snapshot book. ``yes_bid=40, no_bid=58`` implies a 40/42c YES market."""
    when = known_ts or T0
    return book_frame(
        snapshot_rows(ticker, when, yes_levels=((yes_bid, 100),), no_levels=((no_bid, 120),))
    )


def contract(
    ticker: str = CPI_TICKER,
    question: str = "Will CPI year-over-year print above 3.2% for August 2026?",
    category: Category = Category.INFLATION,
) -> ContractRef:
    return ContractRef(ticker, question, category)


def base_rate(probability: float = 0.4) -> BaseRate:
    return BaseRate(
        probability=probability,
        source="FRED CPIAUCSL",
        method="frequency of prints above threshold, 2015-2025",
    )


def forecast(probability: float = 0.6, rationale: str = "Nowcasts run hot.") -> Forecast:
    return Forecast(probability=probability, rationale=rationale, model_id="fake-1")


def response(probability: float, rationale: str = "Because the nowcast says so.") -> str:
    """A well-formed model response for the scripted client."""
    return '{"probability": %s, "rationale": "%s"}' % (probability, rationale)
