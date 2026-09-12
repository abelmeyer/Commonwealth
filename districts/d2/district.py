"""``D2District`` — SPEC §4's District protocol, implemented for US equities.

Composes the rest of this package: ``D2Universe`` (PIT membership, wrapping
``cornucopia.loaders.PITUniverse``), an injected ``EquityDataSource`` (the
D-007 seam — ``FixtureEquityDataSource`` by default), ``NYSECalendar``,
``D2CostModel``, and the ``PaperExecutionAdapter`` stub. Nothing here reaches
a network or a credential — District 2 is "Never live in v1" (SPEC §4).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, List, Mapping, Optional

import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - typing only
    from holdout import HoldoutBoundary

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
        holdout: Optional["HoldoutBoundary"] = None,
    ) -> None:
        self._universe = universe or D2Universe.from_config()
        self._calendar = calendar or NYSECalendar()
        self._source = source or FixtureEquityDataSource(
            self._universe.pit.listings, calendar=self._calendar
        )
        self._cost_model = cost_model or D2CostModel()
        self._execution = execution or PaperExecutionAdapter()
        # D2's holdout is FIXED (RULES §1: 2024-07-01 → 2026-06-30), so unlike
        # D1 there is no per-tribute date to crystallize — but the district
        # still refuses to serve it only when a boundary is supplied, because
        # a district built for QC or for pre-registration exploration is a
        # legitimate reader of the whole history. `for_tribute` is how
        # research gets one that refuses (red-team H2, D-120).
        self._holdout = holdout

    @classmethod
    def from_wrds(
        cls,
        universe_path: "Optional[Any]" = None,
        connection: "Optional[Any]" = None,
        username: "Optional[str]" = None,
        venue: str = "ALPACA",
        **kwargs: Any,
    ) -> "D2District":
        """The real District 2: CRSP membership on disk, CRSP prices on WRDS.

        The default ``D2District()`` pairs the five-name illustrative fixture
        with ``FixtureEquityDataSource`` — machinery, not data. This pairs the
        membership table ``districts.d2.universe_loader`` wrote (every
        common-share listing interval, delisted names included) with
        :class:`~districts.d2.wrds_source.WRDSEquityDataSource`, so
        ``universe(asof)`` and ``bars()`` both answer from CRSP.

        ``connection`` is injectable so the tests drive the whole path with a
        fake; the default opens a real WRDS session, which is the only thing
        in District 2 that touches a network. The D2 holdout stays refused at
        the source either way (RULES §1, enforced in ``wrds_source``).
        """
        from .wrds_source import WRDSEquityDataSource

        universe = D2Universe.from_store(universe_path)
        if connection is None:
            source = WRDSEquityDataSource.connect(username=username, venue=venue)
        else:
            source = WRDSEquityDataSource(connection, venue=venue)
        return cls(universe=universe, source=source, **kwargs)

    @classmethod
    def for_tribute(cls, frontmatter: "Mapping[str, Any]", **kwargs: Any) -> "D2District":
        """A district clamped to one registered tribute's crystallized holdout.

        Raises :class:`holdout.HoldoutReachError` when the manifest carries no
        snapshot — an unregistered manifest has no boundary to enforce.
        """
        from holdout import boundary_from_manifest

        return cls(holdout=boundary_from_manifest(frontmatter), **kwargs)

    @property
    def holdout(self) -> Optional["HoldoutBoundary"]:
        return self._holdout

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

        if self._holdout is not None:
            # Before the universe is even resolved, and before the source is
            # touched: a refusal must not depend on what happens to be in the
            # data. D2's holdout is an interior window, so an innocent-looking
            # lookback that merely clips its edge is still a holdout read.
            self._holdout.check(start, asof)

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
