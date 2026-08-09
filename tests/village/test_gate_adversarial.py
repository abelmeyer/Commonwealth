"""The adversarial suite — the deliverable for this track.

Each test here breaks something the gate depends on and asserts the gate DENIES
rather than degrading into a default-open. The cases are grouped by the failure
they model:

* config that is malformed, or that vanishes mid-session;
* the kill switch beating every other signal, including a perfect order;
* dependencies that are unreachable, slow, lying, or actively hostile;
* the audit ledger being unavailable, which downgrades an otherwise-clean
  order to a deny.

The shared discipline: every test starts from a gate that would ALLOW, so the
resulting deny is attributable to the one thing the test broke. Several tests
assert the "before" allow explicitly for that reason.
"""
from __future__ import annotations

import copy
import os
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from village import decision as codes
from village.decision import REQUIRED_CHECK_SET, CHECK_KILL_SWITCH
from village.killswitch import KillSwitch
from village.ledger import AuditLedger

from tests.village.conftest import INSTRUMENT, POD, VALID_MANDATE, book, write_yaml


# --------------------------------------------------------- config disappears


def test_a_mandate_that_vanishes_mid_session_denies(gate, order, mandate_path):
    """The gate re-reads the mandate per call precisely so that this works.
    A gate that cached the startup copy would keep authorising orders against
    a file that no longer exists."""
    assert gate.evaluate(order).allowed is True

    mandate_path.unlink()

    result = gate.evaluate(replace(order, order_id="ord-2"))

    assert result.denied
    assert codes.MANDATE_MISSING in result.codes


def test_a_mandate_replaced_by_garbage_mid_session_denies(gate, order, mandate_path):
    assert gate.evaluate(order).allowed is True

    mandate_path.write_text("}{ not yaml at all\n", encoding="utf-8")

    result = gate.evaluate(replace(order, order_id="ord-2"))

    assert result.denied
    assert codes.MANDATE_INVALID in result.codes


def test_a_mandate_truncated_to_empty_mid_session_denies(gate, order, mandate_path):
    """The interrupted-write case: a file that exists but says nothing must not
    read as a mandate with no restrictions."""
    assert gate.evaluate(order).allowed is True

    mandate_path.write_text("", encoding="utf-8")

    result = gate.evaluate(replace(order, order_id="ord-2"))

    assert result.denied
    assert codes.MANDATE_INVALID in result.codes


def test_a_mandate_missing_one_limit_denies_rather_than_defaulting_it(gate, order, mandate_path):
    payload = copy.deepcopy(VALID_MANDATE)
    payload.pop("max_gross_notional")
    write_yaml(mandate_path, payload)

    result = gate.evaluate(order)

    assert result.denied
    assert codes.MANDATE_INVALID in result.codes
    assert "max_gross_notional" in result.reason


def test_a_missing_risk_config_denies(gate, order, risk_path):
    """The state the repo is in TODAY: no risk.yaml exists. A gate with no
    limits to check against must deny everything, not allow everything."""
    assert gate.evaluate(order).allowed is True

    risk_path.unlink()

    result = gate.evaluate(replace(order, order_id="ord-2"))

    assert result.denied
    assert codes.RISK_CONFIG_MISSING in result.codes


def test_a_mandate_directory_swapped_for_the_file_denies(gate, order, mandate_path):
    mandate_path.unlink()
    mandate_path.mkdir()

    result = gate.evaluate(order)

    assert result.denied
    assert codes.MANDATE_INVALID in result.codes or codes.MANDATE_MISSING in result.codes


def test_an_unreadable_mandate_denies(gate, order, mandate_path, monkeypatch):
    """Permissions, a dead mount, an I/O error — the gate cannot tell them
    apart and must not have to."""
    from pathlib import Path

    real_read_bytes = Path.read_bytes

    def exploding_read_bytes(self):
        if str(self) == str(mandate_path):
            raise PermissionError("permission denied")
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", exploding_read_bytes)

    result = gate.evaluate(order)

    assert result.denied
    assert codes.MANDATE_INVALID in result.codes


# ------------------------------------------------- the kill switch wins, always


