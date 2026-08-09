"""The District protocol (SPEC §4) — one interface every asset-class plugin implements.

    class District(Protocol):
        def universe(self, asof: datetime) -> list[Instrument]      # PIT universe incl. delisted
        def bars(self, asof, lookback) -> Frame                      # PIT market data
        def book(self, instrument, asof) -> OrderBookState | None    # L2 if available
        def costs(self) -> CostModel                                 # fees, funding, impact params
        def execute(self) -> ExecutionAdapter                        # live/paper adapter
        def calendar(self) -> TradingCalendar

No district existed in code before this track, so the supporting value types
(``Instrument``, ``OrderBookState``, ``TradingCalendar``, ``ExecutionAdapter``,
``CostModel``) are defined here rather than duplicated per district. They are
structural (``Protocol`` / plain dataclasses) so a future D1 or D3 module can
satisfy this same contract without importing anything district-specific from
here beyond these shapes.

``CostModel`` is deliberately NOT imported from ``arena.costs`` — same
signature, kept decoupled by structural typing (PEP 544) so ``districts/``
does not depend on ``arena/`` package internals it does not own.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Protocol, Tuple

import pandas as pd


@dataclass(frozen=True)
class Instrument:
    """One tradeable name, as returned by ``District.universe(asof)``.

    ``listed_ts`` / ``delisted_ts`` mirror ``cornucopia.loaders.universe.Listing``
    (the membership interval that produced this instrument for a given
    ``asof``) so callers can see *why* a name is or isn't in the universe
    without a second lookup. ``delisted_ts`` is ``None`` for a name still
    listed today.
    """

    symbol: str
    venue: str
    listed_ts: pd.Timestamp
    delisted_ts: Optional[pd.Timestamp] = None
    cik: Optional[int] = None


@dataclass(frozen=True)
class OrderBookState:
    """L2 snapshot, if the district has one (SPEC §4: "L2 if available").

    D2 has no book — daily bars only — so ``D2District.book`` always returns
    ``None``. Kept minimal and generic for a future L2-bearing district.
    """

    instrument: Instrument
    known_ts: pd.Timestamp
    bids: Tuple[Tuple[float, float], ...]  # (price, size), best first
    asks: Tuple[Tuple[float, float], ...]


class TradingCalendar(Protocol):
    """When a district's venue is open to trade — PIT-irrelevant (structural,
    not derived from recorded data) but still asof-scoped where a rule itself
    changed over time (e.g. a holiday added in a later year)."""

    def is_session(self, date: "datetime | pd.Timestamp") -> bool:
        """True if ``date`` (calendar date, tz-naive or UTC midnight) is a trading day."""
        ...

    def sessions(self, start: "datetime | pd.Timestamp", end: "datetime | pd.Timestamp") -> List[pd.Timestamp]:
        """Trading days in ``[start, end]``, inclusive, ascending."""
        ...

    def next_session(self, date: "datetime | pd.Timestamp") -> pd.Timestamp:
        """The first trading day strictly after ``date``."""
        ...

    def prev_session(self, date: "datetime | pd.Timestamp") -> pd.Timestamp:
        """The last trading day strictly before ``date``."""
        ...


class CostModel(Protocol):
    """SPEC §6 aggregate signature, structurally identical to ``arena.costs.CostModel``."""

    def __call__(self, asset: str, size: float, urgency: float, tod: float) -> Tuple[float, float]:
        """Return (bps_expected, bps_std) for a trade of this size/urgency/tod."""
        ...


class ExecutionAdapter(Protocol):
    """Live/paper order adapter (SPEC §4). No district built here may place a
    real order without explicit human-approved wiring — CLAUDE.md hard
    safety invariants bind every ``ExecutionAdapter`` implementation."""

    #: e.g. "paper_stub", "paper", "live" — never defaults to "live".
    mode: str

    def submit_order(
        self, instrument: Instrument, side: str, size: float, order_type: str = "market"
    ) -> "object":
        """Submit an order. Implementations MAY refuse (e.g. a stub with no
        live wiring); they must never place a real order without an explicit,
        human-approved execution path."""
        ...


class District(Protocol):
    """SPEC §4's asset-class plugin interface."""

    def universe(self, asof: "datetime | pd.Timestamp") -> List[Instrument]:
        ...

    def bars(self, asof: "datetime | pd.Timestamp", lookback: "pd.Timedelta | int") -> pd.DataFrame:
        ...

    def book(self, instrument: Instrument, asof: "datetime | pd.Timestamp") -> Optional[OrderBookState]:
        ...

    def costs(self) -> CostModel:
        ...

    def execute(self) -> ExecutionAdapter:
        ...

    def calendar(self) -> TradingCalendar:
        ...
