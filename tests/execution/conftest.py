"""Shared fixtures for the paper-execution tests.

Same discipline as ``tests/village/conftest.py``: the default fixtures build an
adapter whose every input is valid and permissive, so each test breaks exactly
one thing and the resulting rejection can only be attributed to that thing. A
test that passes because two things were broken proves nothing.

The one addition is the **tripwire book source**: a book that raises if it is
consulted at all. Tests that assert "a denied order never reaches the market"
use it, so the claim is enforced by the market being unreachable rather than by
inspecting a fill count afterwards.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import yaml

from execution.books import synthetic_book_source
from execution.messages import ExecutionOrder
from execution.paper import PaperExecutionAdapter
from execution.positions import PositionBook
from village.gate import PreTradeGate
from village.killswitch import KillSwitch
from village.ledger import AuditLedger

POD = "victor-paper"
INSTRUMENT = "BTC-USD-PERP"
OTHER = "ETH-USD-PERP"
NOW = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)

#: A book with 3.0 units on each side across three levels, so a 1.0-unit order
#: fills at the touch, a 2.5-unit order walks two levels, and a 4.0-unit order
#: cannot be filled from displayed depth at all.
BIDS = [(49_990.0, 1.0), (49_980.0, 1.0), (49_970.0, 1.0)]
ASKS = [(50_010.0, 1.0), (50_020.0, 1.0), (50_030.0, 1.0)]

VALID_MANDATE = {
    "pod_id": POD,
    "instruments": [INSTRUMENT, OTHER],
    "max_order_size": 3.0,
    "max_order_notional": 200_000.0,
    "max_position": 10.0,
    "max_gross_notional": 900_000.0,
    "max_net_notional": 800_000.0,
    "max_daily_loss": 5_000.0,
}

VALID_RISK_LIMITS = {
    "max_order_notional": 300_000.0,
    "max_position_notional": 900_000.0,
    "max_gross_notional": 1_000_000.0,
    "max_net_notional": 900_000.0,
    "max_daily_loss": 20_000.0,
    "max_snapshot_age_seconds": 30.0,
}


def write_yaml(path, payload) -> None:
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")


class TripwireBookSource:
    """A book source that records every touch and refuses to be walked.

    This is how "the gate runs before the order is worked" is proven: not by
    counting fills after the fact — an adapter that simulated the fill, threw
    it away and reported a denial would pass that check — but by making the
    walk itself observable.

    Marks and walks are recorded separately on purpose. Marking is read-only
    valuation the gate's own exposure checks need in order to be computable at
    all, and it happens before the gate by necessity. Walking is *working the
    order*, and it must not happen until the gate has allowed it. Only the
    second is a safety property; conflating them would make the test assert
    something the design does not, and cannot, claim.
    """

    def __init__(self, mid_price: float = 50_000.0) -> None:
        self.touched = []
        self._mid_price = mid_price

    @property
    def walks(self):
        return [name for kind, name in self.touched if kind == "fill"]

    def mid(self, instrument, asof):
        self.touched.append(("mid", instrument))
        return self._mid_price

    def marketable_fill(self, instrument, side, size, asof, limit_price=None):
        self.touched.append(("fill", instrument))
        raise AssertionError(
            f"the book was walked for {instrument!r} — the gate should have stopped this"
        )


@pytest.fixture
def frozen_clock():
    class Clock:
        def __init__(self) -> None:
            self.now = NOW

        def __call__(self) -> datetime:
            return self.now

        def advance(self, seconds: float) -> None:
            self.now = self.now + timedelta(seconds=seconds)

    return Clock()


@pytest.fixture
def mandate_path(tmp_path):
    path = tmp_path / "mandate.yaml"
    write_yaml(path, VALID_MANDATE)
    return path


@pytest.fixture
def risk_path(tmp_path):
    path = tmp_path / "risk.yaml"
    write_yaml(path, VALID_RISK_LIMITS)
    return path


@pytest.fixture
def kill_switch_path(tmp_path):
    """A path that does NOT exist — the switch is clear until a test touches it."""
    return tmp_path / "HALT_TRADING"


@pytest.fixture
def ledger_path(tmp_path):
    return tmp_path / "audit" / "execution.jsonl"


@pytest.fixture
def ledger(ledger_path):
    return AuditLedger(ledger_path)


@pytest.fixture
def book():
    return synthetic_book_source(
        {
            INSTRUMENT: {"bids": BIDS, "asks": ASKS},
            OTHER: {"bids": [(2_990.0, 20.0)], "asks": [(3_010.0, 20.0)]},
        },
        known_ts=NOW - timedelta(seconds=1),
    )


@pytest.fixture
def position_book():
    return PositionBook(POD)


@pytest.fixture
def gate_factory(mandate_path, risk_path, kill_switch_path, ledger, position_book, frozen_clock):
    def build(*, mandate=None, risk=None, kill_switch=None, ledger_override=None, positions=None):
        return PreTradeGate(
            mandate_path=mandate or mandate_path,
            risk_limits_path=risk or risk_path,
            kill_switch=kill_switch or KillSwitch(kill_switch_path),
            ledger=ledger_override or ledger,
            positions=positions if positions is not None else position_book,
            clock=frozen_clock,
        )

    return build


@pytest.fixture
def gate(gate_factory):
    return gate_factory()


@pytest.fixture
def adapter_factory(gate, book, position_book, ledger, frozen_clock):
    def build(*, gate_override=None, book_override=None, ledger_override=None, fee_model=None):
        return PaperExecutionAdapter(
            gate_override or gate,
            book if book_override is None else book_override,
            position_book,
            ledger_override or ledger,
            fee_model=fee_model,
            clock=frozen_clock,
        )

    return build


@pytest.fixture
def adapter(adapter_factory):
    return adapter_factory()


def make_order(
    order_id="ord-1",
    instrument=INSTRUMENT,
    side="buy",
    quantity=1.0,
    limit_price=50_050.0,
    decision_ts=NOW,
    pod_id=POD,
    time_in_force="ioc",
):
    """An order comfortably inside every limit unless a test says otherwise.

    The default ``limit_price`` sits above every ask level, so the default
    order is marketable through the whole displayed ladder and a test that
    wants a *binding* cap has to set one deliberately.
    """
    return ExecutionOrder(
        order_id=order_id,
        pod_id=pod_id,
        instrument=instrument,
        side=side,
        quantity=quantity,
        limit_price=limit_price,
        decision_ts=decision_ts,
        time_in_force=time_in_force,
    )


@pytest.fixture
def order():
    return make_order()
