"""Everything broken, one thing at a time.

The property under test throughout: **no failure anywhere produces a fill, a
position, or an exception out of ``submit``.** A collaborator that lies, a
ledger that refuses, a fee model that throws, a caller that passes rubbish —
each becomes a recorded rejection with the book untouched.

The lying-book-source tests matter most. A book source is a collaborator, and
an adapter that trusts its collaborator's arithmetic has moved the safety
boundary to the least reviewed file in the system.
"""
from __future__ import annotations

import pytest

from execution.books import SimulatedFill
from execution.errors import BookUnavailable
from execution.messages import (
    AUDIT_UNAVAILABLE,
    BOOK_UNAVAILABLE,
    FEE_MODEL_FAILED,
    INTERNAL_ERROR,
    MALFORMED_SIMULATION,
    REJECTED,
)

from tests.execution.conftest import INSTRUMENT, NOW, make_order


class _LyingBookSource:
    """Returns whatever the test tells it to, however impossible."""

    def __init__(self, fill: SimulatedFill) -> None:
        self._fill = fill

    def mid(self, instrument, asof):
        return 50_000.0

    def marketable_fill(self, instrument, side, size, asof, limit_price=None):
        return self._fill


def _fill(**overrides) -> SimulatedFill:
    base = dict(
        instrument=INSTRUMENT,
        side="buy",
        requested_size=1.0,
        filled_size=1.0,
        unfilled_size=0.0,
        vwap=50_010.0,
        mid=50_000.0,
        slippage_bps=2.0,
        levels_walked=1,
        worst_price=50_010.0,
        asof=NOW,
    )
    base.update(overrides)
    return SimulatedFill(**base)


class _BrokenBookSource:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def mid(self, instrument, asof):
        return 50_000.0

    def marketable_fill(self, instrument, side, size, asof, limit_price=None):
        raise self._exc


# ------------------------------------------------------------- broken sources


@pytest.mark.parametrize(
    "exc",
    [
        BookUnavailable("no book"),
        RuntimeError("the feed died mid-walk"),
        KeyError("symbol"),
    ],
)
def test_a_book_source_that_fails_denies_rather_than_assuming_no_fill(adapter_factory, exc):
    adapter = adapter_factory(book_override=_BrokenBookSource(exc))

    ack = adapter.submit(make_order())

    assert ack.status == REJECTED
    assert ack.reject_code == BOOK_UNAVAILABLE
    assert adapter.positions() == {}


# --------------------------------------------------------------- lying sources


@pytest.mark.parametrize(
    "bad,why",
    [
        (_fill(filled_size=5.0), "filled more than was asked for"),
        (_fill(filled_size=float("nan")), "a NaN quantity"),
        (_fill(filled_size=-1.0), "a negative quantity"),
        (_fill(vwap=None), "a fill with no price"),
        (_fill(vwap=float("nan")), "a NaN price"),
        (_fill(vwap=0.0), "a zero price"),
        (_fill(vwap=-50_010.0), "a negative price"),
    ],
)
def test_an_impossible_fill_is_rejected_and_never_reaches_the_book(adapter_factory, bad, why):
    adapter = adapter_factory(book_override=_LyingBookSource(bad))

    ack = adapter.submit(make_order(quantity=1.0))

    assert ack.status == REJECTED, why
    assert ack.reject_code == MALFORMED_SIMULATION
    assert adapter.positions() == {}
    assert adapter.fills() == ()


def test_a_fill_above_its_own_limit_price_is_rejected(adapter_factory):
    """The gate approved a notional computed at the limit price. A fill above
    it would mean the account limit was checked against a number that never
    happened — so the cap is re-checked here, independently of the source that
    was supposed to enforce it."""
    adapter = adapter_factory(book_override=_LyingBookSource(_fill(vwap=60_000.0)))

    ack = adapter.submit(make_order(quantity=1.0, limit_price=50_050.0))

    assert ack.reject_code == MALFORMED_SIMULATION
    assert "above the limit price" in ack.reason
    assert adapter.positions() == {}


def test_a_sell_below_its_own_limit_price_is_rejected(adapter_factory):
    adapter = adapter_factory(
        book_override=_LyingBookSource(_fill(side="sell", vwap=40_000.0))
    )

    ack = adapter.submit(make_order(side="sell", quantity=1.0, limit_price=49_975.0))

    assert ack.reject_code == MALFORMED_SIMULATION
    assert "below the limit price" in ack.reason


