"""The runner: same strategy, real gate, honest days.

Every test here drives the production path — a real ``PaperExecutionAdapter``
over a real ``PreTradeGate`` over a schema-valid synthetic book. The only test
doubles are strategies, because a strategy is the thing under test's *input*.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from arena.orders import Order, OrderType, Side
from arena.portfolio import Portfolio
from bench.errors import (
    BenchConfigurationError,
    DuplicateShadowDay,
    ShadowLookaheadError,
)
from bench.shadow import SHADOW_TAG, MarketablePricing, ShadowRunner

from tests.bench.conftest import (
    DAY_ONE,
    INSTRUMENT,
    OTHER,
    POD,
    TICK,
    TRIBUTE,
    AlwaysBuy,
    ScriptedStrategy,
    book_frame,
    daily_timestamps,
    events_from,
    flat_fee,
    flat_mids,
)
from execution.books import RecordedBookSource
from execution.positions import PositionBook

# Event indices: four events per tick (bid, bid, ask, ask). The book tracker
# commits a tick only when a later timestamp proves it complete, so the first
# event at which a touch exists is the first event of tick 1 — index 4.
FIRST_PRICEABLE = 4


def test_the_strategy_sees_the_adapters_own_portfolio_not_a_copy(
    runner_factory, frame, adapter, position_book
):
    """``EventContext.portfolio`` is the ledger the adapter moves. A second
    Portfolio here would let the strategy size orders against positions it does
    not have — the divergence ``execution.positions`` exists to prevent.

    The ``is`` assertions are the point (C6): the runner now reaches the same
    objects through public accessors, and "same object" is the property that
    has to survive the change from ``adapter._positions`` /
    ``position_book._portfolio``. Comparing quantities alone would pass against
    two ledgers that merely happened to agree on this one fill.
    """
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    runner.run(events_from(frame))

    seen = strategy.contexts[-1].portfolio
    assert isinstance(seen, Portfolio)
    assert seen is position_book.portfolio
    assert adapter.position_book is position_book
    assert seen.position(INSTRUMENT).qty == pytest.approx(1.0)
    assert adapter.positions() == {INSTRUMENT: pytest.approx(1.0)}


def test_a_market_order_is_priced_from_the_touch_widened_by_the_stated_cap(
    runner_factory, frame, adapter
):
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    runner.run(events_from(frame))

    fill = adapter.fills()[0]
    # The book is flat, so the committed touch and the live touch agree: the
    # fill is AT the ask, not at the widened limit. The cap bounds the fill; it
    # is not the price.
    assert fill.price == pytest.approx(50_050.0)
    assert fill.quantity == pytest.approx(1.0)


def test_a_limit_order_keeps_the_strategys_own_price(runner_factory, frame, adapter):
    """Overriding it would make the shadow record about a different order than
    the one the Arena scored."""
    strategy = ScriptedStrategy(
        {
            FIRST_PRICEABLE: Order(
                asset=INSTRUMENT,
                side=Side.BUY,
                size=1.0,
                known_ts=DAY_ONE + TICK,
                order_type=OrderType.LIMIT,
                limit_price=49_000.0,
            )
        }
    )
    runner = runner_factory(strategy)

    session = runner.run(events_from(frame))

    assert session.orders_submitted == 1
    assert adapter.fills() == ()  # 49,000 is nowhere near the 50,050 ask
    assert runner.preview_open_day().orders_unfilled == 1


def test_an_order_with_no_touch_is_counted_never_guessed(runner_factory, frame):
    """Before the first tick commits there is no touch on any side. The order is
    recorded as unpriceable rather than filled at the mid, the last trade, or
    anything else invented at the moment the book says it has nothing."""
    strategy = ScriptedStrategy({0: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    session = runner.run(events_from(frame))

    assert (session.orders_offered, session.orders_unpriceable, session.orders_submitted) == (1, 1, 0)
    day = runner.preview_open_day()
    assert day.orders_unpriceable == 1
    assert day.orders_offered == day.orders_unpriceable + day.orders_submitted


def test_an_order_in_an_instrument_the_stream_never_priced_is_unpriceable(runner_factory, frame):
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"asset": OTHER, "side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    session = runner.run(events_from(frame))

    assert session.orders_unpriceable == 1


def test_order_accounting_closes_on_every_written_day(runner_factory, journal):
    frame = book_frame(flat_mids(8), timestamps=daily_timestamps(2, 4))
    runner = runner_factory(AlwaysBuy())

    runner.run(events_from(frame))
    runner.finalize()

    days = journal.days(TRIBUTE)
    assert len(days) == 2
    for day in days:
        assert day.orders_offered == day.orders_unpriceable + day.orders_submitted
        assert day.orders_submitted == day.orders_filled + day.orders_unfilled + day.orders_rejected


# --------------------------------------------------------------- day boundary


def test_a_day_is_written_only_when_a_later_day_is_observed(runner_factory, journal):
    """You do not know a day is over until something later arrives. Writing the
    open day at every batch boundary would publish a partial record and then
    find it could not publish the real one."""
    frame = book_frame(flat_mids(8), timestamps=daily_timestamps(2, 4))
    runner = runner_factory(AlwaysBuy())

    session = runner.run(events_from(frame))

    assert [day.date for day in session.days_written] == ["2026-08-03"]
    assert session.open_date == "2026-08-04"
    assert [day.date for day in journal.days(TRIBUTE)] == ["2026-08-03"]


def test_finalize_is_the_caller_asserting_the_day_is_over(runner_factory, journal):
    frame = book_frame(flat_mids(8), timestamps=daily_timestamps(2, 4))
    runner = runner_factory(AlwaysBuy())
    runner.run(events_from(frame))

    written = runner.finalize()

    assert written.date == "2026-08-04"
    assert [day.date for day in journal.days(TRIBUTE)] == ["2026-08-03", "2026-08-04"]
    assert runner.open_date is None


def test_finalizing_a_day_and_then_feeding_more_of_it_is_refused(runner_factory):
    """The record for that day has been published. Publishing a second one is
    what the journal's duplicate rule exists to stop, and the runner does not
    get an exemption from it."""
    stamps = daily_timestamps(1, 8)
    first = book_frame(flat_mids(4), timestamps=stamps[:4])
    rest = book_frame(flat_mids(4), timestamps=stamps[4:])
    runner = runner_factory(AlwaysBuy())
    runner.run(events_from(first))
    runner.finalize()

    runner.run(events_from(rest))
    with pytest.raises(DuplicateShadowDay):
        runner.finalize()


def test_the_runner_is_continuous_across_batches(runner_factory, journal):
    """A caller feeding an hour at a time must get the same days as one feeding
    a week — shadow trading is continuous, and the batch size is an artefact of
    how the caller is scheduled."""
    frame = book_frame(flat_mids(12), timestamps=daily_timestamps(3, 4))
    events = events_from(frame)
    runner = runner_factory(AlwaysBuy())

    for start in range(0, len(events), 3):
        runner.run(events[start : start + 3])
    runner.finalize()

    assert [day.date for day in journal.days(TRIBUTE)] == ["2026-08-03", "2026-08-04", "2026-08-05"]


def test_the_daily_loss_counter_resets_at_the_boundary(runner_factory, adapter_factory, journal):
    """``PositionBook.start_new_day`` is what the gate's daily-loss limit reads.
    If the runner did not call it, a bad Tuesday would keep denying orders on
    Wednesday, and the shadow record would blame the strategy."""
    frame = book_frame(flat_mids(8), timestamps=daily_timestamps(2, 4))
    strategy = ScriptedStrategy(
        {FIRST_PRICEABLE: {"side": "buy", "size": 1.0}, 20: {"side": "buy", "size": 1.0}}
    )
    runner = runner_factory(strategy, adapter_override=adapter_factory(fee_model=flat_fee(5.0)))

    runner.run(events_from(frame))
    runner.finalize()

    first, second = journal.days(TRIBUTE)
    # One identical fill each day. Without the reset, day two would report both.
    assert first.fees > 0
    assert second.fees == pytest.approx(first.fees)
    assert second.realized_pnl == pytest.approx(-second.fees)


def test_unrealized_carries_across_the_boundary(runner_factory, journal):
    """Day N+1 opens where day N closed. Without that, the mark-to-market change
    on the first day of a held position would be counted twice."""
    stamps = daily_timestamps(3, 4)
    mids = [50_000.0] * 4 + [50_500.0] * 4 + [51_000.0] * 4
    frame = book_frame(mids, timestamps=stamps)
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    runner.run(events_from(frame))
    runner.finalize()

    days = journal.days(TRIBUTE)
    assert days[1].unrealized_open == pytest.approx(days[0].unrealized_close)
    assert days[2].unrealized_open == pytest.approx(days[1].unrealized_close)


def test_the_books_accounting_closes_over_the_whole_record(runner_factory, journal, adapter):
    """The strongest arithmetic check available: summing the daily net P&L must
    give total realized plus whatever is still open at the end. If the day
    boundary dropped or duplicated anything, this is where it shows."""
    frame = book_frame(
        [50_000.0, 50_400.0, 50_200.0, 50_900.0] * 3, timestamps=daily_timestamps(3, 4)
    )
    strategy = ScriptedStrategy(
        {FIRST_PRICEABLE: {"side": "buy", "size": 2.0}, 9: {"side": "sell", "size": 1.0}}
    )
    runner = runner_factory(strategy)

    runner.run(events_from(frame))
    final = runner.finalize()

    days = journal.days(TRIBUTE)
    cumulative = sum(day.net_pnl for day in days)
    realized = sum(day.realized_pnl for day in days)
    assert cumulative == pytest.approx(realized + final.unrealized_close)


# ------------------------------------------------------------------- marking


def test_a_silent_day_is_still_marked_from_the_event_stream(runner_factory, journal):
    """The adapter only consults the book when an order is submitted. A day the
    strategy stayed silent would be marked at stale prices if the runner used
    the adapter's marks — the position would appear frozen while the market
    moved under it."""
    stamps = daily_timestamps(2, 4)
    frame = book_frame([50_000.0] * 4 + [52_000.0] * 4, timestamps=stamps)
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    runner.run(events_from(frame))
    runner.finalize()

    first, second = journal.days(TRIBUTE)
    assert second.orders_offered == 0  # nothing traded on day two...
    assert second.mark_map()[INSTRUMENT] == pytest.approx(52_000.0)  # ...it was still marked
    assert second.net_pnl > 1_500  # and the move showed up in the P&L


def test_a_held_instrument_the_stream_stopped_pricing_makes_the_day_unusable(
    runner_factory, journal, frame, adapter
):
    """An instrument with no reference price is listed, not marked at cost.
    ``mark_complete`` is False and the day cannot be used as evidence."""
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)
    runner.run(events_from(frame))

    # Reach past the tracker to simulate an instrument that never priced: the
    # position exists, the reference price does not.
    runner._prices._price.pop(INSTRUMENT)
    day = runner.preview_open_day()

    assert day.unmarked_instruments == (INSTRUMENT,)
    assert day.mark_complete is False
    assert day.marks == ()


# ---------------------------------------------------------------- provenance


def test_every_shadow_order_is_tagged_in_the_audit_ledger(runner_factory, frame, ledger):
    strategy = ScriptedStrategy({FIRST_PRICEABLE: {"side": "buy", "size": 1.0}})
    runner = runner_factory(strategy)

    runner.run(events_from(frame))

    orders = [r for r in ledger.read_records() if r.get("kind") == "execution_order"]
    assert orders and all(r["order_id"].startswith(TRIBUTE) for r in orders)
    assert all(r["pod_id"] == POD for r in orders)
    # Tags ride on the ExecutionOrder; the ack record carries the ids that let a
    # reader join back to them.
    assert SHADOW_TAG == "bench:shadow"


def test_order_ids_are_unique_so_none_is_rejected_as_a_duplicate(runner_factory, frame, adapter):
    """The adapter burns an id at judgement time. A runner reusing one would see
    every order after the first rejected as a duplicate, and the shadow record
    would read as a strategy that could not trade."""
    runner = runner_factory(AlwaysBuy())

    runner.run(events_from(frame))

    day = runner.preview_open_day()
    assert day.orders_submitted > 1
    assert dict(day.reject_codes).get("duplicate_order_id") is None


# -------------------------------------------------------------- refusals


def test_the_runner_refuses_anything_but_the_paper_adapter(
    position_book, journal, pricing, adapter
):
    """SPEC §9 says the Bench shadow-trades on paper. A protocol check would let
    a live adapter in by changing one argument at a call site; a type check does
    not."""

    class _NotPaper:
        venue = "somewhere-real"

        def submit(self, order):  # pragma: no cover - never reached
            raise AssertionError

    with pytest.raises(BenchConfigurationError, match="shadow-trades on paper"):
        ShadowRunner(
            tribute_id=TRIBUTE,
            strategy=AlwaysBuy(),
            adapter=_NotPaper(),
            position_book=position_book,
            journal=journal,
            pricing=pricing,
        )


def test_the_runner_refuses_a_position_book_the_adapter_does_not_use(
    adapter, journal, pricing
):
    """Two books means two P&L answers and the record would report the wrong
    one. Caught at construction, before a single fill."""
    with pytest.raises(BenchConfigurationError, match="must share ONE position book"):
        ShadowRunner(
            tribute_id=TRIBUTE,
            strategy=AlwaysBuy(),
            adapter=adapter,
            position_book=PositionBook(POD),
            journal=journal,
            pricing=pricing,
        )


def test_the_runner_refuses_a_book_whose_portfolio_is_not_the_shared_ledger(
    adapter, position_book, journal, pricing, monkeypatch
):
    """The second half of the shared-state proof, which nothing exercised before
    C6: the book is the adapter's, but its ``portfolio`` is no longer an
    ``arena.portfolio.Portfolio``.

    Simulated by replacing the public accessor on the real class — which is
    exactly what a future refactor of ``execution.positions`` would do. The
    Bench must refuse at construction rather than hand the strategy whatever it
    found: a strategy sizing orders against a stand-in object is a shadow record
    about a run that never happened.
    """
    monkeypatch.setattr(
        PositionBook, "portfolio", property(lambda self: object()), raising=True
    )

    with pytest.raises(BenchConfigurationError, match="no longer an arena.portfolio.Portfolio"):
        ShadowRunner(
            tribute_id=TRIBUTE,
            strategy=AlwaysBuy(),
            adapter=adapter,
            position_book=position_book,
            journal=journal,
            pricing=pricing,
        )


def test_there_is_no_default_slippage_cap(adapter, position_book, journal):
    with pytest.raises(BenchConfigurationError, match="no default"):
        ShadowRunner(
            tribute_id=TRIBUTE,
            strategy=AlwaysBuy(),
            adapter=adapter,
            position_book=position_book,
            journal=journal,
            pricing=25.0,
        )


@pytest.mark.parametrize("cap", [-1.0, float("nan"), float("inf")])
def test_an_unusable_slippage_cap_is_refused(cap):
    with pytest.raises(BenchConfigurationError):
        MarketablePricing(slippage_cap_bps=cap)


def test_an_out_of_order_event_stream_is_refused(runner_factory, frame):
    """The Arena's engine raises on exactly this condition. A stream that goes
    backwards is assembled wrongly, and clamping it would produce a
    plausible-looking record from impossible inputs."""
    events = events_from(frame)
    runner = runner_factory(AlwaysBuy())
    runner.run(events[4:8])

    with pytest.raises(BenchConfigurationError, match="not sorted by known_ts"):
        runner.run(events[0:4])


def test_an_order_stamped_in_the_future_stops_the_run(runner_factory, frame):
    """Lookahead is not a data-quality note. One order decided on information it
    could not have had makes every other number in the record meaningless, so
    the run stops instead of counting it."""
    strategy = ScriptedStrategy(
        {FIRST_PRICEABLE: {"side": "buy", "size": 1.0, "known_ts": DAY_ONE + 10 * TICK}}
    )
    runner = runner_factory(strategy)

    with pytest.raises(ShadowLookaheadError, match="information it could not have had"):
        runner.run(events_from(frame))


def test_the_clock_refuses_to_go_backwards(clock):
    clock.advance_to(DAY_ONE)
    clock.advance_to(DAY_ONE)  # equal is fine: a book tick is several events

    with pytest.raises(BenchConfigurationError, match="cannot go backwards"):
        clock.advance_to(DAY_ONE - TICK)


def test_a_naive_timestamp_is_refused_rather_than_assumed_to_be_utc():
    from datetime import datetime

    from bench.clock import EventClock

    with pytest.raises(BenchConfigurationError, match="timezone-naive"):
        EventClock(datetime(2026, 8, 3, 9, 0, 0))


def test_a_book_source_the_runner_cannot_walk_becomes_a_recorded_rejection(
    runner_factory, adapter_factory, frame
):
    """A broken market is a rejection with a reason, not an exception that ends
    the shadow session — and it is NOT a gate denial, because the gate said
    yes."""
    empty = RecordedBookSource({}, validate=False)
    runner = runner_factory(AlwaysBuy(), adapter_override=adapter_factory(book_override=empty))

    runner.run(events_from(frame))

    day = runner.preview_open_day()
    assert day.orders_rejected > 0
    assert day.gate_denials == 0
    assert dict(day.reject_codes)["book_unavailable"] == day.orders_rejected
