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

Neither is the *fill* model, since Track X: whether an order fills at all is
a separate question from what it costs, and conflating them is what let the
original engine fill every order unconditionally. It is injected the same
way — see ``arena.fills``. The default remains ``ImmediateFillModel``, the
original behavior, so nothing that ran before this change runs differently
after it; ``TouchFillModel`` and ``QueueFillModel`` are the optimistic and
conservative bounds whose disagreement ``arena.spread`` reports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, List, Mapping, Optional

import pandas as pd

from costs.aggregate import DEFAULT_ASSET_PARAMS, AssetCostParams

from arena.book import BookTracker, BookView
from arena.costs import AggregateCostModel, CostModel
from arena.events import MarketEvent
from arena.fills import ExecutionContext, FillModel, ImmediateFillModel
# Re-exported, not used here: ``arena.engine._time_of_day`` is a long-standing
# import path (tests/arena/test_engine.py) and the function now lives with the
# fill models, which are the things that need a cost-model ``tod``.
from arena.fills import time_of_day as _time_of_day  # noqa: F401
from arena.orders import Fill, Order
from arena.portfolio import Portfolio
from arena.pricing import MidPriceTracker
from arena.results import RunResult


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

    ``book`` is a read-only view of the reconstructed L2 depth
    (``arena.book.BookView``) — the touch and the size at any level, as of
    the last complete book tick. It is here because a passive strategy has
    to know where the touch is: quoting a limit price without it is
    guessing, and a queue-position fill model you cannot place a
    well-formed order into is not usable. The view exposes reads only, and
    only of already-delivered ticks, so the sealed-surface property this
    class is built on (D-069) is unchanged: there is still no field
    anywhere on this object through which a future ``known_ts`` can be
    reached.
    """

    event: MarketEvent
    known_ts: pd.Timestamp
    mid_prices: Mapping[str, float]
    portfolio: Portfolio
    # Defaults to an empty book so a caller hand-building a context to
    # exercise a strategy (as several tests do) is not forced to construct
    # depth it does not care about. The Engine always passes a real view.
    book: BookView = field(default_factory=lambda: BookTracker().view())


Strategy = Callable[[EventContext], Optional[Iterable[Order]]]


class Engine:
    """Runs a strategy callback over a time-ordered event stream.

    ``events`` must already be sorted by ``known_ts`` — use
    ``arena.events.build_event_stream`` to build it correctly. ``strategy``
    is called once per event and may return zero or more ``Order``s, executed
    through the injected ``fill_model`` and priced through ``cost_model``.

    Within one event the order is: observe the event, settle any resting
    orders it fills, then call the strategy. So the strategy sees a portfolio
    that already includes fills caused by this very event — the standard
    backtest convention, and one worth naming because it is mildly optimistic:
    a live strategy learns of its own fills with a delay of its own. Fill
    *notification* latency is not modelled; ``arena.latency`` covers the two
    delays that change whether an order fills at all, which is the question
    this track was opened on.
    """

    def __init__(
        self,
        events: List[MarketEvent],
        strategy: Strategy,
        cost_model: CostModel,
        starting_cash: float = 1_000_000.0,
        price_tracker: Optional[MidPriceTracker] = None,
        fill_model: Optional[FillModel] = None,
        book_tracker: Optional[BookTracker] = None,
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

        ``fill_model`` defaults to ``arena.fills.ImmediateFillModel`` — the
        behavior this Engine had before Track X, kept as the default so that
        adding a fill model changed no existing result. ``book_tracker``
        exists for the same reason ``price_tracker`` does: so a caller that
        needs to read the reconstructed depth itself shares the Engine's one
        instance rather than assembling a second, divergent copy.
        """
        self.events = events
        self.strategy = strategy
        self.cost_model = cost_model
        self.portfolio = Portfolio(starting_cash)
        self._prices = price_tracker if price_tracker is not None else MidPriceTracker()
        self._book = book_tracker if book_tracker is not None else BookTracker()
        self._book_view = self._book.view()
        self.fill_model: FillModel = (
            fill_model if fill_model is not None else ImmediateFillModel()
        )
        self._exec_ctx = ExecutionContext(
            prices=self._prices, book=self._book, cost_model=cost_model
        )
        self._last_known_ts: Optional[pd.Timestamp] = None
        self._fills: List[Fill] = []
        self._equity_curve: List[tuple] = []
        self._submitted_orders = 0

    def run(self) -> RunResult:
        for event in self.events:
            self._advance(event)

        # Orders still open at end of stream never filled. They are not an
        # error and not a rounding detail: for a passive strategy under the
        # queue model they are most of the story, so they are counted, not
        # dropped.
        open_orders = list(self.fill_model.open_orders())
        return RunResult.build(
            equity_curve=self._equity_curve,
            fills=self._fills,
            starting_cash=self.portfolio.starting_cash,
            fill_model=self.fill_model.name,
            submitted_orders=self._submitted_orders,
            unfilled_orders=len(open_orders),
            unfilled_size=sum(o.remaining for o in open_orders),
        )

    def _advance(self, event: MarketEvent) -> None:
        if self._last_known_ts is not None and event.known_ts < self._last_known_ts:
            raise ValueError(
                f"event stream not sorted by known_ts: got {event.known_ts} after "
                f"{self._last_known_ts} — two-timestamp rule violation "
                "(build the stream with arena.events.build_event_stream)"
            )
        self._last_known_ts = event.known_ts

        book_update = self._book.observe(event)
        self._prices.observe(event)
        for fill in self.fill_model.on_event(event, book_update, self._exec_ctx):
            self._record(fill)

        ctx = EventContext(
            event=event,
            known_ts=event.known_ts,
            mid_prices=self._prices.snapshot(),
            portfolio=self.portfolio,
            book=self._book_view,
        )
        orders = self.strategy(ctx) or ()
        for order in orders:
            self._execute(order, event.known_ts)

        self._equity_curve.append((event.known_ts, self.portfolio.equity(self._prices.snapshot())))

    def _execute(self, order: Order, now: pd.Timestamp) -> None:
        self._submitted_orders += 1
        for fill in self.fill_model.submit(order, self._exec_ctx, now):
            self._record(fill)

    def _record(self, fill: Fill) -> None:
        self.portfolio.apply_fill(fill)
        self._fills.append(fill)


def make_production_engine(
    events: List[MarketEvent],
    strategy: Strategy,
    *,
    params: Mapping[str, AssetCostParams] = DEFAULT_ASSET_PARAMS,
    starting_cash: float = 1_000_000.0,
    fill_model: Optional[FillModel] = None,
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

    ``fill_model`` is passed straight through, so the real cost stack and a
    queue-position fill model compose rather than competing: costs answer
    "what did crossing cost?", the fill model answers "did we trade at all?".
    Left unset it is the immediate model, matching this function's behavior
    before Track X.
    """
    tracker = MidPriceTracker()
    cost_model = AggregateCostModel(price_lookup=tracker.price, params=params)
    return Engine(
        events,
        strategy,
        cost_model,
        starting_cash=starting_cash,
        price_tracker=tracker,
        fill_model=fill_model,
    )
