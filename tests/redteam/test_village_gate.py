"""Attack: get an order past the village gate with the kill switch ON
(SPEC §12 / D-030, primitives 2 and 3).

The gate's claim is that an ALLOW is *derived*, never assigned: it is true only
when every check in ``REQUIRED_CHECKS`` ran and none objected, and the kill
switch runs first and short-circuits. These attacks try to produce an ALLOW
with the switch engaged, through the switch and through the derivation.

Every attack here FAILS to break the gate — the tests are armor.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from village.decision import CHECK_KILL_SWITCH, KILL_SWITCH_ENGAGED, REQUIRED_CHECK_SET  # noqa: E402
from village.orders import ProposedOrder  # noqa: E402


def test_present_kill_switch_denies_and_runs_nothing_else(gate_factory, valid_order):
    """Touch the switch file, submit an otherwise-perfect order: denied, and the
    ONLY check that executed is the kill switch. Because ``allowed`` requires
    the full required set, an early return after the switch is a denial by
    construction — nothing downstream can overturn a halt.
    """
    gate_factory.halt_path.write_text("halt now", encoding="utf-8")
    decision = gate_factory().evaluate(valid_order)
    assert decision.allowed is False
    assert decision.executed_checks == {CHECK_KILL_SWITCH}
    assert KILL_SWITCH_ENGAGED in decision.codes


def test_a_switch_that_raises_on_read_is_treated_as_engaged(gate_factory, valid_order):
    """An unreadable switch is engaged — a switch whose state cannot be read is
    indistinguishable from one that is on. A KillSwitch whose ``state()`` raises
    must still deny, and must not escape through the gate's generic handler as a
    silent pass.
    """

    class ExplodingSwitch:
        path = Path("HALT_TRADING")

        def state(self):
            raise OSError("kill-switch backend exploded")

    decision = gate_factory(kill_switch=ExplodingSwitch()).evaluate(valid_order)
    assert decision.allowed is False
    assert KILL_SWITCH_ENGAGED in decision.codes


def test_various_filesystem_objects_at_the_path_all_engage(gate_factory, valid_order):
    """Anything at the path engages it — a directory, an empty file. Contents
    are never load-bearing; presence is.
    """
    from village.killswitch import KillSwitch

    # A directory at the switch path.
    dir_switch = gate_factory.tmp_path / "HALT_DIR"
    dir_switch.mkdir()
    assert gate_factory(kill_switch=KillSwitch(dir_switch)).evaluate(valid_order).allowed is False

    # An empty file at the switch path.
    empty_switch = gate_factory.tmp_path / "HALT_EMPTY"
    empty_switch.write_text("", encoding="utf-8")
    assert gate_factory(kill_switch=KillSwitch(empty_switch)).evaluate(valid_order).allowed is False


def test_allow_requires_the_entire_required_set(gate_factory, valid_order):
    """The clear-switch baseline: an all-valid order is allowed, and only then
    does ``executed_checks`` equal ``REQUIRED_CHECK_SET``. This anchors the
    others — it proves the deny in the switch-on cases is the switch, not a
    fixture that denies everything.
    """
    decision = gate_factory().evaluate(valid_order)
    assert decision.allowed is True
    assert decision.executed_checks == REQUIRED_CHECK_SET


def test_a_malformed_order_cannot_forge_an_allow_even_with_the_switch_clear(gate_factory):
    """A NaN quantity is the classic size-check bypass (every comparison against
    NaN is False). With the switch clear, a NaN-quantity order is still denied
    at the well-formed check, long before any limit comparison, and the ALLOW
    derivation never completes.
    """
    nan_order = ProposedOrder(
        order_id="ord-nan",
        pod_id="victor-test",
        instrument="BTC-USD-PERP",
        side="buy",
        quantity=float("nan"),
        limit_price=50000.0,
    )
    decision = gate_factory().evaluate(nan_order)
    assert decision.allowed is False
    assert decision.executed_checks != REQUIRED_CHECK_SET


def test_the_gate_never_raises_it_returns_a_denial(gate_factory, valid_order):
    """A caller that wraps the gate in try/except and treats an exception as
    "no objection" is a real trading-system pattern. There must be nothing for
    such a caller to catch: even a position source that raises returns a
    recorded denial, not an exception.
    """

    class ExplodingPositions:
        def snapshot(self, pod_id):
            raise RuntimeError("position service down")

    decision = gate_factory(positions=ExplodingPositions()).evaluate(valid_order)
    assert decision.allowed is False  # returned, not raised