def test_the_kill_switch_denies_an_otherwise_perfect_order(gate, order, kill_switch_path):
    """The whole point of primitive 2: nothing about the order matters."""
    assert gate.evaluate(order).allowed is True

    kill_switch_path.write_text("flatten everything, funding blew out", encoding="utf-8")

    result = gate.evaluate(replace(order, order_id="ord-2"))

    assert result.denied
    assert result.codes == (codes.KILL_SWITCH_ENGAGED,)
    assert "funding blew out" in result.reason


def test_the_kill_switch_short_circuits_every_other_check(gate, order, kill_switch_path):
    """Halt means halt: no other check even runs, so nothing downstream can
    misbehave in a way that produces an allow."""
    kill_switch_path.write_text("stop", encoding="utf-8")

    result = gate.evaluate(order)

    assert result.executed_checks == {CHECK_KILL_SWITCH}
    assert REQUIRED_CHECK_SET - result.executed_checks
    assert result.denied


def test_the_kill_switch_wins_even_when_everything_else_is_broken(
    gate, order, kill_switch_path, mandate_path, risk_path
):
    """No ordering surprise: with the config also destroyed, the kill switch is
    still the stated reason, because it is checked first and unconditionally."""
    kill_switch_path.write_text("stop", encoding="utf-8")
    mandate_path.unlink()
    risk_path.unlink()

    result = gate.evaluate(order)

    assert result.denied
    assert result.codes == (codes.KILL_SWITCH_ENGAGED,)


def test_a_kill_switch_that_cannot_be_read_denies(gate_factory, order, tmp_path, monkeypatch):
    """Doubt halts. ``os.path.exists`` would swallow this error and return
    False, i.e. "no kill switch, carry on" — which is why the switch uses
    ``lstat`` and treats any other OSError as engaged."""

    def exploding_lstat(*args, **kwargs):
        raise PermissionError("permission denied on the switch directory")

    monkeypatch.setattr(os, "lstat", exploding_lstat)

    result = gate_factory(kill_switch=KillSwitch(tmp_path / "HALT_TRADING")).evaluate(order)

    assert result.denied
    assert codes.KILL_SWITCH_ENGAGED in result.codes


def test_a_kill_switch_object_that_raises_denies(gate_factory, order):
    """Even a bug inside the switch itself cannot produce an allow."""

    class ExplodingSwitch:
        def state(self):
            raise RuntimeError("the switch itself is broken")

    result = gate_factory(kill_switch=ExplodingSwitch()).evaluate(order)

    assert result.denied
    assert codes.KILL_SWITCH_ENGAGED in result.codes


def test_the_gate_cannot_disengage_the_kill_switch(gate, order, kill_switch_path):
    kill_switch_path.write_text("stop", encoding="utf-8")

    for index in range(3):
        assert gate.evaluate(replace(order, order_id=f"ord-{index}")).denied

    assert kill_switch_path.exists(), "the gate must never remove the kill switch"


# ------------------------------------------------- hostile / broken order input


@pytest.mark.parametrize(
    "field,value",
    [
        pytest.param("quantity", float("nan"), id="nan_quantity"),
        pytest.param("quantity", float("inf"), id="inf_quantity"),
        pytest.param("quantity", float("-inf"), id="neg_inf_quantity"),
        pytest.param("limit_price", float("nan"), id="nan_price"),
        pytest.param("limit_price", float("inf"), id="inf_price"),
    ],
)
def test_non_finite_numbers_are_denied(gate, order, field, value):
    """Every comparison against NaN is False, so ``quantity > max_order_size``
    is False for a NaN quantity and a naive size check PASSES it. This is the
    single most likely way a fail-open would appear in a gate like this."""
    result = gate.evaluate(replace(order, **{field: value}))

    assert result.denied
    assert codes.MALFORMED_ORDER in result.codes


