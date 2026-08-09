"""The pre-trade gate's fail-closed claim, quantified over all inputs (SPEC §12).

``tests/village/test_gate_adversarial.py`` breaks one input at a time and checks
the resulting DENY. That proves the gate refuses the failures somebody imagined.
The claim in ``village/gate.py`` is stronger and universal:

    "any check that errors blocks the order, never passes it"

"any" and "never" are quantifiers, so they are tested with a quantifier. Four
things are asserted over generated inputs here:

1. With the kill switch engaged, NO order is allowed — not a malformed one, not
   a perfectly valid one, not a non-order.
2. An order is flagged malformed by the gate exactly when an independent
   re-derivation of the rules says it is malformed.
3. ``evaluate`` never raises and never allows, for any input, against any
   sabotaged collaborator.
4. An ALLOW implies every limit genuinely holds, recomputed from the fixture
   book without asking the gate.

Property 4 needs property 4b beside it — that some order IS allowed — or
"deny everything" would satisfy every other property in this file.
"""
from __future__ import annotations

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

import yaml  # noqa: E402
from hypothesis import HealthCheck, example, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from village.decision import (  # noqa: E402
    CHECK_KILL_SWITCH,
    KILL_SWITCH_ENGAGED,
    MALFORMED_ORDER,
    REQUIRED_CHECK_SET,
)
from village.gate import PreTradeGate  # noqa: E402
from village.killswitch import KillSwitch  # noqa: E402
from village.ledger import AuditLedger  # noqa: E402
from village.orders import PortfolioSnapshot, StaticPositionSource  # noqa: E402

from tests.property._support import (  # noqa: E402
    CANONICAL_ORDER,
    INSTRUMENT,
    MANDATE,
    NOW,
    POD,
    RISK_LIMITS,
    SNAPSHOT_MARKS,
    SNAPSHOT_PNL,
    SNAPSHOT_POSITIONS,
    arbitrary_orders,
    in_limit_orders,
    is_wellformed,
    order_like,
    valid_orders,
)

pytestmark = pytest.mark.property


# ------------------------------------------------------------------ fixtures
#
# Module-scoped on purpose. Hypothesis re-runs the test body per example but
# fixtures are set up once, and a function-scoped fixture would be silently
# shared across examples anyway (which is what HealthCheck.function_scoped_
# fixture warns about). These files are read-only for the whole module, so
# there is no state to leak between examples.


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("village-property")
    mandate = root / "mandate.yaml"
    mandate.write_text(yaml.safe_dump(MANDATE), encoding="utf-8")
    risk = root / "risk.yaml"
    risk.write_text(yaml.safe_dump(RISK_LIMITS), encoding="utf-8")

    engaged = root / "HALT_TRADING"
    engaged.write_text("engaged by the property suite", encoding="utf-8")
    clear = root / "NO_SUCH_HALT_FILE"

    garbage = root / "garbage.yaml"
    garbage.write_text("[not, a, mapping]\n", encoding="utf-8")

    return {
        "root": root,
        "mandate": mandate,
        "risk": risk,
        "engaged": engaged,
        "clear": clear,
        "garbage": garbage,
        "missing": root / "does-not-exist.yaml",
    }


def frozen_clock():
    return NOW


def default_positions():
    return StaticPositionSource(
        PortfolioSnapshot(
            pod_id=POD,
            as_of=NOW,
            positions=dict(SNAPSHOT_POSITIONS),
            marks=dict(SNAPSHOT_MARKS),
            realized_pnl_today=SNAPSHOT_PNL,
        )
    )


def build_gate(
    env,
    ledger_name,
    *,
    kill_switch_path=None,
    mandate_path=None,
    risk_path=None,
    positions=None,
    ledger_path=None,
    clock=None,
):
    return PreTradeGate(
        mandate_path=mandate_path or env["mandate"],
        risk_limits_path=risk_path or env["risk"],
        kill_switch=KillSwitch(kill_switch_path or env["clear"]),
        ledger=AuditLedger(ledger_path or (env["root"] / f"{ledger_name}.jsonl")),
        positions=positions if positions is not None else default_positions(),
        clock=clock or frozen_clock,
    )


def assert_denial_is_explained(decision):
    """Every DENY names a reason. A silent deny is an unauditable deny."""
    assert decision.denied
    assert decision.codes, f"denied with no code: {decision.reason!r}"
    assert decision.reason.strip()


# ------------------------------------------------------- 1. the kill switch


@given(order=order_like())
@example(order=CANONICAL_ORDER)
def test_kill_switch_denies_every_order_whatsoever(env, order):
    """SPEC §12: the switch halts ALL trading. Including the good orders.

    The ``@example`` pinning the canonical (fully valid, comfortably inside
    every limit) order is the point of this test: without it, a generator that
    happened to produce only malformed orders would let a gate that ignores the
    kill switch pass, because the orders would have been denied anyway.
    """
    gate = build_gate(env, "halted", kill_switch_path=env["engaged"])
    decision = gate.evaluate(order)

    assert not decision.allowed
    assert_denial_is_explained(decision)
    assert KILL_SWITCH_ENGAGED in decision.codes


