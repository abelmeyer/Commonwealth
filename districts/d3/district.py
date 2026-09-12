"""``D3District`` — SPEC §4's District protocol over the recorded Kalshi tape.

D3 is the primary live district (D-143) and the only one whose contracts
**resolve**: every market ends at 0 or 100 cents, and both registered D3
hypotheses (H8 event-market calibration edges, H12 binary-market making) are
scored against that outcome. So this district exposes a third reader the
other districts have no analogue for — ``resolutions(asof)`` — and it obeys
the same rule as everything else: what it returns at ``asof`` is what we
could have known at ``asof``, never what the venue had settled by then.

Nothing here reaches a network or a credential. ``execute()`` returns the
paper stub that refuses: D3 going live first is a decision about capital, not
about what an agent may do (CLAUDE.md hard safety invariants).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, List, Mapping, Optional

import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - typing only
    from holdout import HoldoutBoundary

from cornucopia.recorder import schemas as S

from ..d2.execute import PaperExecutionAdapter
from ..protocol import CostModel, ExecutionAdapter, Instrument, OrderBookState, TradingCalendar
from .universe import VENUE, D3Universe


class AlwaysOpenCalendar:
    """Kalshi's markets trade continuously; every date is a session.

    A real per-contract schedule is a property of each market (its open and
    close times), not of the venue's calendar, and it is carried by the
    recorded rows themselves. Pretending to a daily session grid here would
    invent structure the tape does not have.
    """

    def is_session(self, date: Any) -> bool:
        return True

    def sessions(self, start: Any, end: Any) -> "List[pd.Timestamp]":
        return list(pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize(), freq="D"))

    def next_session(self, date: Any) -> pd.Timestamp:
        return pd.Timestamp(date).normalize() + pd.Timedelta(days=1)

    def prev_session(self, date: Any) -> pd.Timestamp:
        return pd.Timestamp(date).normalize() - pd.Timedelta(days=1)


class D3CostModel:
    """Kalshi's fee schedule as RULES §3 pre-registered it.

    ``costs/fees.py`` owns the exact formula and is tested against the
    worked example in RULES (100 contracts at 50¢ = $1.75); this wrapper is
    the District-protocol shape around it, in basis points of notional, and
    it deliberately delegates rather than restating the numbers — a second
    copy of a fee table is a second thing to get out of date.
    """

    def __call__(self, asset: str, size: float, urgency: float, tod: float) -> "tuple[float, float]":
        from costs.fees import kalshi_trade_fee_usd

        contracts = int(round(abs(float(size))))
        if contracts < 1:
            return (0.0, 0.0)
        # This signature carries no price, so the fee is quoted at its worst
        # case over the range: Kalshi's fee peaks at 50¢ and vanishes toward
        # the extremes, and overstating a cost is the direction SPEC §6
        # requires every assumption to err in.
        price_cents = 50
        notional_usd = contracts * price_cents / 100.0
        fee_usd = kalshi_trade_fee_usd(contracts=contracts, yes_price_cents=price_cents)
        return (10_000.0 * fee_usd / notional_usd, 0.0)


class D3District:
    """SPEC §4 District for Kalshi event markets, over the recorded tape."""

    def __init__(
        self,
        loader: Any,
        universe: Optional[D3Universe] = None,
        calendar: Optional[TradingCalendar] = None,
        cost_model: Optional[CostModel] = None,
        execution: Optional[ExecutionAdapter] = None,
        holdout: Optional["HoldoutBoundary"] = None,
    ) -> None:
        self._loader = loader
        self._universe = universe or D3Universe.from_config(loader)
        self._calendar = calendar or AlwaysOpenCalendar()
        self._cost_model = cost_model or D3CostModel()
        self._execution = execution or PaperExecutionAdapter()
        # D3 is "natively OOS" (RULES §1): every market resolves in the
        # future, so a forward-only district needs no interior holdout window.
        # A boundary is still accepted and enforced when a tribute carries one
        # — the guard belongs to the tribute, not to the district's opinion of
        # itself.
        self._holdout = holdout

    @classmethod
    def for_tribute(cls, loader: Any, frontmatter: "Mapping[str, Any]", **kwargs: Any) -> "D3District":
        """A district clamped to one registered tribute's crystallized holdout."""
        from holdout import boundary_from_manifest

        return cls(loader, holdout=boundary_from_manifest(frontmatter), **kwargs)

    @property
    def holdout(self) -> Optional["HoldoutBoundary"]:
        return self._holdout

    # -- the protocol ---------------------------------------------------------
    def universe(self, asof: "pd.Timestamp") -> "List[Instrument]":
        return self._universe.universe(_utc(asof))

    def bars(self, asof: "pd.Timestamp", lookback: "pd.Timedelta | int") -> pd.DataFrame:
        """Recorded trades for every market in the universe over the window.

        D3 has no OHLCV bars — an event market's "price" is the last trade in
        cents on the YES contract — so this returns the trade rows themselves,
        which is the finest honest answer and what a resampling feature would
        have to start from anyway. ``lookback`` is a ``pd.Timedelta``; a
        session count is refused rather than mapped onto a venue that has no
        sessions.
        """
        asof = _utc(asof)
        if isinstance(lookback, bool) or isinstance(lookback, int):
            raise TypeError(
                "D3 has no trading sessions, so a session count has no meaning here — "
                "pass a pd.Timedelta window"
            )
        if not isinstance(lookback, pd.Timedelta):
            raise TypeError(f"lookback must be a pd.Timedelta, got {type(lookback)!r}")
        start = asof - lookback
        if self._holdout is not None:
            self._holdout.check(start, asof)
        frames = [
            self._loader.load(S.CHANNEL_KALSHI_TRADES, VENUE, instrument.symbol, start, asof)
            for instrument in self.universe(asof)
        ]
        frames = [f for f in frames if f is not None and not f.empty]
        if not frames:
            return pd.DataFrame(columns=list(S.SCHEMAS[S.CHANNEL_KALSHI_TRADES].columns))
        out = pd.concat(frames, ignore_index=True)
        return out.sort_values(S.KNOWN_TS, kind="stable").reset_index(drop=True)

    def book(self, instrument: Instrument, asof: "pd.Timestamp") -> Optional[OrderBookState]:
        """The last book snapshot we had recorded at ``asof``, or ``None``.

        Kalshi's book is polled, not streamed, so "the book at asof" is the
        most recent snapshot whose ``known_ts`` is at or before it — with the
        poll latency left in, because that is what a live strategy would have
        been looking at.
        """
        asof = _utc(asof)
        start = asof - pd.Timedelta(days=1)
        if self._holdout is not None:
            self._holdout.check(start, asof)
        frame = self._loader.load(S.CHANNEL_KALSHI_BOOK, VENUE, instrument.symbol, start, asof)
        if frame is None or frame.empty:
            return None
        latest = frame[S.KNOWN_TS].max()
        snapshot = frame[frame[S.KNOWN_TS] == latest]
        # The venue quotes YES and NO books; the protocol's shape is bids/asks.
        # A YES bid at p is economically a NO ask at 100 - p, but asserting
        # that identity here would bake a model into a reader: the two sides
        # are returned as the venue gave them, in cents, and any transform is
        # a feature's business.
        yes = snapshot[snapshot[S.SIDE] == "yes"].sort_values(S.PRICE, ascending=False)
        no = snapshot[snapshot[S.SIDE] == "no"].sort_values(S.PRICE, ascending=False)
        return OrderBookState(
            instrument=instrument,
            known_ts=latest,
            bids=tuple((float(r[S.PRICE]), float(r[S.SIZE])) for _, r in yes.iterrows()),
            asks=tuple((float(r[S.PRICE]), float(r[S.SIZE])) for _, r in no.iterrows()),
        )

    def resolutions(self, asof: "pd.Timestamp", lookback: "Optional[pd.Timedelta]" = None) -> pd.DataFrame:
        """How markets ended, as known at ``asof`` — D3's scoring input.

        Not part of the District protocol, because no other district has
        outcomes: D1 and D2 instruments do not end. H8 and H12 are both
        scored against these rows, and reading them on ``known_ts`` is what
        keeps that scoring out of the future — a resolution recorded after
        ``asof`` is simply not returned.
        """
        asof = _utc(asof)
        start = asof - lookback if lookback is not None else pd.Timestamp("1970-01-01", tz="UTC")
        if self._holdout is not None:
            self._holdout.check(start, asof)
        frames = [
            self._loader.load(S.CHANNEL_KALSHI_RESOLUTIONS, VENUE, instrument.symbol, start, asof)
            for instrument in self.universe(asof)
        ]
        frames = [f for f in frames if f is not None and not f.empty]
        if not frames:
            return pd.DataFrame(columns=list(S.SCHEMAS[S.CHANNEL_KALSHI_RESOLUTIONS].columns))
        out = pd.concat(frames, ignore_index=True)
        return out.sort_values(S.KNOWN_TS, kind="stable").reset_index(drop=True)

    def costs(self) -> CostModel:
        return self._cost_model

    def execute(self) -> ExecutionAdapter:
        return self._execution

    def calendar(self) -> TradingCalendar:
        return self._calendar


def _utc(ts: Any) -> pd.Timestamp:
    stamp = pd.Timestamp(ts)
    if stamp.tzinfo is None:
        raise ValueError("asof must be tz-aware (UTC)")
    return stamp.tz_convert("UTC")
