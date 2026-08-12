"""Fill models: how an order becomes a trade (SPEC §6, D-095, Track X).

The Engine used to answer "did my order fill?" with "yes." Every order,
every time, at submission. For a market order that is defensible. For a
passive limit order it is the single most flattering assumption a backtest
can make, and it is invisible in the output: the equity curve of a strategy
that would never have been filled looks exactly like one that would.

This module replaces that silence with a *choice between named
assumptions*, and — the part that matters — makes the disagreement between
them a reportable number (``arena.spread``).

Three models, sharing one implementation of everything they agree on:

``ImmediateFillModel`` (default)
    The legacy behavior, preserved bit-for-bit: fill at submission, full
    size, no latency, no book. Keeping it is not nostalgia — every existing
    Arena result was produced under it, and a baseline you have deleted is a
    baseline you can no longer compare against.

``TouchFillModel`` (the optimistic bound)
    Latency-aware and book-aware, but blind to the queue: a resting limit
    order fills in full the first time a trade prints at or through its
    price. This is what a naive backtester does. It is the *upper* bound on
    how well a passive strategy could possibly have done.

``QueueFillModel`` (the conservative bound)
    The same, plus the question the others never ask: was our order actually
    reached? An order at price P joins behind the size already visible at P
    and fills only once that size is consumed.

**Read the spread, not either number.** Neither bound is "the truth". The
optimistic model says what you get if you are always first in the queue; the
conservative model says what you get if you are always last and no one in
front of you ever gives up. The real strategy lives between them, and the
*width* of that interval is the quantity this track exists to produce: it
bounds how much of a backtest's P&L is a fill assumption rather than an
edge. A strategy whose two runs nearly agree is robust to fill assumptions.
One whose P&L collapses under the queue model has been reporting a queue
position it never earned.

Queue accounting, precisely
---------------------------
A resting BUY at P (a bid) starts with ``queue_ahead`` = the visible size at
P, and:

* a trade at P (taker sell) first consumes ``queue_ahead``; only the volume
  left over after the queue is exhausted fills us, up to our remaining size;
* a trade strictly *below* P means the market traded through our level —
  price-time priority says everything at P and better was consumed first, so
  we are filled in full;
* a trade above P does not touch us.

Sells mirror this exactly. The taker side is checked as well as the price
(only taker sells consume bids), which is both more correct and strictly
more conservative than matching on price alone.

Cancellations: the one real judgment call
-----------------------------------------
When the size at our level drops by more than the volume we watched trade
there, someone cancelled. Whether that helps us depends on whether they were
*in front of* us — and the recorded L2 feed cannot tell us, because it never
carried per-order identity in the first place.

``cancel_ahead_fraction`` names the assumption instead of burying it.
**Default 0.0: every cancellation is assumed to have been behind us**, so
cancels never advance our queue position and only trades do. That is the
strictest reading, and it is the default because an unjustified assumption
should cost you P&L in the backtest, not earn it. 1.0 assumes every cancel
was ahead of us; values between interpolate. Note what is deliberately
*absent*: the queue is never clamped down to the level's current visible
size. Such a clamp looks like a harmless sanity check and is in fact
``cancel_ahead_fraction = 1.0`` applied behind the operator's back.

One shared implementation (SPEC §6)
-----------------------------------
There is no Arena-only shortcut here. These models take an order, a book, a
clock and a cost model, and hold no reference to the backtest loop, to
historical dataframes, or to anything a live execution path could not supply
tick-by-tick: ``arena.book.BookTracker`` is fed one event at a time and
``ExecutionContext`` is three live handles. A live order router shares this
module rather than reimplementing it, which is the entire point — a fill
assumption that only exists in the backtest is a fill assumption nobody
ever reconciles against reality.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Protocol, Sequence

import pandas as pd

from cornucopia.recorder import schemas as S

from arena.book import ASK, BID, BookTracker, BookUpdate, LevelChange, price_key
from arena.costs import CostModel
from arena.events import MarketEvent
from arena.gaps import Gap
from arena.taker import TakerModel
from arena.latency import ZERO_LATENCY, LatencyModel
from arena.orders import ORIGIN_STRATEGY, Fill, Order, OrderType, Side
from arena.pricing import MidPriceTracker

_SECONDS_PER_DAY = 86_400.0

# Prices come off the wire as floats; two quotes of the same venue tick can
# differ in the last bit. This tolerance decides "is the trade AT my limit or
# THROUGH it", so it is relative — an absolute epsilon that works for a $3
# altcoin is meaningless at $50,000 BTC.
_PRICE_RTOL = 1e-9


def time_of_day(ts: pd.Timestamp) -> float:
    """Fraction of the UTC day in [0, 1) — the cost model's ``tod`` argument."""
    midnight = ts.normalize()
    return (ts - midnight).total_seconds() / _SECONDS_PER_DAY


