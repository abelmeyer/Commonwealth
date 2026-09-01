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

Recorder gaps (D-122 defect 1)
------------------------------
This loop used to have no notion of a data gap. It marked equity at whatever
event came next, so a position held from one side of a 50-hour recorder
outage to the other was credited with the entire move across it — a move no
strategy could have traded, exited, or been stopped out of, because not one
tick was delivered. That is a P&L accounting error rather than an optimistic
assumption, and on ``fixtures/real/`` it was the dominant term in the result.

The Engine is now gap-aware and its default is to act rather than to
narrate. Under ``arena.gaps.POLICY_FLATTEN``:

* every open position is closed at the last price known BEFORE the blackout,
  paying the full taker cost of a forced exit;
* every working order is pulled (``FillModel.on_gap``);
* the position is re-established at the first REFRESHED price after the
  blackout, paying that cost too.

So the strategy's intended exposure survives the outage, the blind move does
not, and the two forced crossings are charged — which is the direction
RULES §3 permits freely. This is what a live system whose market-data feed
died would have been forced to do, and it is why flattening was chosen over
merely excluding the leg from a P&L series: excluding produces a number no
account could have held, while flattening produces one it could.

**The forced trades are labelled, never hidden.** They carry
``origin='gap_flatten'``/``'gap_reenter'`` in the trade log, they are
excluded from the strategy's own fill-rate accounting, and
``RunResult.gap_report`` carries the count and duration of every gap
together with ``blind_pnl_excluded_usd`` — exactly how much P&L the old
behaviour would have credited. A silently dropped leg would be its own
dishonesty; the fix is measured in the output, not asserted in a docstring.

``POLICY_REFUSE`` rejects a gapped stream outright and ``POLICY_IGNORE``
reproduces the pre-D-122 behaviour (still reporting the gaps it found), so a
run made under either can be re-derived and compared.

The Engine detects gaps by scanning the whole (already fully materialised)
event list at construction, because the tolerance that applies to a silence
depends on which channels bracket it — see ``arena.gaps``. The *action* a
gap triggers is inherently retroactive: nothing in the stream announces a
blackout in advance, so the flattening fill is stamped at the last event
before it and priced at the last price known there. That is a backward
accounting correction, never information handed forward: the strategy is
never told a gap is coming, and the correction can only remove P&L that was
credited across a blind interval.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Mapping, Optional

import pandas as pd

from costs.aggregate import DEFAULT_ASSET_PARAMS, AssetCostParams