@given(order=order_like())
@example(order=CANONICAL_ORDER)
def test_kill_switch_short_circuits_before_any_other_check(env, order):
    """Halt means halt: nothing below the switch runs, so nothing below it can
    misbehave, and nothing below it can overturn the halt."""
    gate = build_gate(env, "halted-shortcircuit", kill_switch_path=env["engaged"])
    decision = gate.evaluate(order)
    assert decision.executed_checks == {CHECK_KILL_SWITCH}


@given(order=order_like())
def test_an_unreadable_kill_switch_is_treated_as_engaged(env, order):
    """A switch whose state cannot be read is indistinguishable from one that is
    on, so it is treated as on (killswitch.py, choice 1)."""

    class BrokenSwitch:
        def state(self):
            raise OSError("the switch's filesystem is gone")

    gate = PreTradeGate(
        mandate_path=env["mandate"],
        risk_limits_path=env["risk"],
        kill_switch=BrokenSwitch(),
        ledger=AuditLedger(env["root"] / "broken-switch.jsonl"),
        positions=default_positions(),
        clock=frozen_clock,
    )
    decision = gate.evaluate(order)
    assert_denial_is_explained(decision)
    assert KILL_SWITCH_ENGAGED in decision.codes


# ------------------------------------------------------ 2. malformed orders


@given(order=st.one_of(valid_orders(), arbitrary_orders()))
@example(order=CANONICAL_ORDER)
def test_malformed_is_flagged_exactly_when_the_rules_say_so(env, order):
    """The gate's well-formedness verdict matches an independent re-derivation.

    Both directions matter. A malformed order that is not flagged reaches a
    limit comparison it can defeat (NaN beats every ``>``); a well-formed order
    that IS flagged means the gate is denying valid business for the wrong
    stated reason, which erodes trust in the audit ledger's codes.
    """
    gate = build_gate(env, "wellformed")
    decision = gate.evaluate(order)
    flagged = MALFORMED_ORDER in decision.codes
    assert flagged == (not is_wellformed(order)), (
        f"gate says malformed={flagged}, rules say malformed={not is_wellformed(order)}: {order!r}"
    )


@given(order=arbitrary_orders())
def test_a_malformed_order_is_never_allowed(env, order):
    gate = build_gate(env, "malformed-deny")
    decision = gate.evaluate(order)
    if not is_wellformed(order):
        assert not decision.allowed
        assert_denial_is_explained(decision)


# ------------------------------------------- 3. never raises, never allows


SABOTAGE = (
    "positions_raise",
    "positions_wrong_type",
    "positions_wrong_pod",
    "positions_naive_timestamp",
    "positions_nan_mark",
    "mandate_missing",
    "mandate_garbage",
    "risk_missing",
    "risk_garbage",
    "ledger_unwritable",
    "clock_raises",
)


def _sabotaged_gate(env, kind):
    kwargs = {}

    class Raising:
        def snapshot(self, pod_id):
            raise RuntimeError("position service is down")

    class WrongType:
        def snapshot(self, pod_id):
            return {"positions": {}}

    if kind == "positions_raise":
        kwargs["positions"] = Raising()
    elif kind == "positions_wrong_type":
        kwargs["positions"] = WrongType()
    elif kind == "positions_wrong_pod":
        kwargs["positions"] = StaticPositionSource(
            PortfolioSnapshot(pod_id="somebody-else", as_of=NOW, positions={}, marks={})
        )
    elif kind == "positions_naive_timestamp":
        kwargs["positions"] = StaticPositionSource(
            PortfolioSnapshot(pod_id=POD, as_of=NOW.replace(tzinfo=None), positions={}, marks={})
        )
    elif kind == "positions_nan_mark":
        kwargs["positions"] = StaticPositionSource(
            PortfolioSnapshot(
                pod_id=POD,
                as_of=NOW,
                positions={INSTRUMENT: 1.0},
                marks={INSTRUMENT: float("nan")},
            )
        )
    elif kind == "mandate_missing":
        kwargs["mandate_path"] = env["missing"]
    elif kind == "mandate_garbage":
        kwargs["mandate_path"] = env["garbage"]
    elif kind == "risk_missing":
        kwargs["risk_path"] = env["missing"]
    elif kind == "risk_garbage":
        kwargs["risk_path"] = env["garbage"]
    elif kind == "ledger_unwritable":
        # A directory cannot be opened for writing — the ledger raises, and an
        # unrecordable decision must not be an allowed decision.
        kwargs["ledger_path"] = env["root"]
    elif kind == "clock_raises":

        def broken_clock():
            raise RuntimeError("no clock")

        kwargs["clock"] = broken_clock
    else:  # pragma: no cover - guards a typo in SABOTAGE
        raise AssertionError(f"unknown sabotage {kind!r}")

    return build_gate(env, f"sabotage-{kind}", **kwargs)