def book_side_for(side: Side) -> str:
    """Which side of the book a resting order of this side sits on."""
    return BID if side is Side.BUY else ASK


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= _PRICE_RTOL * max(1.0, abs(a), abs(b))


@dataclass(frozen=True)
class ExecutionContext:
    """The live handles a fill model needs — no history, no future.

    Deliberately *objects*, not snapshots: a live router holds exactly these
    (a price feed, a book, a cost estimator, a book-walking taker model) and
    passes the same thing in. Nothing here can be indexed by a future
    timestamp.

    ``taker`` is optional and defaults to absent so that every existing
    caller — the fakes in ``tests/arena``, any hand-built context — keeps its
    old behaviour exactly. ``arena.engine.make_production_engine`` attaches a
    real one.
    """

    prices: MidPriceTracker
    book: BookTracker
    cost_model: CostModel
    taker: Optional["TakerModel"] = None


@dataclass
class RestingOrder:
    """An order the venue has (or will have) — the fill model's working state."""

    order: Order
    arrival_ts: pd.Timestamp
    remaining: float
    admitted: bool = False
    admitted_ts: Optional[pd.Timestamp] = None
    queue_ahead: float = 0.0
    queue_ahead_at_entry: float = 0.0
    # Volume seen trading at our level since the last book tick committed;
    # netted against that tick's size decrease to isolate cancellations.
    traded_since_commit: float = 0.0

    @property
    def is_open(self) -> bool:
        return self.remaining > 0


class FillModel(Protocol):
    """What the Engine requires of any fill model."""

    name: str

    def submit(
        self, order: Order, ctx: ExecutionContext, now: pd.Timestamp
    ) -> List[Fill]:
        """Accept an order; return any fills that happen immediately."""
        ...

    def on_event(
        self, event: MarketEvent, update: BookUpdate, ctx: ExecutionContext
    ) -> List[Fill]:
        """Advance resting orders against one market event."""
        ...

    def open_orders(self) -> Sequence[RestingOrder]:
        """Orders still unfilled — the count the fill-rate metric needs."""
        ...

    def on_gap(self, gap: "Gap") -> int:
        """The recorder went dark; return how many working orders were pulled.

        A resting order that survives a blackout is the fill-layer version of
        D-122's defect 1: the first post-gap print can be two days past our
        limit, and a model that matches on "did a trade reach my price?"
        would fill it in full at that limit — booking the entire blackout
        move as price improvement on an order nobody could have managed.
        Every model therefore treats a gap as a cancel: a feed blackout means
        the quotes come down, and re-quoting afterwards is the strategy's
        decision, made on post-gap information like any other.
        """
        ...


# --- fill construction, shared by every model --------------------------------


def _require_ref_price(ctx: ExecutionContext, asset: str, ts: pd.Timestamp) -> float:
    price = ctx.prices.price(asset)
    if price is None:
        raise ValueError(
            f"no reference price yet for asset {asset!r} at {ts} — order "
            "submitted before any book/trade/funding event for this asset"
        )
    return price


