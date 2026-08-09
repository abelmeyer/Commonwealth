"""Shared fixtures for the Victors' Village safety-primitive tests.

The default fixtures build a gate whose every input is *valid and permissive*,
so each adversarial test breaks exactly one thing and the resulting DENY can
only be attributed to that one thing. A test that passes because two things
were broken proves nothing.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import yaml

from village.gate import PreTradeGate
from village.killswitch import KillSwitch
from village.ledger import AuditLedger
from village.orders import PortfolioSnapshot, ProposedOrder, StaticPositionSource

POD = "victor-test"
INSTRUMENT = "BTC-USD-PERP"
NOW = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)

VALID_MANDATE = {
    "pod_id": POD,
    "instruments": [INSTRUMENT, "ETH-USD-PERP"],
    "max_order_size": 2.0,
    "max_order_notional": 100000.0,
    "max_position": 10.0,
    "max_gross_notional": 500000.0,
    "max_net_notional": 300000.0,
    "max_daily_loss": 5000.0,
}

VALID_RISK_LIMITS = {
    "max_order_notional": 150000.0,
    "max_position_notional": 400000.0,
    "max_gross_notional": 600000.0,
    "max_net_notional": 400000.0,
    "max_daily_loss": 20000.0,
    "max_snapshot_age_seconds": 30.0,
}


def write_yaml(path, payload) -> None:
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")


@pytest.fixture
def frozen_clock():
    """A clock the tests move deliberately, so staleness is never wall-clock luck."""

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
    return tmp_path / "audit" / "gate.jsonl"


@pytest.fixture
def ledger(ledger_path):
    return AuditLedger(ledger_path)


@pytest.fixture
def snapshot():
    return PortfolioSnapshot(
        pod_id=POD,
        as_of=NOW,
        positions={INSTRUMENT: 1.0},
        marks={INSTRUMENT: 50000.0},
        realized_pnl_today=-100.0,
    )


@pytest.fixture
def positions(snapshot):
    return StaticPositionSource(snapshot)


def book(positions=None, marks=None, realized_pnl_today=0.0, pod_id=POD, as_of=NOW):
    """A position source over a hand-written book, for the exposure tests."""
    return StaticPositionSource(
        PortfolioSnapshot(
            pod_id=pod_id,
            as_of=as_of,
            positions=positions if positions is not None else {},
            marks=marks if marks is not None else {},
            realized_pnl_today=realized_pnl_today,
        )
    )


@pytest.fixture
def gate_factory(mandate_path, risk_path, kill_switch_path, ledger, positions, frozen_clock):
    """Build a gate, overriding one collaborator at a time.

    Tests swap a single input and leave the rest valid, so a resulting DENY can
    only be attributed to the thing that was changed.
    """

    def build(source=None, ledger_override=None, kill_switch=None):
        return PreTradeGate(
            mandate_path=mandate_path,
            risk_limits_path=risk_path,
            kill_switch=kill_switch or KillSwitch(kill_switch_path),
            ledger=ledger_override or ledger,
            positions=source if source is not None else positions,
            clock=frozen_clock,
        )

    return build


@pytest.fixture
def gate(gate_factory):
    return gate_factory()


@pytest.fixture
def order():
    """An order comfortably inside every limit in the fixtures above."""
    return ProposedOrder(
        order_id="ord-1",
        pod_id=POD,
        instrument=INSTRUMENT,
        side="buy",
        quantity=1.0,
        limit_price=50000.0,
    )
