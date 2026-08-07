"""Event-driven backtester core (SPEC §6, Track G).

The loop is single-pass and pull-based: events are delivered to the
strategy strictly in ``known_ts`` order, one at a time, wrapped in an
``EventContext`` that exposes only what has already happened. The strategy
callback never receives a dataframe or handle it could use to peek ahead —
there simply is no reference to any future row anywhere in this object.
That is the two-timestamp rule (CLAUDE.md, SPEC §5/§6) enforced
structurally, not by a runtime "did you cheat" check — though the loop
still asserts strict known_ts ordering on its input as a defense-in-depth
guard against a caller building the event stream by hand and getting it
wrong (``build_event_stream`` in ``arena.events`` always gets this right).

The cost model is NOT this module's concern — it is injected (SPEC §6:
``cost(asset, size, urgency, tod) -> (bps_expected, bps_std)``); see
``arena.costs``. Track H owns the real one.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, List, Mapping, Optional

import pandas as pd

from costs.aggregate import DEFAULT_ASSET_PARAMS, AssetCostParams

from arena.costs import AggregateCostModel, CostModel
from arena.events import MarketEvent
from arena.orders import Fill, Order
from arena.portfolio import Portfolio
from arena.pricing import MidPriceTracker
from arena.results import RunResult

_SECONDS_PER_DAY = 86_400.0


def _time_of_day(ts: pd.Timestamp) -> float:
    """Fraction of the UTC day in [0, 1) — the cost model's ``tod`` argument."""
    midnight = ts.normalize()
    return (ts - midnight).total_seconds() / _SECONDS_PER_DAY


@dataclass(frozen=True)
class EventContext:
    """What the strategy sees at one step of the loop — nothing more.

    ``event`` is the single event just delivered; its ``known_ts`` is the
    strategy's "now". ``mid_prices`` is a snapshot of the latest reference
    price per asset as known at this ``known_ts`` (from book/trade/funding
    events observed up to and including this one — never later).
    ``portfolio`` is the live ledger; the strategy may read it to size
    orders but should treat it as read-only (mutating it directly bypasses
    fill accounting and is a user error, not a supported path).
    """

    event: MarketEvent
    known_ts: pd.Timestamp
    mid_prices: Mapping[str, float]
    portfolio: Portfolio


Strategy = Callable[[EventContext], Optional[Iterable[Order]]]


class Engine:
    """Runs a strategy callback over a time-ordered event stream.

    ``events`` must already be sorted by ``known_ts`` — use
    ``arena.events.build_event_stream`` to build it correctly. ``strategy``
    is called once per event and may return zero or more ``Order``s, filled
    immediately (market orders only; no queueing) via ``cost_model``.
    """

    def __init__(
        self,
        events: List[MarketEvent],
        strategy: Strategy,
        cost_model: CostModel,
        starting_cash: float = 1_000_000.0,
        price_tracker: Optional[MidPriceTracker] = None,
    ) -> None:
        """``price_tracker`` defaults to a fresh, private ``MidPriceTracker``
        — the vast majority of callers (every test in ``tests/arena/``, every
        strategy fake) never need to pass one. It exists so a production
        ``cost_model`` that itself needs a live reference price (e.g.
        ``arena.costs.AggregateCostModel``, which must convert an order's
        asset-unit size into the USD notional ``costs.aggregate.cost``
        expects) can be handed the SAME tracker instance the Engine uses to
        price fills, via ``arena.engine.make_production_engine`` — one
        source of truth for "current price," never two trackers that could
        silently drift apart.
        """
        self.events = events
        self.strategy = strategy
        self.cost_model = cost_model
        self.portfolio = Portfolio(starting_cash)
        self._prices = price_tracker if price_tracker is not None else MidPriceTracker()
        self._last_known_ts: Optional[pd.Timestamp] = None
        self._fills: List[Fill] = []
        self._equity_curve: List[tuple] = []

    def run(self) -> RunResult:
        for event in self.events:
            self._advance(event)

        return RunResult.build(
            equity_curve=self._equity_curve,
            fills=self._fills,
            starting_cash=self.portfolio.starting_cash,
        )

    def _advance(self, event: MarketEvent) -> None:
        if self._last_known_ts is not None and event.known_ts < self._last_known_ts:
            raise ValueError(
                f"event stream not sorted by known_ts: got {event.known_ts} after "
                f"{self._last_known_ts} — two-timestamp rule violation "
                "(build the stream with arena.events.build_event_stream)"
            )
        self._last_known_ts = event.known_ts
        self._prices.observe(event)

        ctx = EventContext(
            event=event,
            known_ts=event.known_ts,
            mid_prices=self._prices.snapshot(),
            portfolio=self.portfolio,
        )
        orders = self.strategy(ctx) or ()
        for order in orders:
            self._execute(order)

        self._equity_curve.append((event.known_ts, self.portfolio.equity(self._prices.snapshot())))

    def _execute(self, order: Order) -> None:
        ref_price = self._prices.price(order.asset)
        if ref_price is None:
            raise ValueError(
                f"no reference price yet for asset {order.asset!r} at "
                f"{order.known_ts} — order submitted before any "
                "book/trade/funding event for this asset"
            )

        bps_expected, bps_std = self.cost_model(
            order.asset, order.size, order.urgency, _time_of_day(order.known_ts)
        )
        price = ref_price * (1 + order.side.sign * bps_expected / 1e4)
        fill = Fill(
            order_id=order.order_id,
            asset=order.asset,
            side=order.side,
            size=order.size,
            ref_price=ref_price,
            price=price,
            known_ts=order.known_ts,
            bps_expected=bps_expected,
            bps_std=bps_std,
            bps_realized=bps_expected,
            notional=order.size * price,
            cost_usd=abs(bps_expected) / 1e4 * order.size * ref_price,
        )
        self.portfolio.apply_fill(fill)
        self._fills.append(fill)


def make_production_engine(
    events: List[MarketEvent],
    strategy: Strategy,
    *,
    params: Mapping[str, AssetCostParams] = DEFAULT_ASSET_PARAMS,
    starting_cash: float = 1_000_000.0,
) -> Engine:
    """The one documented path from Track H's real cost stack into the Arena.

    Every other constructor in this module and in ``tests/arena/`` takes a
    ``cost_model`` fake (``tests/arena/fakes.py``) because Track G's charter
    was the engine, not the costs. This is where the SPEC §6 handoff
    actually happens: an ``Engine`` wired to ``costs.aggregate.cost`` (the
    real, RULES §3-implementing cost stack) via ``arena.costs.
    AggregateCostModel``, instead of a trivial fixed-bps fake.

    ``AggregateCostModel`` bridges two unit mismatches between the Arena's
    generic ``CostModel`` contract and Track H's concrete implementation —
    Order.size is asset units but ``costs.aggregate.cost`` wants USD
    notional, and this Engine's ``tod`` is a fraction of the day in [0, 1)
    but ``costs.aggregate.cost`` wants the UTC hour as an int 0-23 — using a
    live reference-price lookup. That lookup is wired to the exact same
    ``MidPriceTracker`` this ``Engine`` uses to price the fill itself (via
    the ``price_tracker`` constructor param), so there is one source of
    truth for "the current price," never a second tracker that could drift.
    """
    tracker = MidPriceTracker()
    cost_model = AggregateCostModel(price_lookup=tracker.price, params=params)
    return Engine(events, strategy, cost_model, starting_cash=starting_cash, price_tracker=tracker)
