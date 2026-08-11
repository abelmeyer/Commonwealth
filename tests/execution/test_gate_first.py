"""The central claim: the gate runs first, and a denial is final.

This is the file to attack. If any test here can be made to pass while the
adapter quietly works a denied order, the whole package is decoration.

"First" is proven the strong way — the tripwire book source records every
consultation, so the assertion is that the order was never **walked**, not
merely that no fill survived. A test that only checked ``adapter.fills() == ()``
afterwards would also pass for an adapter that simulated the fill, discarded
it, and reported a denial.

One honest boundary, stated rather than hidden: the adapter *does* read mid
prices before the gate, because the gate's exposure checks cannot be computed
against an unvalued book — marking is read-only and carries no order
semantics. Working the order is what waits for the gate, and that is what
these tests pin.

"Final" means three separate things and each has its own test:

1. denied orders never reach the book,
2. no position, P&L, fill or fee state changes,
3. the order id is spent, so a retry is a duplicate rejection rather than a
   second bite at the gate.
"""
from __future__ import annotations

import inspect

import pytest

from execution.messages import DUPLICATE_ORDER_ID, GATE_DENIED, REJECTED
from execution.paper import PaperExecutionAdapter
from village.decision import (
    DAILY_LOSS_LIMIT_REACHED,
    INSTRUMENT_NOT_IN_MANDATE,
    KILL_SWITCH_ENGAGED,
    ORDER_SIZE_EXCEEDED,
    POD_NOT_AUTHORISED,
    POSITION_LIMIT_EXCEEDED,
    RISK_CONFIG_MISSING,
)

from tests.execution.conftest import INSTRUMENT, POD, TripwireBookSource, make_order

# --------------------------------------------------------- the ordering claim


def test_a_denied_order_is_never_walked(adapter_factory, kill_switch_path):
    """The kill switch is engaged and the book records every consultation. The
    order must be denied without the book ever being walked."""
    kill_switch_path.write_text("halt: testing", encoding="utf-8")
    tripwire = TripwireBookSource()
    adapter = adapter_factory(book_override=tripwire)

    ack = adapter.submit(make_order())

    assert ack.status == REJECTED
    assert ack.reject_code == GATE_DENIED
    assert KILL_SWITCH_ENGAGED in ack.gate_codes
    assert tripwire.walks == [], f"a denied order was worked: {tripwire.touched}"


def test_the_tripwire_would_catch_an_adapter_that_walked_first(adapter_factory):
    """Prove the tripwire can fire. A guard that cannot fail is a comment.

    With the kill switch clear, the very same adapter and the very same
    tripwire DO record a walk — so the empty ``walks`` list above is a fact
    about the denial, not about the fixture.
    """
    tripwire = TripwireBookSource()
    adapter = adapter_factory(book_override=tripwire)

    adapter.submit(make_order())

    assert tripwire.walks == [INSTRUMENT]


# ---------------------------------------------------- each denial, one at a time


def test_the_kill_switch_halts_everything(adapter, kill_switch_path):
    kill_switch_path.write_text("stop", encoding="utf-8")

    ack = adapter.submit(make_order())

    assert ack.gate_codes == (KILL_SWITCH_ENGAGED,)
    assert adapter.positions() == {}


def test_a_missing_risk_config_denies(adapter_factory, gate_factory, tmp_path):
    """SPEC §12 puts ``risk.yaml`` outside the village's charter, and it does
    not exist yet. Nothing to enforce must never read as nothing to object to."""
    adapter = adapter_factory(gate_override=gate_factory(risk=tmp_path / "absent.yaml"))

    ack = adapter.submit(make_order())

    assert ack.gate_codes == (RISK_CONFIG_MISSING,)


def test_an_instrument_outside_the_mandate_denies(adapter):
    ack = adapter.submit(make_order(instrument="DOGE-USD-PERP"))

    assert ack.gate_codes == (INSTRUMENT_NOT_IN_MANDATE,)
    assert adapter.positions() == {}


def test_an_oversized_order_denies(adapter):
    """Mandate ``max_order_size`` is 3.0; the book would happily fill 3.0 and
    the gate is what stops 4.0."""
    ack = adapter.submit(make_order(quantity=4.0))

    assert ack.gate_codes == (ORDER_SIZE_EXCEEDED,)
    assert adapter.fills() == ()


def test_another_pods_order_denies(adapter):
    ack = adapter.submit(make_order(pod_id="victor-someone-else"))

    assert ack.gate_codes == (POD_NOT_AUTHORISED,)