# ------------------------------------------------------------ broken fee model


@pytest.mark.parametrize(
    "fee_model,expected_fragment",
    [
        (lambda *a: 1 / 0, "fee model raised"),
        (lambda *a: float("nan"), "non-finite"),
        (lambda *a: -5.0, "rebate"),
        (lambda *a: "free", "non-finite"),
    ],
)
def test_a_broken_fee_model_denies_rather_than_charging_nothing(
    adapter_factory, fee_model, expected_fragment
):
    """Silently falling back to a zero fee would make a broken fee model the
    most profitable configuration available."""
    adapter = adapter_factory(fee_model=fee_model)

    ack = adapter.submit(make_order())

    assert ack.status == REJECTED
    assert ack.reject_code == FEE_MODEL_FAILED
    assert expected_fragment in ack.reason
    assert adapter.positions() == {}


# ---------------------------------------------------------------- broken audit


class _RefusingLedger:
    """Accepts the gate's decision, then refuses everything else.

    Split that way on purpose: the gate has to be able to write, or the order
    is denied before execution is reached and the test would be proving the
    wrong thing.
    """

    def __init__(self, real) -> None:
        self._real = real
        self.calls = 0

    def append(self, record):
        if record.get("kind") == "gate_decision":
            return self._real.append(record)
        self.calls += 1
        raise OSError("the audit volume is full")


def test_an_unauditable_fill_is_not_a_fill(adapter_factory, ledger):
    """SPEC §12 primitive 4 is not optional. The fill is simulated, cannot be
    written down, and therefore does not happen: the position book must be
    untouched."""
    adapter = adapter_factory(ledger_override=_RefusingLedger(ledger))

    ack = adapter.submit(make_order())

    assert ack.status == REJECTED
    assert ack.reject_code == AUDIT_UNAVAILABLE
    assert adapter.positions() == {}
    assert adapter.fills() == ()
    # And no half-written execution record survived in the real ledger.
    assert [r["kind"] for r in ledger.read_records()] == ["gate_decision"]


# ------------------------------------------------------------- broken callers


class _ExplodingGate:
    def evaluate(self, order):
        raise RuntimeError("the gate itself is broken")


def test_a_gate_that_raises_is_a_rejection_not_an_exception(adapter_factory):
    """``village.gate.evaluate`` is built never to raise. If a future gate
    breaks that contract, execution must still fail closed rather than
    propagate — a caller catching the exception would read it as no objection."""
    adapter = adapter_factory(gate_override=_ExplodingGate())

    ack = adapter.submit(make_order())

    assert ack.status == REJECTED
    assert ack.reject_code == INTERNAL_ERROR
    assert adapter.positions() == {}


@pytest.mark.parametrize("rubbish", [None, "an order", 42, object()])
def test_submitting_rubbish_returns_a_rejection_rather_than_raising(adapter, rubbish):
    ack = adapter.submit(rubbish)

    assert ack.status == REJECTED
    assert adapter.positions() == {}


@pytest.mark.parametrize("quantity", [0.0, -1.0, float("nan"), float("inf")])
def test_a_malformed_quantity_is_denied_by_the_gate_and_still_recorded(adapter, ledger, quantity):
    """A malformed order is the record most worth keeping, and the ledger
    refuses non-JSON floats — so NaN has to survive the round trip as text
    rather than making the write fail."""
    ack = adapter.submit(make_order(quantity=quantity))

    assert ack.status == REJECTED
    assert adapter.positions() == {}
    assert ledger.verify().ok
    assert any(r["kind"] == "execution_order" for r in ledger.read_records())


def test_an_adapter_survives_a_broken_clock(adapter_factory, gate, book, position_book, ledger):
    """A clock that raises is not a reason to trade, and not a reason to
    crash: the timestamp goes blank and the order is still judged."""
    from execution.paper import PaperExecutionAdapter

    def broken_clock():
        raise RuntimeError("no clock")

    adapter = PaperExecutionAdapter(gate, book, position_book, ledger, clock=broken_clock)

    ack = adapter.submit(make_order())

    assert ack.acknowledged_at == ""
    assert ack.accepted
