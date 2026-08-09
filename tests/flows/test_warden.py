"""The Warden loop (SPEC §9, §7): all predicates must hold, not any; a crash
mid-sweep must never leave a tribute half-transitioned.
"""
from __future__ import annotations

import pytest

from flows.warden import WardenSweepError, run_once, sweep_once
from tests.flows.fakes import (
    FakeAlerter,
    FakePredicateChecker,
    FakeRegistry,
    FakeReviver,
    FakeTribute,
    RaisingPredicateChecker,
    fixed_clock,
)

PREDICATES_TWO = [
    {"metric": "maker_fee_tier", "op": "<=", "value": 0.0},
    {"metric": "median_spread_bps_30d", "op": "<", "value": 4.0},
]


def test_all_predicates_holding_revives_and_alerts():
    registry = FakeRegistry([FakeTribute("T-0001", PREDICATES_TWO)])
    checker = FakePredicateChecker(
        {("T-0001", "maker_fee_tier"): True, ("T-0001", "median_spread_bps_30d"): True}
    )
    reviver = FakeReviver(registry)
    alerter = FakeAlerter()

    result = sweep_once(registry, checker, reviver, alerter, clock=fixed_clock())

    assert result.ok
    assert result.revived == ["T-0001"]
    assert registry.status_of("T-0001") == "in_arena"
    assert len(alerter.sent) == 1
    assert alerter.sent[0]["severity"] == "info"
    assert "T-0001" in alerter.sent[0]["message"]


def test_partially_satisfied_predicates_do_not_trigger_revival():
    """SPEC §7's worked example is explicit: ALL, not ANY."""
    registry = FakeRegistry([FakeTribute("T-0002", PREDICATES_TWO)])
    checker = FakePredicateChecker(
        {("T-0002", "maker_fee_tier"): True, ("T-0002", "median_spread_bps_30d"): False}
    )
    reviver = FakeReviver(registry)
    alerter = FakeAlerter()

    result = sweep_once(registry, checker, reviver, alerter, clock=fixed_clock())

    assert result.ok
    assert result.revived == []
    assert registry.status_of("T-0002") == "cryo"
    assert alerter.sent == []
    (outcome,) = result.outcomes
    assert outcome.predicates_checked == 2
    assert outcome.predicates_held == 1
    assert not outcome.revived


def test_zero_of_two_predicates_holding_does_not_revive():
    registry = FakeRegistry([FakeTribute("T-0003", PREDICATES_TWO)])
    checker = FakePredicateChecker(
        {("T-0003", "maker_fee_tier"): False, ("T-0003", "median_spread_bps_30d"): False}
    )
    result = sweep_once(registry, checker, FakeReviver(registry), FakeAlerter(), clock=fixed_clock())
    assert result.revived == []
    assert registry.status_of("T-0003") == "cryo"


def test_tribute_with_no_predicates_never_revives():
    registry = FakeRegistry([FakeTribute("T-0004", [])])
    result = sweep_once(registry, FakePredicateChecker({}), FakeReviver(registry), FakeAlerter())
    assert result.revived == []
    assert result.outcomes[0].predicates_checked == 0


def test_multiple_tributes_independently_evaluated():
    registry = FakeRegistry(
        [
            FakeTribute("T-0005", PREDICATES_TWO),  # all hold
            FakeTribute("T-0006", PREDICATES_TWO),  # partial
        ]
    )
    checker = FakePredicateChecker(
        {
            ("T-0005", "maker_fee_tier"): True,
            ("T-0005", "median_spread_bps_30d"): True,
            ("T-0006", "maker_fee_tier"): True,
            ("T-0006", "median_spread_bps_30d"): False,
        }
    )
    reviver = FakeReviver(registry)
    result = sweep_once(registry, checker, reviver, FakeAlerter(), clock=fixed_clock())

    assert result.revived == ["T-0005"]
    assert registry.status_of("T-0005") == "in_arena"
    assert registry.status_of("T-0006") == "cryo"


# -- crash mid-sweep leaves no tribute half-transitioned ----------------------

