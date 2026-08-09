"""The pre-trade gate's ordinary behaviour: one allow, and every limit denying.

The adversarial cases — vanishing config, kill-switch precedence, NaN, an
unwritable ledger — live in ``test_gate_adversarial.py``. This file pins the
boring half, which still has to be right: the single path that allows, and each
limit denying with the correct code when it and nothing else is breached.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from datetime import timedelta, timezone

from village import decision as codes
from village.decision import REQUIRED_CHECK_SET

from tests.village.conftest import INSTRUMENT, NOW, VALID_MANDATE, book, write_yaml


def test_a_compliant_order_is_allowed(gate, order):
    result = gate.evaluate(order)

    assert result.allowed is True, result.reason
    assert result.codes == ()
    assert result.executed_checks == REQUIRED_CHECK_SET


def test_an_allow_requires_every_required_check_to_have_run(gate, order):
    """The structural property behind fail-closed: ``allowed`` is derived from
    the executed check set, so a check that silently stops running turns every
    decision into a deny rather than into a free pass."""
    result = gate.evaluate(order)

    assert result.allowed is True
    assert REQUIRED_CHECK_SET - result.executed_checks == set()

    starved = replace(result, checks=result.checks[:-1])

    assert starved.failures == ()
    assert starved.allowed is False
    assert starved.codes == (codes.INTERNAL_ERROR,)


def test_every_decision_is_recorded_with_its_reason(gate, order, ledger):
    allowed = gate.evaluate(order)
    denied = gate.evaluate(replace(order, order_id="ord-2", instrument="DOGE-USD-PERP"))

    stored = ledger.read_records()

    assert len(stored) == 2
    assert stored[0]["allowed"] is True and stored[0]["order_id"] == "ord-1"
    assert stored[1]["allowed"] is False and stored[1]["order_id"] == "ord-2"
    assert stored[1]["codes"] == [codes.INSTRUMENT_NOT_IN_MANDATE]
    assert stored[1]["reason"]
    assert ledger.verify().ok
    assert allowed.ledger_seq == 0 and denied.ledger_seq == 1


def test_the_ledger_records_every_check_not_only_the_failing_one(gate, order, ledger):
    gate.evaluate(order)

    record = ledger.read_records()[0]

    assert {check["name"] for check in record["checks"]} == REQUIRED_CHECK_SET
    assert record["checks_missing"] == []


# --------------------------------------------------------------- each limit


def test_wrong_pod_is_denied(gate, order):
    result = gate.evaluate(replace(order, pod_id="some-other-pod"))

    assert result.denied
    assert codes.POD_NOT_AUTHORISED in result.codes


def test_instrument_outside_the_universe_is_denied(gate, order):
    result = gate.evaluate(replace(order, instrument="DOGE-USD-PERP"))

    assert result.denied
    assert codes.INSTRUMENT_NOT_IN_MANDATE in result.codes


def test_an_instrument_removed_from_the_universe_is_denied_even_when_held(
    mandate_path, gate, order
):
    """The case that matters after a universe edit: the pod still holds the
    position, so "we already trade it" must not be an implicit exemption."""
    payload = copy.deepcopy(VALID_MANDATE)
    payload["instruments"] = ["ETH-USD-PERP"]
    write_yaml(mandate_path, payload)

    result = gate.evaluate(order)

    assert result.denied
    assert codes.INSTRUMENT_NOT_IN_MANDATE in result.codes


def test_oversized_order_quantity_is_denied(gate, order):
    result = gate.evaluate(replace(order, quantity=2.5))

    assert result.denied
    assert codes.ORDER_SIZE_EXCEEDED in result.codes


def test_order_at_exactly_the_size_limit_is_allowed(gate, order):
    """Boundary pinned deliberately: the mandate says *max*, so the max itself
    is permitted, and a later refactor cannot quietly make it exclusive."""
    result = gate.evaluate(replace(order, quantity=2.0, limit_price=25000.0))

    assert result.allowed is True, result.reason


def test_oversized_order_notional_is_denied(gate, order):
    result = gate.evaluate(replace(order, quantity=1.5, limit_price=90000.0))

    assert result.denied
    assert codes.ORDER_NOTIONAL_EXCEEDED in result.codes


def test_position_limit_is_checked_post_trade(gate_factory, order):
    """9.5 held + 1.0 bought is over the mandate's 10.0 limit even though the
    order itself is small. A per-order-only size check would allow it."""
    gate = gate_factory(book({INSTRUMENT: 9.5}, {INSTRUMENT: 100.0}))

    result = gate.evaluate(replace(order, limit_price=100.0))

    assert result.denied
    assert codes.POSITION_LIMIT_EXCEEDED in result.codes


def test_a_short_position_is_limited_by_absolute_size(gate_factory, order):
    gate = gate_factory(book({INSTRUMENT: -9.5}, {INSTRUMENT: 100.0}))

    result = gate.evaluate(replace(order, side="sell", limit_price=100.0))

    assert result.denied
    assert codes.POSITION_LIMIT_EXCEEDED in result.codes


def test_gross_exposure_limit_is_enforced_across_instruments(gate_factory, order):
    """The order's own instrument is inside every limit; the pod's other book
    is what breaches gross. A per-order-only check would let this through."""
    gate = gate_factory(
        book({INSTRUMENT: 1.0, "ETH-USD-PERP": 9.0}, {INSTRUMENT: 50000.0, "ETH-USD-PERP": 50000.0})
    )

    result = gate.evaluate(order)

    assert result.denied
    assert codes.GROSS_LIMIT_EXCEEDED in result.codes


def test_net_exposure_limit_is_enforced(mandate_path, gate, order):
    payload = copy.deepcopy(VALID_MANDATE)
    payload["max_net_notional"] = 60000.0
    write_yaml(mandate_path, payload)

    result = gate.evaluate(order)

    assert result.denied
    assert codes.NET_LIMIT_EXCEEDED in result.codes


def test_a_hedged_book_can_be_within_net_while_near_gross(gate_factory, order):
    """Net nets, gross does not — pinned so the two are never conflated."""
    gate = gate_factory(
        book({INSTRUMENT: 1.0, "ETH-USD-PERP": -1.0}, {INSTRUMENT: 50000.0, "ETH-USD-PERP": 50000.0})
    )

    result = gate.evaluate(order)

    assert result.allowed is True, result.reason


def test_daily_loss_cap_halts_the_pod(gate_factory, order):
    """Boundary is inclusive: at exactly the cap the pod is already halted."""
    gate = gate_factory(book({INSTRUMENT: 1.0}, {INSTRUMENT: 50000.0}, realized_pnl_today=-5000.0))

    result = gate.evaluate(order)

    assert result.denied
    assert codes.DAILY_LOSS_LIMIT_REACHED in result.codes


def test_the_tighter_of_mandate_and_risk_limits_binds(mandate_path, risk_path, gate, order):
    """Neither file can be edited to widen the other. Here the account-wide
    risk file is the tighter one, and it is what denies."""
    payload = copy.deepcopy(VALID_MANDATE)
    payload["max_order_notional"] = 500000.0
    payload["max_gross_notional"] = 900000.0
    payload["max_net_notional"] = 900000.0
    write_yaml(mandate_path, payload)
    write_yaml(
        risk_path,
        {
            "max_order_notional": 1000.0,
            "max_position_notional": 400000.0,
            "max_gross_notional": 600000.0,
            "max_net_notional": 400000.0,
            "max_daily_loss": 20000.0,
            "max_snapshot_age_seconds": 30.0,
        },
    )

    result = gate.evaluate(order)

    assert result.denied
    assert codes.ORDER_NOTIONAL_EXCEEDED in result.codes
    assert "risk limits" in result.reason


def test_per_name_notional_limit_from_the_risk_file_is_enforced(risk_path, gate, order):
    write_yaml(
        risk_path,
        {
            "max_order_notional": 150000.0,
            "max_position_notional": 60000.0,
            "max_gross_notional": 600000.0,
            "max_net_notional": 400000.0,
            "max_daily_loss": 20000.0,
            "max_snapshot_age_seconds": 30.0,
        },
    )

    result = gate.evaluate(order)

    assert result.denied
    assert codes.POSITION_NOTIONAL_EXCEEDED in result.codes


# ------------------------------------------------------------ staleness kill


def test_a_stale_snapshot_denies(gate, order, frozen_clock):
    frozen_clock.advance(31)

    result = gate.evaluate(order)

    assert result.denied
    assert codes.POSITION_DATA_STALE in result.codes


def test_a_snapshot_from_the_future_denies(gate, order, frozen_clock):
    """We cannot tell whose clock is wrong, so we decline to use the snapshot."""
    frozen_clock.advance(-60)

    result = gate.evaluate(order)

    assert result.denied
    assert codes.POSITION_DATA_STALE in result.codes


def test_a_naive_timestamp_denies(gate_factory, order):
    gate = gate_factory(book(as_of=NOW.replace(tzinfo=None)))

    result = gate.evaluate(order)

    assert result.denied
    assert codes.POSITION_DATA_STALE in result.codes


def test_a_snapshot_for_the_wrong_pod_denies(gate_factory, order):
    gate = gate_factory(book(pod_id="a-different-pod"))

    result = gate.evaluate(order)

    assert result.denied
    assert codes.POSITION_SOURCE_UNAVAILABLE in result.codes


def test_timezone_offsets_are_handled(gate_factory, order):
    """An offset-aware timestamp in another zone is the same instant, not stale."""
    gate = gate_factory(
        book({INSTRUMENT: 1.0}, {INSTRUMENT: 50000.0}, as_of=NOW.astimezone(timezone(timedelta(hours=9))))
    )

    assert gate.evaluate(order).allowed is True
