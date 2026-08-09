"""The shadow runner: a benched tribute trading paper against live data.

SPEC §9: demoted victors "shadow-trade on paper against live data continuously
(free out-of-sample evidence). Re-promotion requires benched shadow
performance, not stale backtests." This module is the machine that produces
that evidence.

## The one thing this module must get right

**It is the same strategy.** Not a port of it, not a re-expression of its
signal — the same ``arena.engine.Strategy`` callable the Arena scored, driven
over the same ``arena.events.MarketEvent`` stream, receiving the same
``EventContext``, returning the same ``arena.orders.Order`` objects. CLAUDE.md:
"One shared feature/strategy package imported by BOTH Arena and live (no
reimplementation)." A Bench that ran a second copy of the strategy would be
producing evidence about the copy.

What is *not* shared is what happens to the order after the strategy returns
it. In the Arena an order goes to ``arena.fills``; here it goes through the
Victors' Village pre-trade gate and the paper adapter, which is the whole point
— shadow trading is worth something precisely because the order meets the same
mandate, the same risk limits, the same kill switch and the same book walk a
live order would.

## Why this is a second loop and not the Arena's Engine

``arena.engine.Engine`` owns an event loop that looks much like the one below,
and duplicating a loop is normally the wrong answer. It is the right answer
here because the two loops settle orders through different, incompatible
machinery: the Engine holds resting orders in a fill model and applies its own
``arena.orders.Fill`` objects to its own ``Portfolio``; this runner submits
IOC orders to an adapter that judges them at a gate, walks a book, writes an
audit ledger and moves ``execution.positions.PositionBook``. Bending one into
the other would mean either a fill model that secretly talks to a gate, or a
gate reached through a backtest abstraction — and either way the property that
matters ("every shadow order passed the real gate") would become a claim about
plumbing rather than something you can read off the code.

What is *not* duplicated is anything that could make the two disagree about the
world: book reconstruction (``arena.book.BookTracker``), reference prices
(``arena.pricing.MidPriceTracker``), position accounting
(``arena.portfolio.Portfolio``, reached through the adapter's own position
book) and the fill walk itself (``costs.taker`` via ``execution.books``) are
all the shared implementations. The loop is the only thing written twice, and
``tests/bench/test_shadow_runner.py`` pins its ordering against the Engine's.

## The three honest limits, stated here rather than discovered later

1. **A market order has to be given a price.** ``ExecutionOrder`` requires a
   limit price because the gate values an order's notional at it, and there is
   no honest way to check a notional limit against an unpriced order. A
   strategy emitting ``OrderType.MARKET`` therefore needs one derived, and
   :class:`MarketablePricing` derives it from the touch on the order's own side
   plus an operator-stated cap. **No touch, no order**: there is no fallback to
   the mid, to the last trade, or to yesterday's price, because each of those
   would invent a price at exactly the moment the book is telling us we do not
   have one. The order is counted as ``orders_unpriceable`` on the day's
   record, so a strategy that never got a price shows up as *no evidence*
   rather than as *no performance*.

2. **IOC only.** The adapter supports immediate-or-cancel and nothing else, so
   a limit order that would have rested in a live book expires here instead.
   For a passive strategy the shadow record is therefore not the same
   experiment the Arena ran under ``arena.fills.QueueFillModel``, and it should
   not be read as one. It is, however, the *conservative* difference: unfilled
   is worse than filled-at-your-price, and it never invents a queue position.

3. **No latency.** The order is judged and worked at the event's ``known_ts``.
   A real venue sees it later, and later is worse. These fills are optimistic
   by one round trip, the same admission ``execution.paper`` makes.

## The day boundary

Midnight UTC, from ``known_ts``, no venue calendar overlaid. A day is closed
and written **only when a later day is observed** — you do not know a day is
over until something later has arrived, exactly as ``arena.book`` will not
report a book tick until a later timestamp proves it complete. The last,
in-progress day is returned but not written; a caller who knows the stream has
ended calls :meth:`ShadowRunner.finalize`, which is that caller asserting the
day is over. Writing it automatically would mean a continuously-running Bench
wrote today's record at every batch boundary and then found it could not write
the real one (:class:`~bench.errors.DuplicateShadowDay`).
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from arena.book import BookTracker
from arena.engine import EventContext
from arena.events import MarketEvent
from arena.orders import Order, OrderType, Side
from arena.portfolio import Portfolio
from arena.pricing import MidPriceTracker
from bench.clock import EventClock, as_utc, utc_date
from bench.errors import BenchConfigurationError, ShadowLookaheadError
from bench.journal import ShadowJournal
from bench.records import MARKS_FROM_EVENT_STREAM, ShadowDay, as_pairs
from execution.messages import (
    FILLED,
    GATE_DENIED,
    IOC,
    PARTIALLY_FILLED,
    REJECTED,
    UNFILLED,
    ExecutionOrder,
    OrderAck,
)
from execution.paper import PaperExecutionAdapter
from execution.positions import PositionBook

#: Tag written to the audit ledger on every shadow order, so a reader of the
#: ledger can tell a Bench order from a live one without consulting anything
#: else. The Bench never places a live order; the tag is for the human reading
#: the chain, not for any code path.
SHADOW_TAG = "bench:shadow"

#: The private attributes this module reads to prove the stack shares one
#: accounting path. See :func:`_require_shared_state` for why this reach exists
#: and why it fails closed.
_ADAPTER_POSITION_BOOK = "_positions"
_POSITION_BOOK_PORTFOLIO = "_portfolio"


@dataclass(frozen=True)
class MarketablePricing:
    """How a market order from the shared strategy package gets a price.

    ``slippage_cap_bps`` widens the touch on the order's own side: a buy is
    capped at ``best_ask * (1 + bps/1e4)``, a sell floored at
    ``best_bid * (1 - bps/1e4)``. It is the maximum price concession the Bench
    is willing to record as a fill, and it is what the adapter trims the book
    walk to.

    **It has no default.** A cap is a modelling assumption about how much of
    the book a market order may eat, and a default would be this package
    inventing that number for every tribute that forgot to state one. Zero is
    a legitimate, and strict, choice: only the touch level fills.

    One asymmetry worth naming rather than leaving to be found: the gate values
    an order's notional at its limit price, so widening a **buy** overstates
    the notional the gate checks (conservative — the order is more likely to be
    denied), while widening a **sell** understates it by the same fraction. The
    understatement is bounded by ``slippage_cap_bps`` and the exposure checks
    re-mark the position at ``max(mark, limit_price)`` anyway, so the residual
    is a fraction of a basis point of one order's notional; it is recorded here
    because a bounded known bias belongs in the docs, not in a footnote.
    """

    slippage_cap_bps: float

    def __post_init__(self) -> None:
        cap = self.slippage_cap_bps
        if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not math.isfinite(cap):
            raise BenchConfigurationError(
                f"slippage_cap_bps must be a finite number, got {cap!r}"
            )
        if cap < 0:
            raise BenchConfigurationError(
                f"slippage_cap_bps must be >= 0, got {cap!r}; a negative cap would ask the "
                "adapter to fill at a price better than the touch"
            )

    def limit_for(self, side: Side, touch: float) -> float:
        edge = float(touch) * float(self.slippage_cap_bps) / 1e4
        return float(touch) + edge if side is Side.BUY else float(touch) - edge


@dataclass(frozen=True)
class ShadowSession:
    """What one call to :meth:`ShadowRunner.run` did.

    ``days_written`` are the days whose boundary was observed during this call
    and which are now in the journal. ``open_day`` is the in-progress day as it
    stands — **not** written, and not evidence until it is.
    """

    tribute_id: str
    events_observed: int
    days_written: Tuple[ShadowDay, ...]
    open_day: Optional[ShadowDay]
    orders_offered: int
    orders_submitted: int
    orders_unpriceable: int

    @property
    def open_date(self) -> Optional[str]:
        return self.open_day.date if self.open_day is not None else None


class _DayAccumulator:
    """Mutable per-day counters. Deliberately not a dataclass: it is scratch
    state that exists only between two boundaries, and the durable thing —
    :class:`~bench.records.ShadowDay` — is the frozen one."""

    __slots__ = (
        "date",
        "first_known_ts",
        "last_known_ts",
        "events",
        "offered",
        "unpriceable",
        "submitted",
        "filled",
        "unfilled",
        "rejected",
        "denials",
        "reject_codes",
        "gate_codes",
        "filled_quantity",
        "filled_notional",
        "fills_seen",
        "fills_fee_modelled",
    )

    def __init__(self, date: str, first_known_ts: str) -> None:
        self.date = date
        self.first_known_ts = first_known_ts
        self.last_known_ts = first_known_ts
        self.events = 0
        self.offered = 0
        self.unpriceable = 0
        self.submitted = 0
        self.filled = 0
        self.unfilled = 0
        self.rejected = 0
        self.denials = 0
        self.reject_codes: "Counter" = Counter()
        self.gate_codes: "Counter" = Counter()
        self.filled_quantity = 0.0
        self.filled_notional = 0.0
        self.fills_seen = 0
        self.fills_fee_modelled = 0


class ShadowRunner:
    """Drives one benched tribute's strategy through the paper adapter.

    One runner, one tribute, one pod, one adapter, one journal. The runner is
    stateful across calls to :meth:`run` on purpose — shadow trading is
    continuous, and a caller feeding it an hour of events at a time must get
    the same daily records as one feeding it a week.
    """

    def __init__(
        self,
        *,
        tribute_id: str,
        strategy: "Callable[[EventContext], object]",
        adapter: PaperExecutionAdapter,
        position_book: PositionBook,
        journal: ShadowJournal,
        pricing: MarketablePricing,
        clock: "Optional[EventClock]" = None,
        book_tracker: "Optional[BookTracker]" = None,
        price_tracker: "Optional[MidPriceTracker]" = None,
    ) -> None:
        """Every collaborator is required except the clock and the trackers.

        The adapter is required to be the **paper** one by type, not by
        protocol. ``execution.protocol.ExecutionAdapter`` is a structural
        protocol, so a runner that accepted "any adapter" would be pointed at a
        live venue the day one exists by changing a single argument at a call
        site — no review, no diff in this package. SPEC §9 says the Bench
        shadow-trades *on paper*; this is that sentence made structural.
        """
        if not isinstance(adapter, PaperExecutionAdapter):
            raise BenchConfigurationError(
                "the Bench shadow-trades on paper (SPEC §9): ShadowRunner takes "
                f"execution.paper.PaperExecutionAdapter, got {type(adapter).__name__}. "
                "This is a type check rather than a protocol check on purpose — a "
                "structural protocol would let a live adapter in by changing one argument"
            )
        if not isinstance(position_book, PositionBook):
            raise BenchConfigurationError(
                f"position_book must be an execution.positions.PositionBook, "
                f"got {type(position_book).__name__}"
            )
        if not isinstance(journal, ShadowJournal):
            raise BenchConfigurationError(
                f"journal must be a bench.journal.ShadowJournal, got {type(journal).__name__}"
            )
        if not isinstance(pricing, MarketablePricing):
            raise BenchConfigurationError(
                "pricing must be a bench.shadow.MarketablePricing; there is no default "
                "slippage cap, because a default would be this package inventing a "
                "modelling assumption on the tribute's behalf"
            )
        if not callable(strategy):
            raise BenchConfigurationError(f"strategy must be callable, got {type(strategy).__name__}")
        if not isinstance(tribute_id, str) or not tribute_id.strip():
            raise BenchConfigurationError(f"tribute_id must be a non-empty string, got {tribute_id!r}")
        if clock is not None and not isinstance(clock, EventClock):
            raise BenchConfigurationError(
                f"clock must be a bench.clock.EventClock, got {type(clock).__name__}"
            )

        self._portfolio = _require_shared_state(adapter, position_book)
        self._tribute_id = tribute_id
        self._pod_id = position_book.pod_id
        self._strategy = strategy
        self._adapter = adapter
        self._positions = position_book
        self._journal = journal
        self._pricing = pricing
        self._clock = clock
        self._book = book_tracker if book_tracker is not None else BookTracker()
        self._book_view = self._book.view()
        self._prices = price_tracker if price_tracker is not None else MidPriceTracker()

        self._day: "Optional[_DayAccumulator]" = None
        self._unrealized_open = 0.0
        self._last_known_ts = None
        self._order_seq = 0
        self._fills_index = 0
        #: Lifetime (offered, submitted, unpriceable) across every day and
        #: every ``run`` call. Never reset — see :meth:`run`.
        self._lifetime = [0, 0, 0]

    # ------------------------------------------------------------ properties

    @property
    def tribute_id(self) -> str:
        return self._tribute_id

    @property
    def pod_id(self) -> str:
        return self._pod_id

    @property
    def open_date(self) -> "Optional[str]":
        return self._day.date if self._day is not None else None

    # ------------------------------------------------------------------- run

    def run(self, events: "Sequence[MarketEvent]") -> ShadowSession:
        """Feed a batch of events. Returns what this batch did.

        Callable repeatedly: state (the open day, the position book, the
        strategy's own history) carries across calls, so continuous shadow
        trading is just successive batches.
        """
        written: "List[ShadowDay]" = []
        observed = 0
        # Diffed against lifetime counters rather than the day's, because a day
        # boundary inside this batch resets the day's and would make the
        # session's own totals go negative.
        opened_at = tuple(self._lifetime)
        for event in events:
            closed = self._advance(event)
            if closed is not None:
                written.append(closed)
            observed += 1

        return ShadowSession(
            tribute_id=self._tribute_id,
            events_observed=observed,
            days_written=tuple(written),
            open_day=self.preview_open_day(),
            orders_offered=self._lifetime[0] - opened_at[0],
            orders_submitted=self._lifetime[1] - opened_at[1],
            orders_unpriceable=self._lifetime[2] - opened_at[2],
        )

    def finalize(self) -> "Optional[ShadowDay]":
        """Close and write the in-progress day.

        This is the caller asserting the day is over — nothing in the data can
        prove that, which is why it is not automatic. Calling it and then
        feeding more events for the same date will be refused by the journal
        as a duplicate, which is the correct outcome: the record for that day
        has already been published.
        """
        return self._close_day()

    def preview_open_day(self) -> "Optional[ShadowDay]":
        """The in-progress day as it currently stands, without writing it.

        For Mission Control's Bench page and for tests. A previewed day is not
        evidence: :mod:`bench.performance` reads the journal, and this record
        is not in it.
        """
        return self._build_day()

    # -------------------------------------------------------------- the loop

    def _advance(self, event: MarketEvent) -> "Optional[ShadowDay]":
        known_ts = as_utc(getattr(event, "known_ts", None), "event.known_ts")
        if self._last_known_ts is not None and known_ts < self._last_known_ts:
            raise BenchConfigurationError(
                f"event stream not sorted by known_ts: got {known_ts.isoformat()} after "
                f"{self._last_known_ts.isoformat()} — two-timestamp rule violation "
                "(build the stream with arena.events.build_event_stream)"
            )
        self._last_known_ts = known_ts

        date = utc_date(known_ts, "event.known_ts")
        closed = None
        if self._day is not None and date != self._day.date:
            # The boundary is crossed BEFORE this event is observed, so the
            # closing marks and positions are the ones that stood at the end of
            # the previous day rather than ones this event has already moved.
            closed = self._close_day()
        if self._day is None:
            self._day = _DayAccumulator(date, known_ts.isoformat())

        self._day.events += 1
        self._day.last_known_ts = known_ts.isoformat()

        self._book.observe(event)
        self._prices.observe(event)
        if self._clock is not None:
            self._clock.advance_to(known_ts)

        ctx = EventContext(
            event=event,
            known_ts=getattr(event, "known_ts"),
            mid_prices=self._prices.snapshot(),
            portfolio=self._portfolio,
            book=self._book_view,
        )
        for order in self._strategy(ctx) or ():
            self._offer(order, known_ts)
        return closed

    def _offer(self, order: Order, known_ts) -> None:
        assert self._day is not None  # _advance always opens a day first
        self._day.offered += 1
        self._lifetime[0] += 1

        decision_ts = as_utc(getattr(order, "known_ts", known_ts), "order.known_ts")
        if decision_ts > known_ts:
            raise ShadowLookaheadError(
                f"{self._tribute_id} submitted an order stamped {decision_ts.isoformat()} while "
                f"the event stream is at {known_ts.isoformat()}: the strategy decided on "
                "information it could not have had. The shadow run stops here — every other "
                "number in this record would be evidence about a strategy that cheated"
            )

        limit_price = self._limit_price(order)
        if limit_price is None:
            # Counted, never guessed. See limit 1 in the module docstring.
            self._day.unpriceable += 1
            self._lifetime[2] += 1
            return

        self._order_seq += 1
        ack = self._adapter.submit(
            ExecutionOrder(
                order_id=f"{self._tribute_id}-{self._order_seq:08d}",
                pod_id=self._pod_id,
                instrument=order.asset,
                side=order.side.value,
                quantity=float(order.size),
                limit_price=limit_price,
                decision_ts=getattr(order, "known_ts", known_ts),
                time_in_force=IOC,
                tags=(
                    SHADOW_TAG,
                    f"tribute:{self._tribute_id}",
                    f"strategy_order:{order.order_id}",
                ),
            )
        )
        self._record_ack(ack)

    def _limit_price(self, order: Order) -> "Optional[float]":
        """The price this order will be judged and worked at, or None.

        A LIMIT order already carries one and it is used verbatim — the
        strategy's price is the strategy's decision, and overriding it would
        make the shadow record about a different order than the one the Arena
        scored. A MARKET order gets the touch on its own side widened by the
        operator-stated cap, and nothing else.
        """
        if getattr(order, "order_type", None) is OrderType.LIMIT:
            stated = order.limit_price
            return float(stated) if _usable_price(stated) else None

        touch = (
            self._book.best_ask(order.asset)
            if order.side is Side.BUY
            else self._book.best_bid(order.asset)
        )
        if not _usable_price(touch):
            return None
        price = self._pricing.limit_for(order.side, float(touch))
        return price if _usable_price(price) else None

    def _record_ack(self, ack: OrderAck) -> None:
        day = self._day
        assert day is not None
        day.submitted += 1
        self._lifetime[1] += 1
        if ack.status == REJECTED:
            day.rejected += 1
            day.reject_codes[ack.reject_code or "unspecified"] += 1
            if ack.reject_code == GATE_DENIED:
                day.denials += 1
                for code in ack.gate_codes or ("unspecified",):
                    day.gate_codes[code] += 1
        elif ack.status == UNFILLED:
            day.unfilled += 1
        elif ack.status in (FILLED, PARTIALLY_FILLED):
            day.filled += 1
        else:  # pragma: no cover - execution.messages.STATUSES is closed
            raise BenchConfigurationError(
                f"unknown acknowledgement status {ack.status!r} from the paper adapter"
            )

        # Fills are read from the adapter rather than from the ack so that the
        # day's traded volume is what the adapter actually committed to its own
        # position book, not what an ack claimed. The two agree today; if they
        # ever stop, the adapter is the one that moved the money.
        fills = self._adapter.fills()
        for fill in fills[self._fills_index :]:
            day.filled_quantity += float(fill.quantity)
            day.filled_notional += float(fill.notional)
            day.fills_seen += 1
            day.fills_fee_modelled += 1 if fill.fees_modelled else 0
        self._fills_index = len(fills)

    # ---------------------------------------------------------- day boundary

    def _mark_state(self) -> "Tuple[Dict[str, float], Dict[str, float], Tuple[str, ...], float]":
        """Positions, marks, unmarked instruments and unrealized P&L right now.

        Marks come from this runner's own reference-price tracker, which has
        seen every event, rather than from the adapter's book lookups, which
        only happen when an order is submitted. On a day the strategy stayed
        silent the adapter's marks could be arbitrarily old; the tracker's are
        as of the last event of the day. ``MARKS_FROM_EVENT_STREAM`` records
        that choice on every row.

        An instrument with no reference price is **not** marked at cost. It is
        listed as unmarked, which makes the whole day unusable as evidence
        (:attr:`ShadowDay.mark_complete`) — the same refusal
        ``execution.positions`` makes when the gate asks it to value a book it
        cannot price.
        """
        positions = {k: float(v) for k, v in self._positions.positions().items()}
        snapshot = self._prices.snapshot()
        marks: "Dict[str, float]" = {}
        unmarked: "List[str]" = []
        unrealized = 0.0
        for instrument, quantity in positions.items():
            price = snapshot.get(instrument)
            if not _usable_price(price):
                unmarked.append(instrument)
                continue
            marks[instrument] = float(price)
            unrealized += quantity * (float(price) - self._positions.average_price(instrument))
        return positions, marks, tuple(sorted(unmarked)), unrealized

    def _build_day(self) -> "Optional[ShadowDay]":
        day = self._day
        if day is None:
            return None
        positions, marks, unmarked, unrealized_close = self._mark_state()
        traded = day.fills_seen > 0
        return ShadowDay(
            tribute_id=self._tribute_id,
            pod_id=self._pod_id,
            date=day.date,
            venue=self._adapter.venue,
            first_known_ts=day.first_known_ts,
            last_known_ts=day.last_known_ts,
            events_observed=day.events,
            orders_offered=day.offered,
            orders_unpriceable=day.unpriceable,
            orders_submitted=day.submitted,
            orders_filled=day.filled,
            orders_unfilled=day.unfilled,
            orders_rejected=day.rejected,
            gate_denials=day.denials,
            reject_codes=tuple(sorted(day.reject_codes.items())),
            gate_codes=tuple(sorted(day.gate_codes.items())),
            filled_quantity=day.filled_quantity,
            filled_notional=day.filled_notional,
            realized_pnl=float(self._adapter.realized_pnl),
            fees=float(self._adapter.fees_paid),
            # True only when there were fills AND every one of them carried a
            # modelled fee. A day with no fills is False because there was no
            # fee to model, not because a fee model is missing;
            # bench.performance separates the two by counting traded days.
            fees_modelled=traded and day.fills_fee_modelled == day.fills_seen,
            unrealized_open=self._unrealized_open,
            unrealized_close=unrealized_close,
            positions=as_pairs(positions),
            marks=as_pairs(marks),
            marks_source=MARKS_FROM_EVENT_STREAM,
            unmarked_instruments=unmarked,
        )

    def _close_day(self) -> "Optional[ShadowDay]":
        """Build the record, write it, then reset the day's counters.

        Write before reset, and reset only if the write succeeded: a day whose
        record could not be journalled must stay open rather than vanish, for
        the same reason the paper adapter refuses a fill it cannot audit. A
        silently dropped day is a hole in the evidence that nothing downstream
        could see.
        """
        record = self._build_day()
        if record is None:
            return None
        self._journal.append(record)
        self._unrealized_open = record.unrealized_close
        self._positions.start_new_day()
        self._day = None
        return record


def _usable_price(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) > 0
    )


def _require_shared_state(adapter: PaperExecutionAdapter, position_book: PositionBook) -> Portfolio:
    """Prove the adapter, the runner and the gate share ONE position ledger.

    This is the package's one reach into another package's private state, and
    it exists because the alternative is worse. The runner needs two things the
    ``PaperExecutionAdapter`` does not expose publicly: the ``PositionBook``
    it moves (for average entry prices, to compute unrealized P&L) and the
    ``arena.portfolio.Portfolio`` inside it (to hand the strategy the same
    ``EventContext.portfolio`` the Arena hands it). Building either separately
    would create a second accounting path — precisely the failure
    ``execution.positions`` was written to prevent, and one that would show up
    as a shadow P&L quietly disagreeing with the adapter's.

    So this asserts identity rather than reconstructing anything, and it fails
    **closed**: if ``execution`` renames or restructures either attribute, this
    raises at construction with a message naming the coupling, instead of the
    runner silently handing the strategy an empty portfolio and marking
    positions it does not know about. A loud break at wiring time is the cheap
    failure; a plausible-looking wrong shadow record is the expensive one.

    The clean fix is a public accessor on ``execution.positions.PositionBook``.
    That is a change to ``execution/``, which this package does not own.
    """
    held = getattr(adapter, _ADAPTER_POSITION_BOOK, None)
    if held is not position_book:
        raise BenchConfigurationError(
            "the adapter and the runner must share ONE position book: the adapter's "
            f"{_ADAPTER_POSITION_BOOK!r} is not the position_book passed here. Two books "
            "means two P&L answers, and the shadow record would report the wrong one"
        )
    portfolio = getattr(position_book, _POSITION_BOOK_PORTFOLIO, None)
    if not isinstance(portfolio, Portfolio):
        raise BenchConfigurationError(
            f"execution.positions.PositionBook no longer exposes an arena.portfolio.Portfolio "
            f"at {_POSITION_BOOK_PORTFOLIO!r} (found {type(portfolio).__name__}). The Bench "
            "hands that object to the strategy as EventContext.portfolio; it will not "
            "substitute a second one, because a second one is a second set of positions"
        )
    return portfolio