from arena.book import BookTracker, BookView
from arena.costs import AggregateCostModel, CostModel
from arena.events import MarketEvent
from arena.fills import ExecutionContext, FillModel, ImmediateFillModel, build_market_fill
# Re-exported, not used here: ``arena.engine._time_of_day`` is a long-standing
# import path (tests/arena/test_engine.py) and the function now lives with the
# fill models, which are the things that need a cost-model ``tod``.
from arena.fills import time_of_day as _time_of_day  # noqa: F401
from arena.gaps import (
    CONTINUITY_CHANNELS,
    GAP_POLICIES,
    POLICY_FLATTEN,
    POLICY_IGNORE,
    POLICY_REFUSE,
    Gap,
    GapLeg,
    GapRefusedError,
    GapReport,
    channel_coverage,
    find_stream_gaps,
)
from arena.orders import (
    ORIGIN_GAP_FLATTEN,
    ORIGIN_GAP_REENTER,
    Fill,
    Order,
    Side,
)
from arena.portfolio import Portfolio
from arena.pricing import MidPriceTracker
from arena.results import RunResult
from arena.taker import BookWalkTaker, TakerModel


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
        gap_policy: str = POLICY_FLATTEN,
        taker_model: Optional[TakerModel] = None,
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

        ``gap_policy`` (``arena.gaps``) decides what a recorder blackout does
        to an open position; it defaults to flattening, which is the honest
        accounting rather than the backward-compatible one. On a stream with
        no gaps — every synthetic fixture, every windowed test — all three
        policies produce identical numbers, so the default changes results
        only where the old numbers were wrong.

        ``taker_model`` (``arena.taker``) walks the recorded L2 book for
        taker fills. Left unset, market orders are priced by ``cost_model``
        alone, exactly as before.
        """
        if gap_policy not in GAP_POLICIES:
            raise ValueError(
                f"gap_policy must be one of {GAP_POLICIES}, got {gap_policy!r}"
            )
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
        self.taker_model = taker_model
        self._exec_ctx = ExecutionContext(
            prices=self._prices,
            book=self._book,
            cost_model=cost_model,
            taker=taker_model,
        )
        self._last_known_ts: Optional[pd.Timestamp] = None
        self._fills: List[Fill] = []
        self._equity_curve: List[tuple] = []
        self._submitted_orders = 0

        # --- gap accounting (D-122 defect 1) ---------------------------------
        self.gap_policy = gap_policy
        self._continuity_channels = tuple(
            sorted(ch for ch in channel_coverage(events) if ch in CONTINUITY_CHANNELS)
        )
        self._gaps: List[Gap] = find_stream_gaps(events)
        # Index of the event that ENDS each gap -> the gap itself. Matched on
        # the (start, end) pair rather than on the start alone, so repeated
        # timestamps in a dense stream cannot bind a gap to the wrong event.
        bounds = {(gap.start, gap.end): gap for gap in self._gaps}
        self._gap_at: Dict[int, Gap] = {}
        for i in range(len(events) - 1):
            gap = bounds.get((events[i].known_ts, events[i + 1].known_ts))
            if gap is not None:
                self._gap_at[i + 1] = gap
        self._gap_legs: List[GapLeg] = []
        self._pending_reentry: Dict[str, tuple] = {}  # asset -> (qty, price, leg_index)
        self._gap_cancelled = 0
        self._gap_unpriced = 0
        self._gap_cost = 0.0

    def run(self) -> RunResult:
        if self._gaps and self.gap_policy == POLICY_REFUSE:
            worst = max(self._gaps, key=lambda g: g.duration)
            raise GapRefusedError(
                f"stream contains {len(self._gaps)} recorder gap(s) totalling "
                f"{sum((g.duration for g in self._gaps), pd.Timedelta(0))} "
                f"(largest {worst.duration}, {worst.start} -> {worst.end}); "
                f"gap_policy={POLICY_REFUSE!r} refuses to evaluate it. Use "
                f"{POLICY_FLATTEN!r} to close and re-open positions around each "
                "blackout, or narrow the window to a gap-free interval."
            )

        for index, event in enumerate(self.events):
            self._advance(index, event)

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
            gap_report=self._gap_report(),
            book_walk=self.taker_model.report() if self.taker_model is not None else None,
        )

    def _gap_report(self) -> GapReport:
        span = (
            self.events[-1].known_ts - self.events[0].known_ts
            if self.events
            else pd.Timedelta(0)
        )
        return GapReport(
            policy=self.gap_policy,
            gaps=tuple(self._gaps),
            span=span,
            legs=tuple(self._gap_legs),
            cancelled_orders=self._gap_cancelled,
            unpriced_legs=self._gap_unpriced,
            forced_cost_usd=self._gap_cost,
            continuity_channels=self._continuity_channels,
        )

    def _advance(self, index: int, event: MarketEvent) -> None:
        if self._last_known_ts is not None and event.known_ts < self._last_known_ts:
            raise ValueError(
                f"event stream not sorted by known_ts: got {event.known_ts} after "
                f"{self._last_known_ts} — two-timestamp rule violation "
                "(build the stream with arena.events.build_event_stream)"
            )

        gap = self._gap_at.get(index)
        if gap is not None and self.gap_policy == POLICY_FLATTEN:
            self._flatten_for_gap(gap)
        self._last_known_ts = event.known_ts

        book_update = self._book.observe(event)
        prices_before = {
            asset: self._prices.price(asset) for asset in self._pending_reentry
        }
        self._prices.observe(event)
        if self._pending_reentry:
            self._reenter_after_gap(event, prices_before)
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

    # --- recorder gaps (D-122 defect 1) -----------------------------------

    def _flatten_for_gap(self, gap: Gap) -> None:
        """Close out at the last price known before the blackout.

        Priced at ``self._prices`` as it stood at the last pre-gap event and
        stamped with that event's ``known_ts`` — the last moment at which
        this trade was possible, and the last price at which it could have
        been done. Nothing from after the gap is consulted here; the post-gap
        price is read only later, at re-entry, and only to *report* what was
        excluded.
        """
        self._gap_cancelled += self.fill_model.on_gap(gap)

        ts = self._last_known_ts
        marks = self._prices.snapshot()
        flattened = False
        for asset, position in sorted(self.portfolio.positions.items()):
            qty = position.qty
            if not qty:
                continue
            price = marks.get(asset)
            if price is None or ts is None:
                # A position with no mark cannot be closed at a price we can
                # defend. It stays open and is counted as such rather than
                # closed at an invented one.
                self._gap_unpriced += 1
                continue
            self._gap_legs.append(
                GapLeg(gap=gap, asset=asset, qty=qty, price_before=float(price))
            )
            self._pending_reentry[asset] = (qty, float(price), len(self._gap_legs) - 1)
            self._record(
                self._forced_fill(
                    asset,
                    Side.SELL if qty > 0 else Side.BUY,
                    abs(qty),
                    float(price),
                    ts,
                    ORIGIN_GAP_FLATTEN,
                )
            )
            flattened = True

        if flattened and ts is not None:
            # A second equity point at the same instant: the run's equity
            # genuinely changed there (by the cost of the forced exits), and
            # a curve that jumped straight from pre-flatten to post-gap would
            # hide it.
            self._equity_curve.append((ts, self.portfolio.equity(self._prices.snapshot())))

    def _reenter_after_gap(
        self, event: MarketEvent, prices_before: Mapping[str, Optional[float]]
    ) -> None:
        """Re-open flattened positions once a genuinely fresh price arrives.

        "Fresh" means the reference price for that asset CHANGED when this
        event was observed. Re-entering on a stale carried-forward price
        would re-create the very leak this is removing: the position would be
        opened at the pre-gap price and then marked at the first post-gap
        one, booking the blackout move a second time. Waiting instead leaves
        the book flat for a few more events, which claims nothing.
        """
        for asset, (qty, price_before, leg_index) in list(self._pending_reentry.items()):
            price_now = self._prices.price(asset)
            if price_now is None or price_now == prices_before.get(asset):
                continue
            del self._pending_reentry[asset]
            leg = self._gap_legs[leg_index]
            self._gap_legs[leg_index] = GapLeg(
                gap=leg.gap,
                asset=leg.asset,
                qty=leg.qty,
                price_before=leg.price_before,
                price_after=float(price_now),
                reentry_ts=event.known_ts,
                blind_pnl_usd=float(qty * (price_now - price_before)),
            )
            self._record(
                self._forced_fill(
                    asset,
                    Side.BUY if qty > 0 else Side.SELL,
                    abs(qty),
                    float(price_now),
                    event.known_ts,
                    ORIGIN_GAP_REENTER,
                )
            )

    def _forced_fill(
        self,
        asset: str,
        side: Side,
        size: float,
        ref_price: float,
        ts: pd.Timestamp,
        origin: str,
    ) -> Fill:
        """A trade the Engine had to make, priced like any other taker order.

        ``urgency=1.0``: a forced exit on a dead feed and the re-entry that
        restores the strategy's intent are both immediate crossings, and
        pricing them any more cheaply than the strategy's own market orders
        would be the Engine granting itself an execution nobody else gets.
        """
        order = Order(asset=asset, side=side, size=size, known_ts=ts, urgency=1.0)
        fill = build_market_fill(
            order,
            size,
            ref_price,
            ts,
            self._exec_ctx,
            model=self.fill_model.name,
            arrival_ts=ts,
            origin=origin,
        )
        self._gap_cost += fill.cost_usd
        return fill


def make_production_engine(
    events: List[MarketEvent],
    strategy: Strategy,
    *,
    params: Mapping[str, AssetCostParams] = DEFAULT_ASSET_PARAMS,
    starting_cash: float = 1_000_000.0,
    fill_model: Optional[FillModel] = None,
    gap_policy: str = POLICY_FLATTEN,
    strict_book_walk: bool = False,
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

    Since D-122 this is also where the L2 book walk RULES §3 D1 requires is
    attached (``arena.taker.BookWalkTaker``), sharing the one ``BookTracker``
    the Engine feeds. ``strict_book_walk=True`` makes a taker fill that
    cannot be priced from the recorded book an error instead of a reported
    shortfall — the setting a fully D1-compliant run would use, and the one
    today's recorded book cannot satisfy (see ``arena.taker``).
    """
    tracker = MidPriceTracker()
    book = BookTracker()
    cost_model = AggregateCostModel(price_lookup=tracker.price, params=params)
    return Engine(
        events,
        strategy,
        cost_model,
        starting_cash=starting_cash,
        price_tracker=tracker,
        fill_model=fill_model,
        book_tracker=book,
        gap_policy=gap_policy,
        taker_model=BookWalkTaker(book, params=params, strict=strict_book_walk),
    )
