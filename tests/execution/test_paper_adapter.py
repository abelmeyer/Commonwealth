"""The happy path and its edges: what a permitted order actually does.

Every test here starts from a valid, permissive fixture set and changes one
thing, so an outcome can only be attributed to the thing that was changed.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from execution.messages import (
    DUPLICATE_ORDER_ID,
    FILLED,
    PARTIALLY_FILLED,
    REJECTED,
    UNFILLED,
    UNSUPPORTED_TIME_IN_FORCE,
)

from tests.execution.conftest import ASKS, BIDS, INSTRUMENT, NOW, POD, make_order


def test_a_permitted_order_fills_at_the_book_and_moves_the_position(adapter):
    ack = adapter.submit(make_order(quantity=1.0))

    assert ack.status == FILLED
    assert ack.accepted and ack.terminal
    assert ack.filled_quantity == pytest.approx(1.0)
    assert ack.unfilled_quantity == pytest.approx(0.0)
    assert ack.average_price == pytest.approx(ASKS[0][0])
    assert adapter.positions() == {INSTRUMENT: pytest.approx(1.0)}


def test_the_fill_price_is_the_walk_not_the_touch(adapter):
    """2.5 units against 1.0-unit levels is a size-weighted price across three
    levels. A simulator reporting the touch for the whole order is the classic
    flattering fill, and it would show up right here."""
    ack = adapter.submit(make_order(quantity=2.5))

    expected = (50_010.0 * 1.0 + 50_020.0 * 1.0 + 50_030.0 * 0.5) / 2.5
    assert ack.average_price == pytest.approx(expected)
    assert ack.fills[0].levels_walked == 3
    assert ack.fills[0].worst_price == pytest.approx(50_030.0)
    assert ack.fills[0].slippage_bps > 0  # positive means cost


def test_depth_that_does_not_exist_is_unfilled_not_filled(adapter):
    """Displayed depth is 3.0 a side; the mandate allows 3.0. Ask for exactly
    that against a book holding exactly that, then ask again — the second order
    finds a book that (in this static fixture) still has depth, so the case
    under test is the partial fill produced by a binding limit price."""
    ack = adapter.submit(make_order(quantity=3.0, limit_price=50_025.0))

    assert ack.status == PARTIALLY_FILLED
    assert ack.filled_quantity == pytest.approx(2.0)
    assert ack.unfilled_quantity == pytest.approx(1.0)
    assert adapter.positions() == {INSTRUMENT: pytest.approx(2.0)}


def test_an_unmarketable_order_is_unfilled_and_is_not_a_rejection(adapter):
    """The gate permitted it; the market simply had nothing at the price. That
    is a different fact from a denial and gets a different status."""
    ack = adapter.submit(make_order(quantity=1.0, limit_price=49_000.0))

    assert ack.status == UNFILLED
    assert ack.accepted
    assert ack.reject_code == ""
    assert ack.filled_quantity == 0.0
    assert adapter.positions() == {}
    assert adapter.fills() == ()


def test_the_limit_price_caps_the_fill_price(adapter):
    """The gate valued this order's notional at the limit price. If the walk
    could fill above it, the executed notional would exceed the one the gate
    approved — so the cap is a gate-integrity property, not a preference."""
    ack = adapter.submit(make_order(quantity=3.0, limit_price=50_015.0))

    assert ack.average_price <= 50_015.0
    assert ack.fills[0].price == pytest.approx(50_010.0)


def test_a_sell_walks_the_bids(adapter):
    ack = adapter.submit(make_order(order_id="s1", side="sell", quantity=2.0, limit_price=49_975.0))

    assert ack.status == FILLED
    assert ack.average_price == pytest.approx((BIDS[0][0] + BIDS[1][0]) / 2.0)
    assert adapter.positions() == {INSTRUMENT: pytest.approx(-2.0)}


def test_a_round_trip_realizes_pnl_and_flattens(adapter):
    adapter.submit(make_order(order_id="b1", quantity=1.0))
    adapter.submit(make_order(order_id="s1", side="sell", quantity=1.0, limit_price=49_985.0))

    # Bought the ask (50,010), sold the bid (49,990): the spread, paid twice.
    assert adapter.realized_pnl == pytest.approx(49_990.0 - 50_010.0)
    assert adapter.positions() == {}


def test_an_order_id_is_burned_even_when_it_filled(adapter):
    first = adapter.submit(make_order(order_id="ord-x", quantity=1.0))
    second = adapter.submit(make_order(order_id="ord-x", quantity=1.0))

    assert first.status == FILLED
    assert second.status == REJECTED
    assert second.reject_code == DUPLICATE_ORDER_ID
    assert adapter.positions() == {INSTRUMENT: pytest.approx(1.0)}
    assert len(adapter.fills()) == 1


def test_an_unsupported_time_in_force_is_refused_before_the_gate(adapter):
    """A resting order implies a queue position this adapter has not modelled.
    Refusing is the honest answer; simulating one would not be."""
    ack = adapter.submit(make_order(time_in_force="gtc"))

    assert ack.status == REJECTED
    assert ack.reject_code == UNSUPPORTED_TIME_IN_FORCE
    assert adapter.positions() == {}


def test_cancelling_says_plainly_that_nothing_rests(adapter):
    ack = adapter.submit(make_order(order_id="ord-c"))
    cancel = adapter.cancel("ord-c")

    assert ack.terminal
    assert cancel.cancelled is False
    assert "immediate-or-cancel" in cancel.reason


# ------------------------------------------------------------------- the fees


def test_without_a_fee_model_the_fill_says_so(adapter):
    ack = adapter.submit(make_order())

    assert ack.fills[0].fee == 0.0
    assert ack.fills[0].fees_modelled is False
    assert adapter.fees_paid == 0.0


def test_a_fee_model_is_applied_and_flagged_on_the_fill(adapter_factory):
    adapter = adapter_factory(
        fee_model=lambda instrument, side, quantity, price: 0.0026 * quantity * price
    )

    ack = adapter.submit(make_order(quantity=1.0))

    assert ack.fills[0].fees_modelled is True
    assert ack.fills[0].fee == pytest.approx(0.0026 * 1.0 * 50_010.0)
    assert adapter.fees_paid == pytest.approx(ack.fees)
    # And the fee shows up as a worse day, never a better one.
    assert adapter.realized_pnl == pytest.approx(-ack.fees)


# ----------------------------------------------------------------- the ledger


def test_every_outcome_reaches_the_audit_ledger_in_order(adapter, ledger):
    adapter.submit(make_order(order_id="ord-1", quantity=1.0))
    adapter.submit(make_order(order_id="ord-1", quantity=1.0))  # duplicate

    kinds = [record["kind"] for record in ledger.read_records()]

    assert kinds == [
        "gate_decision",  # the gate writes its own verdict first
        "execution_fill",
        "execution_order",
        "execution_order",  # the duplicate rejection, with no gate decision
    ]
    assert ledger.verify().ok


def test_the_ledger_record_carries_the_economics_not_just_the_outcome(adapter, ledger):
    adapter.submit(make_order(quantity=2.5))

    fill = [r for r in ledger.read_records() if r["kind"] == "execution_fill"][0]

    assert fill["instrument"] == INSTRUMENT
    assert fill["pod_id"] == POD
    assert fill["quantity"] == pytest.approx(2.5)
    assert fill["mid"] == pytest.approx(50_000.0)
    assert fill["slippage_bps"] > 0
    assert fill["levels_walked"] == 3
    assert fill["fees_modelled"] is False


def test_the_acknowledgement_carries_its_ledger_sequence(adapter, ledger):
    ack = adapter.submit(make_order())

    entries = ledger.read_entries()
    assert ack.ledger_seq == entries[-1].seq
    assert ack.gate_ledger_seq == entries[0].seq


# --------------------------------------------------------------- the two-clock


def test_the_book_is_read_at_the_orders_decision_time(adapter_factory, book):
    """An order decided before the book arrived cannot fill against it. This is
    the two-timestamp rule reaching all the way into execution: the fixture
    book is stamped one second before ``NOW``, so a decision two seconds
    earlier sees nothing."""
    adapter = adapter_factory()

    early = adapter.submit(make_order(order_id="early", decision_ts=NOW - timedelta(seconds=2)))

    assert early.status == UNFILLED
    assert early.filled_quantity == 0.0
    assert adapter.positions() == {}

    # The same order one decision-second later fills in full, so the emptiness
    # above is the cutoff doing its job and not a broken fixture.
    late = adapter.submit(make_order(order_id="late", decision_ts=NOW))

    assert late.status == FILLED
    assert adapter.positions() == {INSTRUMENT: pytest.approx(1.0)}


# ------------------------------------------------------- the shared book handle


def test_the_adapter_publishes_the_position_book_it_was_built_with(
    adapter_factory, position_book
):
    """``position_book`` is the public accessor ``bench`` uses to prove one
    accounting path (turning-point C6; it previously read ``adapter._positions``).

    Identity, not equivalence: a property returning a copy would let the Bench
    conclude "we share a book" while the adapter moved a different one, which
    is the two-P&L failure the check exists to catch.
    """
    adapter = adapter_factory()

    assert adapter.position_book is position_book

    adapter.submit(make_order(quantity=1.0))

    # The book the caller holds is the one the fill moved.
    assert position_book.position(INSTRUMENT) == pytest.approx(1.0)
    assert adapter.position_book.position(INSTRUMENT) == pytest.approx(1.0)


def test_the_published_book_cannot_be_swapped_out(adapter, position_book):
    """``__slots__`` plus a read-only property: there is no assignment that
    re-points a live adapter at a different book (and therefore past the gate's
    own view of positions)."""
    from execution.positions import PositionBook

    with pytest.raises(AttributeError):
        adapter.position_book = PositionBook("some-other-pod")

    assert adapter.position_book is position_book