def test_revive_crash_leaves_that_tribute_untouched_and_others_unaffected():
    registry = FakeRegistry(
        [
            FakeTribute("T-A", PREDICATES_TWO),  # revives cleanly, first
            FakeTribute("T-B", PREDICATES_TWO),  # all predicates hold, but revive() crashes
            FakeTribute("T-C", PREDICATES_TWO),  # revives cleanly, after the crash
        ]
    )
    checker = FakePredicateChecker(
        {
            ("T-A", "maker_fee_tier"): True, ("T-A", "median_spread_bps_30d"): True,
            ("T-B", "maker_fee_tier"): True, ("T-B", "median_spread_bps_30d"): True,
            ("T-C", "maker_fee_tier"): True, ("T-C", "median_spread_bps_30d"): True,
        }
    )
    reviver = FakeReviver(registry, crash_for={"T-B"})
    alerter = FakeAlerter()

    result = sweep_once(registry, checker, reviver, alerter, clock=fixed_clock())

    assert not result.ok
    assert result.failed == ["T-B"]
    assert result.revived == ["T-A", "T-C"], "one tribute's crash must not stop the sweep"

    assert registry.status_of("T-A") == "in_arena"
    assert registry.status_of("T-C") == "in_arena"
    assert registry.status_of("T-B") == "cryo", "crashed revive must leave the tribute exactly as it was"

    alerted_ids = [a["title"] + a["message"] for a in alerter.sent]
    assert not any("T-B" in a for a in alerted_ids), "a crashed revive must never be alerted as a success"

    b_outcome = next(o for o in result.outcomes if o.tribute_id == "T-B")
    assert not b_outcome.revived
    assert b_outcome.error is not None


def test_run_once_raises_after_completing_the_whole_sweep():
    registry = FakeRegistry(
        [FakeTribute("T-A", PREDICATES_TWO), FakeTribute("T-B", PREDICATES_TWO)]
    )
    checker = FakePredicateChecker(
        {
            ("T-A", "maker_fee_tier"): True, ("T-A", "median_spread_bps_30d"): True,
            ("T-B", "maker_fee_tier"): True, ("T-B", "median_spread_bps_30d"): True,
        }
    )
    reviver = FakeReviver(registry, crash_for={"T-B"})

    with pytest.raises(WardenSweepError) as exc_info:
        run_once(registry, checker, reviver, FakeAlerter(), clock=fixed_clock())

    # T-A still got its chance and was revived before the exception surfaced.
    assert exc_info.value.result.revived == ["T-A"]
    assert exc_info.value.result.failed == ["T-B"]
    assert registry.status_of("T-A") == "in_arena"
    assert registry.status_of("T-B") == "cryo"


def test_predicate_evaluation_crash_also_leaves_tribute_untouched():
    """A crash fetching the metric (Observatory unreachable) is the same
    class of failure as a crash inside revive() — no revive() call is even
    attempted, and the tribute status must not move.
    """
    registry = FakeRegistry([FakeTribute("T-X", PREDICATES_TWO)])
    checker = RaisingPredicateChecker(raises_for={"T-X"})
    reviver = FakeReviver(registry)

    result = sweep_once(registry, checker, reviver, FakeAlerter(), clock=fixed_clock())

    assert not result.ok
    assert result.failed == ["T-X"]
    assert reviver.revived == []
    assert registry.status_of("T-X") == "cryo"


def test_sweep_is_idempotent_after_a_failed_run():
    """Re-running after a crash must be safe: the crashed tribute is still
    eligible (still cryo, predicates unchanged) and can revive cleanly next
    time — nothing about the failed attempt corrupted its state.
    """
    registry = FakeRegistry([FakeTribute("T-Y", PREDICATES_TWO)])
    checker = FakePredicateChecker(
        {("T-Y", "maker_fee_tier"): True, ("T-Y", "median_spread_bps_30d"): True}
    )
    crashing_reviver = FakeReviver(registry, crash_for={"T-Y"})
    first = sweep_once(registry, checker, crashing_reviver, FakeAlerter(), clock=fixed_clock())
    assert first.failed == ["T-Y"]
    assert registry.status_of("T-Y") == "cryo"

    healthy_reviver = FakeReviver(registry)
    second = sweep_once(registry, checker, healthy_reviver, FakeAlerter(), clock=fixed_clock())
    assert second.ok
    assert second.revived == ["T-Y"]
    assert registry.status_of("T-Y") == "in_arena"