def build_market_fill(
    order: Order,
    size: float,
    ref_price: float,
    ts: pd.Timestamp,
    ctx: ExecutionContext,
    *,
    model: str,
    arrival_ts: Optional[pd.Timestamp] = None,
    remaining_after: float = 0.0,
    origin: str = ORIGIN_STRATEGY,
) -> Fill:
    """A liquidity-taking fill: the cost model sets the price.

    When an ``arena.taker.BookWalkTaker`` is present on the context, the
    recorded L2 book is walked as well and its verdict is applied on top of
    the parametric estimate — see that module for the ratchet's semantics and
    for why it is a ratchet rather than a replacement. With no taker attached
    (every ``tests/arena`` fake, every pre-D-122 caller) this behaves exactly
    as it did: the injected cost model alone sets the price.
    """
    bps_expected, bps_std = ctx.cost_model(
        order.asset, size, order.urgency, time_of_day(ts)
    )
    walk = ctx.taker.walk(order, size, ref_price, ts) if ctx.taker is not None else None
    excess = walk.excess_bps if walk is not None else 0.0
    bps_expected += excess
    price = ref_price * (1 + order.side.sign * bps_expected / 1e4)
    return Fill(
        order_id=order.order_id,
        asset=order.asset,
        side=order.side,
        size=size,
        ref_price=ref_price,
        price=price,
        known_ts=ts,
        bps_expected=bps_expected,
        bps_std=bps_std,
        bps_realized=bps_expected,
        notional=size * price,
        cost_usd=abs(bps_expected) / 1e4 * size * ref_price,
        order_type=order.order_type,
        fill_model=model,
        arrival_ts=arrival_ts,
        queue_ahead_at_entry=None,
        remaining_after=remaining_after,
        origin=origin,
        walk_status=walk.status if walk is not None else None,
        walk_slippage_bps=walk.slippage_bps if walk is not None else None,
        walk_levels=walk.levels_walked if walk is not None else None,
        walk_excess_bps=excess,
    )


def build_limit_fill(
    order: Order,
    size: float,
    ref_price: float,
    ts: pd.Timestamp,
    ctx: ExecutionContext,
    *,
    model: str,
    arrival_ts: Optional[pd.Timestamp] = None,
    queue_ahead_at_entry: Optional[float] = None,
    remaining_after: float = 0.0,
) -> Fill:
    """A fill at the order's own limit price.

    The cost model is still consulted and its estimate recorded, but it is
    NOT applied to the price. It cannot be: the SPEC §6 aggregate bundles
    spread-crossing into its bps, and charging a maker for crossing a spread
    it just earned would double-count in the wrong direction. What the fill
    actually cost is measured instead — ``bps_realized`` against the
    reference price at execution.

    Known limitation, stated rather than hidden: maker *fees* are therefore
    not charged on limit fills. Splitting a fee-only component out of the
    aggregate is a change to ``costs/``, which this track does not own.
    Passive-strategy P&L from these models is accordingly pre-fee, and the
    gap is a fixed per-notional haircut, not a fill-model artifact.
    """
    price = float(order.limit_price)
    bps_expected, bps_std = ctx.cost_model(
        order.asset, size, order.urgency, time_of_day(ts)
    )
    bps_realized = order.side.sign * (price - ref_price) / ref_price * 1e4
    return Fill(
        order_id=order.order_id,
        asset=order.asset,
        side=order.side,
        size=size,
        ref_price=ref_price,
        price=price,
        known_ts=ts,
        bps_expected=bps_expected,
        bps_std=bps_std,
        bps_realized=bps_realized,
        notional=size * price,
        cost_usd=bps_realized / 1e4 * size * ref_price,
        order_type=order.order_type,
        fill_model=model,
        arrival_ts=arrival_ts,
        queue_ahead_at_entry=queue_ahead_at_entry,
        remaining_after=remaining_after,
    )


# --- the models --------------------------------------------------------------


class ImmediateFillModel:
    """Everything fills, in full, the instant it is submitted.

    The Engine's original behavior, kept as the default so that no existing
    Arena run, sweep cell or acceptance test changes its numbers by this
    track landing. It ignores latency and the book entirely — that is not an
    oversight, it is the definition of the baseline.
    """

    name = "immediate"

    def submit(
        self, order: Order, ctx: ExecutionContext, now: pd.Timestamp
    ) -> List[Fill]:
        ref_price = _require_ref_price(ctx, order.asset, order.known_ts)
        if order.order_type is OrderType.LIMIT:
            return [
                build_limit_fill(
                    order,
                    order.size,
                    ref_price,
                    order.known_ts,
                    ctx,
                    model=self.name,
                    arrival_ts=order.known_ts,
                    queue_ahead_at_entry=0.0,
                )
            ]
        return [
            build_market_fill(
                order,
                order.size,
                ref_price,
                order.known_ts,
                ctx,
                model=self.name,
                arrival_ts=order.known_ts,
            )
        ]

    def on_event(
        self, event: MarketEvent, update: BookUpdate, ctx: ExecutionContext
    ) -> List[Fill]:
        return []

    def open_orders(self) -> Sequence[RestingOrder]:
        return ()

    def on_gap(self, gap: "Gap") -> int:
        return 0  # nothing ever rests under this model