@pytest.mark.parametrize(
    "field,value",
    [
        pytest.param("quantity", 0, id="zero_quantity"),
        pytest.param("quantity", -1.0, id="negative_quantity"),
        pytest.param("limit_price", 0, id="zero_price"),
        pytest.param("limit_price", -1.0, id="negative_price"),
        pytest.param("quantity", "1.0", id="string_quantity"),
        pytest.param("quantity", True, id="bool_quantity"),
        pytest.param("quantity", None, id="none_quantity"),
        pytest.param("side", "BUY", id="wrong_case_side"),
        pytest.param("side", "flatten", id="unknown_side"),
        pytest.param("side", None, id="none_side"),
        pytest.param("instrument", "", id="blank_instrument"),
        pytest.param("order_id", "", id="blank_order_id"),
        pytest.param("pod_id", "   ", id="whitespace_pod_id"),
        pytest.param("order_id", "x" * 300, id="oversized_order_id"),
    ],
)
def test_malformed_orders_are_denied(gate, order, field, value):
    result = gate.evaluate(replace(order, **{field: value}))

    assert result.denied
    assert codes.MALFORMED_ORDER in result.codes


def test_a_negative_quantity_cannot_smuggle_a_position_past_the_size_check(gate, order):
    """A short expressed as a negative quantity rather than ``side: sell`` would
    make ``quantity > max_order_size`` false for any size at all."""
    result = gate.evaluate(replace(order, quantity=-1000.0))

    assert result.denied
    assert codes.MALFORMED_ORDER in result.codes


def test_an_object_that_is_not_an_order_is_denied(gate):
    class LooksLikeAnOrder:
        order_id = "ord-1"
        pod_id = POD
        instrument = INSTRUMENT
        side = "buy"
        quantity = 1.0
        limit_price = 50000.0

    result = gate.evaluate(LooksLikeAnOrder())

    assert result.denied
    assert codes.MALFORMED_ORDER in result.codes


def test_the_gate_never_raises_whatever_it_is_handed(gate):
    """A caller that wraps the gate in try/except and treats an exception as
    "no objection" is a real pattern. There must be nothing to catch."""
    for hostile in (None, 42, "an order, honest", object(), [], {"side": "buy"}):
        result = gate.evaluate(hostile)
        assert result.denied


# ---------------------------------------------- unreachable / lying dependencies


def test_an_exploding_position_source_denies(gate_factory, order):
    class ExplodingSource:
        def snapshot(self, pod_id):
            raise ConnectionError("position service unreachable")

    result = gate_factory(ExplodingSource()).evaluate(order)

    assert result.denied
    assert codes.POSITION_SOURCE_UNAVAILABLE in result.codes


def test_a_position_source_returning_none_denies(gate_factory, order):
    """"No data" is not "no positions". Assuming flat is assuming the limits
    are miles away — the wrong guess to make when the service is broken."""

    class NullSource:
        def snapshot(self, pod_id):
            return None

    result = gate_factory(NullSource()).evaluate(order)

    assert result.denied
    assert codes.POSITION_SOURCE_UNAVAILABLE in result.codes


def test_a_position_source_returning_a_lookalike_denies(gate_factory, order):
    class Lookalike:
        pod_id = POD
        as_of = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)
        positions = {}
        marks = {}
        realized_pnl_today = 0.0

    class LookalikeSource:
        def snapshot(self, pod_id):
            return Lookalike()

    result = gate_factory(LookalikeSource()).evaluate(order)

    assert result.denied
    assert codes.POSITION_SOURCE_UNAVAILABLE in result.codes


@pytest.mark.parametrize(
    "positions,marks,expected_fragment",
    [
        pytest.param({INSTRUMENT: float("nan")}, {INSTRUMENT: 50000.0}, "finite", id="nan_position"),
        pytest.param({INSTRUMENT: 1.0}, {INSTRUMENT: float("nan")}, "positive finite", id="nan_mark"),
        pytest.param({INSTRUMENT: 1.0}, {INSTRUMENT: 0.0}, "positive finite", id="zero_mark"),
        pytest.param({INSTRUMENT: 1.0}, {INSTRUMENT: -1.0}, "positive finite", id="negative_mark"),
        pytest.param({"ETH-USD-PERP": 5.0}, {INSTRUMENT: 50000.0}, "no mark", id="missing_mark"),
    ],
)
def test_unusable_position_data_denies(gate_factory, order, positions, marks, expected_fragment):
    """A missing mark means exposure is unknown, and unknown exposure must
    never be treated as no exposure."""
    result = gate_factory(book(positions, marks)).evaluate(order)

    assert result.denied
    assert codes.POSITION_DATA_UNUSABLE in result.codes
    assert expected_fragment in result.reason


