"""``D2District`` — SPEC §4's District protocol, implemented for US equities.

Composes the rest of this package: ``D2Universe`` (PIT membership, wrapping
``cornucopia.loaders.PITUniverse``), an injected ``EquityDataSource`` (the
D-007 seam — ``FixtureEquityDataSource`` by default), ``NYSECalendar``,
``D2CostModel``, and the ``PaperExecutionAdapter`` stub. Nothing here reaches
a network or a credential — District 2 is "Never live in v1" (SPEC §4).
"""
from __future__ import annotations

from typing import List, Optional

import pandas as pd

from ..protocol import CostModel, ExecutionAdapter, Instrument, OrderBookState, TradingCalendar
from .calendar import NYSECalendar
from .costs import D2CostModel
from .datasource import EquityDataSource, FixtureEquityDataSource
from .execute import PaperExecutionAdapter
from .schemas import D2_BARS_SCHEMA, KNOWN_TS
from .universe import D2Universe


class D2District:
    """SPEC §4 District for US equities L/S, PAPER via Alpaca paper API."""

    def __init__(
        self,
        universe: Optional[D2Universe] = None,
        source: Optional[EquityDataSource] = None,
        calendar: Optional[NYSECalendar] = None,
        cost_model: Optional[D2CostModel] = None,
        execution: Optional[ExecutionAdapter] = None,
    ) -> None:
        self._universe = universe or D2Universe.from_config()
        self._calendar = calendar or NYSECalendar()
        self._source = source or FixtureEquityDataSource(
            self._universe.pit.listings, calendar=self._calendar
        )
        self._cost_model = cost_model or D2CostModel()
        self._execution = execution or PaperExecutionAdapter()

    def universe(self, asof: "pd.Timestamp") -> List[Instrument]:
        return self._universe.universe(pd.Timestamp(asof))

    def bars(self, asof: "pd.Timestamp", lookback: "pd.Timedelta | int") -> pd.DataFrame:
        """PIT daily OHLCV: only rows with ``known_ts <= asof`` are returned.

        ``lookback`` is either an int (number of trading sessions before
        ``asof``) or a ``pd.Timedelta`` (calendar window before ``asof``).
        """
        asof = pd.Timestamp(asof)
        if asof.tzinfo is None:
            raise ValueError("asof must be tz-aware (UTC)")

        if isinstance(lookback, bool):
            raise TypeError("lookback must be an int (session count) or pd.Timedelta, got bool")
        if isinstance(lookback, int):
            if lookback <= 0:
                raise ValueError(f"lookback (session count) must be > 0, got {lookback!r}")
            # Generous calendar padding so >= `lookback` sessions land in range
            # even across long holiday clusters; sliced back down below.
            pad = pd.Timedelta(days=int(lookback * 2.5) + 14)
            candidates = self._calendar.sessions(asof - pad, asof)
            sessions = candidates[-lookback:]
            start = sessions[0] if sessions else asof
        elif isinstance(lookback, pd.Timedelta):
            start = asof - lookback
        else:
            raise TypeError(
                f"lookback must be an int (session count) or pd.Timedelta, got {type(lookback)!r}"
            )

        symbols = [i.symbol for i in self.universe(asof)]
        if not symbols:
            return pd.DataFrame(columns=list(D2_BARS_SCHEMA.columns))

        raw = self._source.daily_bars(symbols, start, asof)
        # PIT guard: the source may return rows whose known_ts (publication
        # lag applied) falls after asof — those are not yet knowable at asof
        # and must not leak into the result (SPEC §5 two-timestamp rule).
        return raw[raw[KNOWN_TS] <= asof].reset_index(drop=True)

    def book(self, instrument: Instrument, asof: "pd.Timestamp") -> Optional[OrderBookState]:
        """District 2 has no L2 (daily bars only) — always ``None`` (SPEC §4:
        "L2 if available")."""
        return None

    def costs(self) -> CostModel:
        return self._cost_model

    def execute(self) -> ExecutionAdapter:
        return self._execution

    def calendar(self) -> TradingCalendar:
        return self._calendar