class _RestingFillModel:
    """Shared machinery for the latency-aware models.

    Everything the optimistic and conservative models agree on lives here:
    when an order arrives, how a market order is priced, how a marketable
    limit order is treated, how a trade-through is recognised. The subclasses
    differ in exactly two methods — how much size sits in front of a joining
    order, and how much of a trade at our level is available to us. That is
    the whole of the disagreement, which is how it should be: if the two
    models differed in any other respect, the spread between them would not
    isolate the fill assumption.
    """

    name = "resting"

    def __init__(self, latency: Optional[LatencyModel] = None) -> None:
        self.latency = latency if latency is not None else ZERO_LATENCY
        self._pending: List[RestingOrder] = []  # in flight to the venue
        self._resting: List[RestingOrder] = []  # live on the book

    # -- FillModel ---------------------------------------------------------

    def submit(
        self, order: Order, ctx: ExecutionContext, now: pd.Timestamp
    ) -> List[Fill]:
        resting = RestingOrder(
            order=order,
            arrival_ts=self.latency.arrival_ts(order.known_ts),
            remaining=order.size,
        )
        if resting.arrival_ts <= now:
            return self._admit(resting, ctx, now)
        self._pending.append(resting)
        return []

    def on_event(
        self, event: MarketEvent, update: BookUpdate, ctx: ExecutionContext
    ) -> List[Fill]:
        fills: List[Fill] = []

        # 1. Book ticks that just committed. Applied BEFORE admitting new
        #    arrivals: an order joining now reads its queue from the book
        #    those changes have already been folded into, so crediting them
        #    to it as well would count the same cancellation twice.
        if update:
            self._on_book_update(update)

        # 2. Orders whose flight time has elapsed.
        if self._pending:
            still_in_flight: List[RestingOrder] = []
            for resting in self._pending:
                if resting.arrival_ts <= event.known_ts:
                    fills.extend(self._admit(resting, ctx, event.known_ts))
                else:
                    still_in_flight.append(resting)
            self._pending = still_in_flight

        # 3. The event itself.
        if event.channel == S.CHANNEL_TRADES and self._resting:
            fills.extend(self._on_trade(event, ctx))

        self._sweep_filled()
        return fills

    def open_orders(self) -> Sequence[RestingOrder]:
        """Both the in-flight and the resting-but-unfilled orders.

        In-flight orders count as open: from the strategy's point of view an
        order that never arrived and an order that arrived and never filled
        are the same disappointment.
        """
        return tuple(self._pending) + tuple(self._resting)

    def on_gap(self, gap: "Gap") -> int:
        """Pull every working order — see ``FillModel.on_gap``."""
        pulled = len(self._pending) + len(self._resting)
        self._pending = []
        self._resting = []
        return pulled

    # -- subclass hooks ----------------------------------------------------

    def _initial_queue_ahead(self, order: Order, ctx: ExecutionContext) -> float:
        raise NotImplementedError

    def _consume_trade_at_level(self, resting: RestingOrder, trade_size: float) -> float:
        """Return how much of ``trade_size`` reaches this order."""
        raise NotImplementedError

    def _credit_cancellation(self, resting: RestingOrder, unexplained: float) -> None:
        """Advance the queue for cancellations this model believes were ahead."""

    # -- admission ---------------------------------------------------------

    def _admit(
        self, resting: RestingOrder, ctx: ExecutionContext, ts: pd.Timestamp
    ) -> List[Fill]:
        resting.admitted = True
        resting.admitted_ts = ts
        order = resting.order

        if order.order_type is OrderType.MARKET:
            return [self._take_liquidity(resting, ctx, ts)]

        if self._is_marketable(order, ctx):
            # A limit order priced through the far touch is not passive: it
            # crosses on arrival and takes whatever it needs. Filled at its
            # own limit price, which is the conservative read (the venue
            # would price-improve it to the resting quote); depth-walking a
            # taker order is the ``costs/`` L2-walk model's job, reached
            # through the injected cost model on MARKET orders.
            ref_price = _require_ref_price(ctx, order.asset, ts)
            size, resting.remaining = resting.remaining, 0.0
            return [
                build_limit_fill(
                    order,
                    size,
                    ref_price,
                    ts,
                    ctx,
                    model=self.name,
                    arrival_ts=resting.arrival_ts,
                    queue_ahead_at_entry=0.0,
                    remaining_after=0.0,
                )
            ]

        resting.queue_ahead = self._initial_queue_ahead(order, ctx)
        resting.queue_ahead_at_entry = resting.queue_ahead
        self._resting.append(resting)
        return []

    def _take_liquidity(
        self, resting: RestingOrder, ctx: ExecutionContext, ts: pd.Timestamp
    ) -> Fill:
        order = resting.order
        ref_price = _require_ref_price(ctx, order.asset, ts)
        size, resting.remaining = resting.remaining, 0.0
        return build_market_fill(
            order,
            size,
            ref_price,
            ts,
            ctx,
            model=self.name,
            arrival_ts=resting.arrival_ts,
            remaining_after=0.0,
        )

    def _is_marketable(self, order: Order, ctx: ExecutionContext) -> bool:
        """Would this limit order cross the far touch on arrival?

        Judged against the last *complete* book tick. When no touch is known
        yet the answer is no, and the order rests — the conservative reading,
        and the right default for a model whose job is to stop assuming
        fills. Unlike ``_initial_queue_ahead``, this cannot consult a
        half-assembled tick: a best-ask taken from a partially delivered
        tick can be far better than the real one, and would cross orders
        that should have rested.
        """
        limit = float(order.limit_price)
        if order.side is Side.BUY:
            best_ask = ctx.book.best_ask(order.asset)
            return best_ask is not None and limit >= best_ask
        best_bid = ctx.book.best_bid(order.asset)
        return best_bid is not None and limit <= best_bid

    # -- matching ----------------------------------------------------------

    def _on_book_update(self, update: BookUpdate) -> None:
        committed = set(update.committed_assets)
        by_level: dict[tuple[str, str, float], LevelChange] = {
            (c.asset, c.side, c.price): c for c in update.changes
        }
        for resting in self._resting:
            order = resting.order
            if order.asset not in committed:
                continue
            change = by_level.get(
                (order.asset, book_side_for(order.side), price_key(order.limit_price))
            )
            if (
                change is not None
                and resting.admitted_ts is not None
                and change.known_ts <= resting.admitted_ts
            ):
                # This tick was already the freshest thing known when the
                # order sized its queue against it. Crediting its decrease
                # now would count the same cancellation twice.
                resting.traded_since_commit = 0.0
                continue
            if change is not None and change.decrease > 0:
                # The tick's decrease is trades + cancels; we watched the
                # trades ourselves, so the remainder is cancellations.
                unexplained = max(0.0, change.decrease - resting.traded_since_commit)
                if unexplained > 0:
                    self._credit_cancellation(resting, unexplained)
            # The accounting window closed either way — a level that ended
            # the tick at the same size it started absorbed its trades from
            # fresh joiners at the back, not from anyone in front of us.
            resting.traded_since_commit = 0.0

    def _on_trade(self, event: MarketEvent, ctx: ExecutionContext) -> List[Fill]:
        asset = event.symbol
        price = event.get(S.PRICE)
        size = event.get(S.SIZE)
        if price is None or size is None:
            return []
        price = float(price)
        size = float(size)
        taker_side = event.get(S.SIDE)

        fills: List[Fill] = []
        for resting in self._resting:
            order = resting.order
            if order.asset != asset or not resting.is_open:
                continue

            limit = float(order.limit_price)
            if order.side is Side.BUY:
                traded_through = price < limit and not _close(price, limit)
                consumes_our_side = taker_side in (None, "sell")
            else:
                traded_through = price > limit and not _close(price, limit)
                consumes_our_side = taker_side in (None, "buy")

            if traded_through:
                # Price-time priority: to print here the taker had to clear
                # our level first. Whatever we had left is gone.
                fills.append(self._fill(resting, resting.remaining, ctx, event.known_ts))
                continue

            if not _close(price, limit) or not consumes_our_side:
                continue

            available = self._consume_trade_at_level(resting, size)
            filled = min(available, resting.remaining)
            if filled > 0:
                fills.append(self._fill(resting, filled, ctx, event.known_ts))
            # Only the part of the trade that did NOT hit us shows up as a
            # decrease in the recorded level (our order was never in the
            # public book), so only that part explains one.
            resting.traded_since_commit += max(0.0, size - filled)

        return fills

    def _fill(
        self,
        resting: RestingOrder,
        size: float,
        ctx: ExecutionContext,
        ts: pd.Timestamp,
    ) -> Fill:
        ref_price = _require_ref_price(ctx, resting.order.asset, ts)
        resting.remaining = max(0.0, resting.remaining - size)
        return build_limit_fill(
            resting.order,
            size,
            ref_price,
            ts,
            ctx,
            model=self.name,
            arrival_ts=resting.arrival_ts,
            queue_ahead_at_entry=resting.queue_ahead_at_entry,
            remaining_after=resting.remaining,
        )

    def _sweep_filled(self) -> None:
        if any(not r.is_open for r in self._resting):
            self._resting = [r for r in self._resting if r.is_open]