def test_the_position_limit_denies_once_the_book_has_grown_into_it(adapter):
    """Mandate ``max_position`` is 10.0 and ``max_order_size`` is 3.0. Three
    permitted 3.0-unit orders get to 9.0; the fourth would breach and is
    denied. The limit binds against the adapter's *own* accumulated book,
    which is the loop this package exists to close."""
    for n in range(3):
        ack = adapter.submit(make_order(order_id=f"fill-{n}", quantity=3.0))
        assert ack.accepted, ack.reason

    assert adapter.positions()[INSTRUMENT] == pytest.approx(9.0)

    ack = adapter.submit(make_order(order_id="one-too-many", quantity=3.0))

    assert ack.gate_codes == (POSITION_LIMIT_EXCEEDED,)
    assert adapter.positions()[INSTRUMENT] == pytest.approx(9.0)


def test_the_daily_loss_limit_denies(adapter, position_book):
    """The mandate caps the day's loss at 5,000. Losses are booked onto the
    same position book the gate reads, so the halt is enforced against real
    accumulated P&L rather than a number handed in."""
    position_book.apply_fill(instrument=INSTRUMENT, side="buy", quantity=1.0, price=56_000.0)
    position_book.apply_fill(instrument=INSTRUMENT, side="sell", quantity=1.0, price=50_000.0)
    assert position_book.realized_pnl == pytest.approx(-6_000.0)

    ack = adapter.submit(make_order())

    assert ack.gate_codes == (DAILY_LOSS_LIMIT_REACHED,)
    assert adapter.fills() == ()


# ------------------------------------------------------------- finality claims


def test_a_denial_leaves_no_trace_on_the_book(adapter, kill_switch_path):
    kill_switch_path.write_text("stop", encoding="utf-8")

    adapter.submit(make_order())

    assert adapter.positions() == {}
    assert adapter.fills() == ()
    assert adapter.realized_pnl == 0.0
    assert adapter.fees_paid == 0.0


def test_a_denied_order_cannot_be_resubmitted_once_the_limits_move(
    adapter, kill_switch_path
):
    """The retry loop this closes: deny, wait for the limit to relax, resubmit
    the same order. Judging it twice is how a denial becomes advisory."""
    kill_switch_path.write_text("stop", encoding="utf-8")
    denied = adapter.submit(make_order(order_id="ord-retry"))
    assert denied.reject_code == GATE_DENIED

    kill_switch_path.unlink()  # the operator clears the halt

    retried = adapter.submit(make_order(order_id="ord-retry"))

    assert retried.status == REJECTED
    assert retried.reject_code == DUPLICATE_ORDER_ID
    assert adapter.positions() == {}
    # A *new* id is judged on its merits, so the burn is per-order and not a
    # latch that would silently stop the adapter working.
    assert adapter.submit(make_order(order_id="ord-fresh")).accepted


def test_the_gates_own_words_are_reported_without_paraphrase(adapter, kill_switch_path):
    kill_switch_path.write_text("stop", encoding="utf-8")

    ack = adapter.submit(make_order())

    assert ack.reason.startswith("kill_switch: kill_switch_engaged")


# ------------------------------------------------- there is no way around it


def test_the_adapter_cannot_be_built_without_a_gate(book, position_book, ledger):
    """No default, no ``None``, no "ungated mode". An adapter that can be
    constructed without a gate will eventually be constructed without one."""
    with pytest.raises(ValueError):
        PaperExecutionAdapter(None, book, position_book, ledger)
    with pytest.raises(TypeError):
        PaperExecutionAdapter(book_override=None)  # type: ignore[call-arg]


def test_no_public_method_offers_a_way_to_skip_the_gate():
    """A ``force=``/``skip_gate=`` keyword is how the exception becomes the
    rule. There is not one, and this is what would notice it appearing."""
    public = {name for name in dir(PaperExecutionAdapter) if not name.startswith("_")}

    # ``position_book`` was added deliberately (turning-point C6): it replaced
    # ``bench.shadow``'s read of the private ``adapter._positions``. It is a
    # read-only property over an object the constructor already required, so it
    # widens no capability — the only route that MOVES the book is still
    # ``submit``, and therefore still the gate. This set is a pin, not a
    # permission: extending it is meant to require exactly this edit.
    assert public == {
        "submit",
        "cancel",
        "positions",
        "position_book",
        "fills",
        "venue",
        "realized_pnl",
        "fees_paid",
    }

    forbidden = ("force", "skip", "bypass", "override", "unchecked", "gate")
    for name in public:
        member = getattr(PaperExecutionAdapter, name)
        if not callable(member):
            continue
        for parameter in inspect.signature(member).parameters:
            assert not any(word in parameter.lower() for word in forbidden), (
                f"{name}({parameter}) reads like a gate bypass"
            )