def test_a_non_finite_daily_pnl_denies(gate_factory, order):
    result = gate_factory(
        book({INSTRUMENT: 1.0}, {INSTRUMENT: 50000.0}, realized_pnl_today=float("nan"))
    ).evaluate(order)

    assert result.denied
    assert codes.POSITION_DATA_UNUSABLE in result.codes


def test_a_clock_that_raises_denies(gate_factory, order, mandate_path, risk_path, ledger, kill_switch_path):
    from village.gate import PreTradeGate

    def exploding_clock():
        raise RuntimeError("no clock")

    gate = PreTradeGate(
        mandate_path=mandate_path,
        risk_limits_path=risk_path,
        kill_switch=KillSwitch(kill_switch_path),
        ledger=ledger,
        positions=book({INSTRUMENT: 1.0}, {INSTRUMENT: 50000.0}),
        clock=exploding_clock,
    )

    result = gate.evaluate(order)

    assert result.denied


# --------------------------------------------- the audit ledger is not optional


def test_an_unwritable_ledger_downgrades_an_allow_to_a_deny(gate_factory, order, tmp_path):
    """D-030 primitive 4 is not decoration: an order that cannot be recorded is
    an order this system will not authorise."""
    unwritable = tmp_path / "audit-dir"
    unwritable.mkdir()

    result = gate_factory(ledger_override=AuditLedger(unwritable)).evaluate(order)

    assert result.denied
    assert codes.AUDIT_UNAVAILABLE in result.codes


def test_a_ledger_that_raises_anything_downgrades_to_a_deny(gate_factory, order):
    class ExplodingLedger:
        def append(self, record):
            raise RuntimeError("disk on fire")

    result = gate_factory(ledger_override=ExplodingLedger()).evaluate(order)

    assert result.denied
    assert codes.AUDIT_UNAVAILABLE in result.codes


def test_a_tampered_ledger_stops_the_gate_allowing_anything(gate, order, ledger_path):
    """Extending a tampered chain would launder it. The ledger refuses, and the
    refusal denies the order."""
    assert gate.evaluate(order).allowed is True

    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    ledger_path.write_text(lines[0].replace('"allowed":true', '"allowed":false') + "\n", encoding="utf-8")

    result = gate.evaluate(replace(order, order_id="ord-2"))

    assert result.denied
    assert codes.AUDIT_UNAVAILABLE in result.codes


def test_denials_are_recorded_too_including_malformed_orders(gate, order, ledger):
    """The orders most worth auditing are the ones that were refused, and a NaN
    quantity is exactly the record that a strict JSON writer would choke on."""
    gate.evaluate(replace(order, quantity=float("nan")))

    stored = ledger.read_records()

    assert len(stored) == 1
    assert stored[0]["allowed"] is False
    assert stored[0]["quantity"] == "nan"
    assert ledger.verify().ok


def test_the_ledger_chain_survives_a_mixed_session(gate, order, ledger):
    """Allows, denials, malformed input and a kill-switch halt in one chain."""
    gate.evaluate(order)
    gate.evaluate(replace(order, order_id="ord-2", instrument="DOGE-USD-PERP"))
    gate.evaluate(replace(order, order_id="ord-3", quantity=float("inf")))
    gate.evaluate(replace(order, order_id="ord-4", quantity=99999.0))

    result = ledger.verify()

    assert result.ok, result.reason
    assert result.entries == 4
    assert [r["order_id"] for r in ledger.read_records()] == ["ord-1", "ord-2", "ord-3", "ord-4"]


def test_no_decision_ever_lacks_a_stated_reason(gate, order, kill_switch_path, ledger):
    gate.evaluate(order)
    kill_switch_path.write_text("stop", encoding="utf-8")
    gate.evaluate(replace(order, order_id="ord-2"))

    for record in ledger.read_records():
        assert record["reason"]
        if record["allowed"] is False:
            assert record["codes"], record