class TouchFillModel(_RestingFillModel):
    """Optimistic bound: touched means filled.

    No queue at all — a resting limit order fills in full the first time a
    trade prints at or through its price, exactly as a naive backtester
    would have it, and exactly as the Engine implicitly assumed before this
    track. Latency and the book are still modelled, so that the ONLY thing
    separating this from ``QueueFillModel`` on the same run is the queue.
    """

    name = "touch"

    def _initial_queue_ahead(self, order: Order, ctx: ExecutionContext) -> float:
        return 0.0

    def _consume_trade_at_level(self, resting: RestingOrder, trade_size: float) -> float:
        # Not min(trade_size, remaining): the naive assumption being bounded
        # here is "the price came to me, so I traded" — it does not ration
        # by the size that actually printed.
        return resting.remaining


class QueueFillModel(_RestingFillModel):
    """Conservative bound: an order at P joins behind the visible size at P.

    ``cancel_ahead_fraction`` is the one assumption that cannot be derived
    from an L2 feed and so is configured rather than guessed: the share of
    otherwise-unexplained size reduction at our level that is credited as
    having been *in front of* us. Default 0.0 — the strictest setting, where
    only trades ever move us up the queue.
    """

    name = "queue"

    def __init__(
        self,
        latency: Optional[LatencyModel] = None,
        cancel_ahead_fraction: float = 0.0,
    ) -> None:
        if not 0.0 <= cancel_ahead_fraction <= 1.0:
            raise ValueError(
                "cancel_ahead_fraction must be in [0, 1] (0 = every cancel was "
                f"behind us, the strictest assumption), got {cancel_ahead_fraction!r}"
            )
        super().__init__(latency=latency)
        self.cancel_ahead_fraction = float(cancel_ahead_fraction)

    def _initial_queue_ahead(self, order: Order, ctx: ExecutionContext) -> float:
        side = book_side_for(order.side)
        limit = float(order.limit_price)
        visible = ctx.book.size_at(order.asset, side, limit, include_open=True)
        # Our own earlier orders at this level are ahead of this one and are
        # NOT in the recorded book (the feed never saw them), so they have to
        # be added by hand. Without this a strategy could quote the same
        # level ten times and have all ten fill off a print that could only
        # have filled the first.
        ours = sum(
            r.remaining
            for r in self._resting
            if r.order.asset == order.asset
            and book_side_for(r.order.side) == side
            and _close(float(r.order.limit_price), limit)
        )
        return visible + ours

    def _consume_trade_at_level(self, resting: RestingOrder, trade_size: float) -> float:
        consumed = min(trade_size, resting.queue_ahead)
        resting.queue_ahead -= consumed
        return trade_size - consumed

    def _credit_cancellation(self, resting: RestingOrder, unexplained: float) -> None:
        if self.cancel_ahead_fraction <= 0.0:
            return
        resting.queue_ahead = max(
            0.0, resting.queue_ahead - self.cancel_ahead_fraction * unexplained
        )