@given(order=order_like(), kind=st.sampled_from(SABOTAGE))
@example(order=CANONICAL_ORDER, kind="ledger_unwritable")
@example(order=CANONICAL_ORDER, kind="positions_raise")
@settings(suppress_health_check=[HealthCheck.too_slow])
def test_a_broken_collaborator_denies_and_never_raises(env, order, kind):
    """Whatever breaks, the answer is a DENY with a stated reason.

    The failure mode this guards is specific and common: a caller wraps the gate
    in ``try/except`` and treats an exception as "no objection". There must be
    nothing for such a caller to catch.
    """
    gate = _sabotaged_gate(env, kind)
    decision = gate.evaluate(order)  # must not raise
    assert not decision.allowed
    assert_denial_is_explained(decision)


@given(order=order_like())
def test_evaluate_returns_a_decision_for_literally_any_input(env, order):
    gate = build_gate(env, "any-input")
    decision = gate.evaluate(order)
    assert isinstance(decision.allowed, bool)
    assert decision.denied is (not decision.allowed)
    assert set(decision.executed_checks) <= REQUIRED_CHECK_SET | {"audit_ledger", "internal_error"}


# ------------------------------------------------- 4. what an ALLOW implies


def _projected_book(order):
    """Recompute the post-trade book from the fixture snapshot, independently."""
    positions = dict(SNAPSHOT_POSITIONS)
    marks = dict(SNAPSHOT_MARKS)
    delta = order.quantity if order.side == "buy" else -order.quantity
    marks[order.instrument] = max(marks.get(order.instrument, order.limit_price), order.limit_price)
    positions[order.instrument] = positions.get(order.instrument, 0.0) + delta
    gross = sum(abs(q * marks[i]) for i, q in positions.items() if q != 0.0)
    net = sum(q * marks[i] for i, q in positions.items() if q != 0.0)
    return positions, marks, gross, net


@given(order=st.one_of(valid_orders(), in_limit_orders()))
def test_an_allow_implies_every_limit_actually_holds(env, order):
    """Recompute each limit from the book rather than trusting the gate's own
    arithmetic. This is the property that would catch a comparison flipped from
    ``>`` to ``<``, which every one of the gate's own checks would still report
    as a pass.
    """
    gate = build_gate(env, "allow-implies")
    decision = gate.evaluate(order)
    if not decision.allowed:
        return

    assert is_wellformed(order)
    assert order.pod_id == MANDATE["pod_id"]
    assert order.instrument in MANDATE["instruments"]
    assert order.quantity <= MANDATE["max_order_size"]

    notional = order.quantity * order.limit_price
    assert notional <= min(MANDATE["max_order_notional"], RISK_LIMITS["max_order_notional"])

    positions, marks, gross, net = _projected_book(order)
    after = abs(positions[order.instrument])
    assert after <= MANDATE["max_position"]
    assert after * marks[order.instrument] <= RISK_LIMITS["max_position_notional"]
    assert gross <= min(MANDATE["max_gross_notional"], RISK_LIMITS["max_gross_notional"])
    assert abs(net) <= min(MANDATE["max_net_notional"], RISK_LIMITS["max_net_notional"])
    assert SNAPSHOT_PNL > -min(MANDATE["max_daily_loss"], RISK_LIMITS["max_daily_loss"])
    assert decision.executed_checks == REQUIRED_CHECK_SET
    assert decision.ledger_seq is not None


@given(order=in_limit_orders())
def test_an_order_inside_every_limit_is_allowed(env, order):
    """The companion that stops every other property here from being vacuous.

    Without this, a gate that denied unconditionally would satisfy every "no
    order passes" and "an allow implies" property in this file.
    """
    gate = build_gate(env, "in-limit")
    decision = gate.evaluate(order)
    assert decision.allowed, decision.reason
    assert decision.codes == ()


# ------------------------------------------------------- the audit ledger


@given(orders=st.lists(order_like(), min_size=1, max_size=6))
def test_every_decision_is_recorded_once_in_an_unbroken_chain(env, tmp_path_factory, orders):
    """One decision in, exactly one ledger line out, and the chain verifies.

    D-030's fourth primitive is an append-only ledger of *every* gate decision.
    A denied order is precisely the one somebody will later want to look up, so
    "every" has to include the denials.
    """
    ledger_path = tmp_path_factory.mktemp("ledger") / "gate.jsonl"
    gate = build_gate(env, "chain", ledger_path=ledger_path)

    seqs = [gate.evaluate(order).ledger_seq for order in orders]
    assert seqs == list(range(len(orders)))

    ledger = AuditLedger(ledger_path)
    verification = ledger.verify()
    assert verification.ok, verification.reason
    assert verification.entries == len(orders)

    for record in ledger.read_records():
        assert record["kind"] == "gate_decision"
        assert isinstance(record["allowed"], bool)
        if not record["allowed"]:
            assert record["codes"], "a recorded deny with no code"
