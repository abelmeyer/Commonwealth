"""The allocation pipeline end to end (SPEC §11).

The stage ORDER is the thing being pinned here, because it is the part of the
design that is easy to get wrong in a way no individual module's tests would
catch. In particular:

    stages 2 and 3 renormalise (they are relative — who gets more of the book)
    stage 4 does NOT                (it is absolute — how much book there is)

so ``sum(weights) + cash_weight == 1``. If the ladder were renormalised, a pod
hitting −8% would make every surviving pod *larger* and leave total portfolio
risk unchanged — the exact opposite of what the rule is for. That invariant is
asserted from several directions below.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from allocator import (
    METHOD_RISK_PARITY,
    AllocationPolicy,
    HysteresisPolicy,
    LadderRung,
    NotLiveEvidenceError,
    PolicyError,
    RegimeObservation,
    RegimeTiltTable,
    ScalingPolicy,
    allocate,
    ledoit_wolf_covariance,
    relative_risk_contributions,
    risk_parity_weights,
    scenarios_from_live,
)
from tests.allocator.conftest import deterministic_returns, track

EPOCH = dt.date(2026, 1, 1)


def pods(specs, length=150):
    """Build live tracks from (pod_id, mean, vol, phase) specs."""
    return [
        track(deterministic_returns(length, mean, vol, phase=phase), pod=pod_id)
        for pod_id, mean, vol, phase in specs
    ]


HEALTHY = [
    ("pod-a", 0.0006, 0.004, 0.0),
    ("pod-b", 0.0004, 0.008, 1.0),
    ("pod-c", 0.0005, 0.012, 2.0),
]


# --------------------------------------------------------------------------
# The conservation invariant
# --------------------------------------------------------------------------


def test_weights_plus_cash_sum_to_one():
    result = allocate(pods(HEALTHY))
    assert result.total_allocated + result.cash_weight == pytest.approx(1.0, abs=1e-12)


def test_conservation_holds_across_many_random_books():
    rng = np.random.default_rng(5)
    for trial in range(40):
        n = int(rng.integers(1, 6))
        specs = [
            (f"pod-{i}", float(rng.normal(0.0, 0.001)), float(rng.uniform(0.003, 0.02)), float(i))
            for i in range(n)
        ]
        result = allocate(pods(specs, length=120))
        assert result.total_allocated + result.cash_weight == pytest.approx(1.0, abs=1e-12)
        assert all(w >= 0.0 for w in result.weights.values())
        assert result.cash_weight >= -1e-12


def test_weights_are_long_only_and_non_negative():
    result = allocate(pods(HEALTHY))
    assert all(w >= 0.0 for w in result.weights.values())


# --------------------------------------------------------------------------
# Stage 1: the baseline really is risk parity
# --------------------------------------------------------------------------


def test_baseline_stage_equals_risk_parity_on_the_shrunk_covariance():
    records = pods(HEALTHY)
    result = allocate(records, policy=AllocationPolicy(scaling=ScalingPolicy.neutral()))

    scenarios = scenarios_from_live(records)
    sigma, shrinkage = ledoit_wolf_covariance(scenarios)
    expected = risk_parity_weights(sigma)

    baseline = result.stages[0]
    assert baseline.name == "baseline"
    np.testing.assert_allclose(
        [baseline.weights[pod] for pod in result.pod_ids], expected, atol=1e-12
    )
    assert result.shrinkage == pytest.approx(shrinkage, rel=1e-12)


def test_baseline_equalises_risk_contributions():
    records = pods(HEALTHY)
    result = allocate(records, policy=AllocationPolicy(scaling=ScalingPolicy.neutral()))

    sigma, _ = ledoit_wolf_covariance(scenarios_from_live(records))
    baseline = np.array([result.stages[0].weights[pod] for pod in result.pod_ids])

    np.testing.assert_allclose(
        relative_risk_contributions(sigma, baseline), np.full(len(baseline), 1 / 3), atol=1e-9
    )


def test_a_static_baseline_policy_leaves_the_baseline_untouched():
    """Every overlay off -> final weights are exactly the risk-parity baseline."""
    records = pods(HEALTHY)
    result = allocate(records, policy=AllocationPolicy.static_baseline())

    np.testing.assert_allclose(
        [result.weights[pod] for pod in result.pod_ids],
        [result.stages[0].weights[pod] for pod in result.pod_ids],
        atol=1e-12,
    )
    assert result.cash_weight == 0.0
    assert set(result.rungs.values()) == {LadderRung.FULL}


# --------------------------------------------------------------------------
# Stage ordering
# --------------------------------------------------------------------------


def test_stages_are_recorded_in_the_documented_order():
    result = allocate(pods(HEALTHY))
    assert [s.name for s in result.stages] == [
        "baseline",
        "live_performance",
        "regime_tilt",
        "drawdown_ladder",
    ]


def test_relative_stages_each_renormalise_to_one():
    result = allocate(pods(HEALTHY))
    for stage in result.stages[:3]:
        assert stage.total() == pytest.approx(1.0, abs=1e-12), stage.name


def test_the_ladder_stage_is_the_only_one_that_may_lose_weight():
    records = pods(
        [
            ("pod-a", 0.0006, 0.004, 0.0),
            ("pod-sinking", -0.002, 0.006, 1.0),
        ],
        length=120,
    )
    result = allocate(records)

    assert result.stages[2].total() == pytest.approx(1.0, abs=1e-12)
    assert result.stages[3].total() < 1.0
    assert result.stages[3].total() == pytest.approx(result.total_allocated, abs=1e-12)


def test_benched_capital_is_not_redistributed_to_survivors():
    """The load-bearing assertion of the whole pipeline.

    A healthy pod's weight must be identical whether or not its neighbour is
    benched — the benched capital goes to cash, not to it.
    """
    healthy = track(deterministic_returns(150, 0.0006, 0.004), pod="pod-a")
    neighbour_ok = track(deterministic_returns(150, 0.0006, 0.004, phase=1.0), pod="pod-b")
    neighbour_sunk = track(
        deterministic_returns(75, 0.0006, 0.004, phase=1.0)
        + [-0.02] * 5
        + deterministic_returns(70, 0.0006, 0.004, phase=1.0),
        pod="pod-b",
    )

    # Neutral scaling so the only difference between the two runs is the ladder.
    policy = AllocationPolicy(scaling=ScalingPolicy.neutral())
    with_healthy = allocate([healthy, neighbour_ok], policy=policy)
    with_sunk = allocate([healthy, neighbour_sunk], policy=policy)

    # Asserted, not skipped on: a conditional skip here would let the fixture
    # drift until the test silently stopped exercising the ladder at all.
    assert with_healthy.rungs["pod-b"] is LadderRung.FULL
    assert with_sunk.rungs["pod-b"] is LadderRung.HALVED
    assert neighbour_sunk.current_drawdown() == pytest.approx(-0.0570235, abs=1e-6)

    pre_ladder_healthy = with_sunk.stages[2].weights["pod-a"]
    assert with_sunk.weights["pod-a"] == pytest.approx(pre_ladder_healthy, abs=1e-12), (
        "the healthy pod absorbed capital released by the ladder"
    )
    assert with_sunk.cash_weight > 0.0


# --------------------------------------------------------------------------
# Stage 2: live-performance scaling moves weight in the right direction
# --------------------------------------------------------------------------


def test_scaling_tilts_toward_the_better_live_sharpe():
    records = pods(
        [
            ("pod-strong", 0.0020, 0.004, 0.0),
            ("pod-weak", 0.0001, 0.004, 1.0),
        ],
        length=150,
    )
    policy = AllocationPolicy(scaling=ScalingPolicy(min_observations=60))
    result = allocate(records, policy=policy)

    baseline = result.stages[0].weights
    scaled = result.stages[1].weights

    assert scaled["pod-strong"] > baseline["pod-strong"]
    assert scaled["pod-weak"] < baseline["pod-weak"]


def test_neutral_scaling_leaves_the_baseline_unchanged():
    records = pods(HEALTHY)
    result = allocate(records, policy=AllocationPolicy(scaling=ScalingPolicy.neutral()))
    for pod in result.pod_ids:
        assert result.stages[1].weights[pod] == pytest.approx(
            result.stages[0].weights[pod], abs=1e-12
        )


def test_scaling_reasons_are_attached_for_every_pod():
    result = allocate(pods(HEALTHY))
    assert {s.pod_id for s in result.performance_scales} == set(result.pod_ids)
    assert all(s.reason for s in result.performance_scales)


# --------------------------------------------------------------------------
# Stage 3: regime tilts
# --------------------------------------------------------------------------


def test_the_default_regime_tilt_is_a_no_op():
    """Interface-only until the Observatory lands."""
    result = allocate(pods(HEALTHY))
    for pod in result.pod_ids:
        assert result.stages[2].weights[pod] == pytest.approx(
            result.stages[1].weights[pod], abs=1e-12
        )
    assert result.regime_decision.rotated is False


def test_a_preregistered_tilt_applies_once_hysteresis_is_satisfied():
    records = pods(HEALTHY)
    table = RegimeTiltTable(
        preregistration_ref="RULES.md amendment 2026-09-01",
        tilts={"stress": {"pod-a": 0.5}},
    )
    regime_history = [
        RegimeObservation(EPOCH + dt.timedelta(days=i), "stress", 1.0) for i in range(10)
    ]
    policy = AllocationPolicy(tilt_table=table, scaling=ScalingPolicy.neutral())

    result = allocate(records, policy=policy, regime_history=regime_history)

    assert result.regime_decision.rotated is True
    assert result.regime_decision.effective_regime == "stress"
    # pod-a halved relative to the others, then everything renormalised to 1.
    ratio_before = result.stages[1].weights["pod-a"] / result.stages[1].weights["pod-b"]
    ratio_after = result.stages[2].weights["pod-a"] / result.stages[2].weights["pod-b"]
    assert ratio_after == pytest.approx(0.5 * ratio_before, rel=1e-12)


def test_a_tilt_is_withheld_until_the_regime_has_persisted():
    records = pods(HEALTHY)
    table = RegimeTiltTable(
        preregistration_ref="RULES.md amendment 2026-09-01",
        tilts={"stress": {"pod-a": 0.5}},
    )
    regime_history = [
        RegimeObservation(EPOCH + dt.timedelta(days=i), "calm", 1.0) for i in range(10)
    ] + [RegimeObservation(EPOCH + dt.timedelta(days=10 + i), "stress", 1.0) for i in range(2)]
    policy = AllocationPolicy(
        tilt_table=table,
        scaling=ScalingPolicy.neutral(),
        hysteresis=HysteresisPolicy(persistence_days=5),
    )

    result = allocate(records, policy=policy, regime_history=regime_history, current_regime="calm")

    assert result.regime_decision.rotated is False
    for pod in result.pod_ids:
        assert result.stages[2].weights[pod] == pytest.approx(
            result.stages[1].weights[pod], abs=1e-12
        )


# --------------------------------------------------------------------------
# Stage 4: the ladder, through the pipeline
# --------------------------------------------------------------------------


def test_a_drawn_down_pod_is_laddered_in_the_final_weights():
    records = [
        track(deterministic_returns(120, 0.0006, 0.004), pod="pod-ok"),
        track(deterministic_returns(60, 0.0006, 0.004, phase=1.0) + [-0.03] * 4, pod="pod-hurt"),
    ]
    result = allocate(records, policy=AllocationPolicy(scaling=ScalingPolicy.neutral()))

    assert result.rungs["pod-hurt"] in (LadderRung.HALVED, LadderRung.BENCHED)
    assert result.rungs["pod-ok"] is LadderRung.FULL
    assert result.cash_weight > 0.0
    expected = result.stages[2].weights["pod-hurt"] * (
        0.5 if result.rungs["pod-hurt"] is LadderRung.HALVED else 0.0
    )
    assert result.weights["pod-hurt"] == pytest.approx(expected, abs=1e-12)


def test_every_pod_benched_leaves_the_book_in_cash():
    records = [
        track(deterministic_returns(40, -0.004, 0.003), pod="pod-a"),
        track(deterministic_returns(40, -0.005, 0.003, phase=1.0), pod="pod-b"),
    ]
    result = allocate(records, policy=AllocationPolicy(scaling=ScalingPolicy.neutral()))

    assert result.benched == ("pod-a", "pod-b")
    assert result.total_allocated == pytest.approx(0.0, abs=1e-15)
    assert result.cash_weight == pytest.approx(1.0, abs=1e-12)


def test_disabling_the_ladder_leaves_no_cash():
    records = pods(HEALTHY)
    policy = AllocationPolicy(apply_ladder=False)
    result = allocate(records, policy=policy)
    assert result.cash_weight == 0.0
    assert result.total_allocated == pytest.approx(1.0, abs=1e-12)


# --------------------------------------------------------------------------
# Determinism, audit trail and refusals
# --------------------------------------------------------------------------


def test_allocation_is_deterministic():
    records = pods(HEALTHY)
    first = allocate(records)
    second = allocate(records)
    assert first.weights == second.weights
    assert first.cash_weight == second.cash_weight


def test_as_of_is_derived_from_the_data_not_a_clock():
    """A wall-clock default would make identical inputs produce different audit
    records on different days."""
    records = pods(HEALTHY)
    result = allocate(records)
    scenarios = scenarios_from_live(records)
    assert result.as_of == scenarios.known_ts[-1]


def test_a_backdated_as_of_is_refused_as_a_look_ahead():
    """Every statistic is computed from the records as given, so stamping the
    result with an earlier date would claim a decision made before the data it
    used existed — and would silently flatter any walk-forward study built on
    this function."""
    records = pods(HEALTHY)
    last = scenarios_from_live(records).known_ts[-1]

    with pytest.raises(PolicyError, match="look-ahead"):
        allocate(records, as_of=last - dt.timedelta(days=1))


def test_as_of_at_or_after_the_last_observation_is_accepted():
    records = pods(HEALTHY)
    last = scenarios_from_live(records).known_ts[-1]

    assert allocate(records, as_of=last).as_of == last
    later = last + dt.timedelta(days=3)
    assert allocate(records, as_of=later).as_of == later


def test_explain_reports_every_stage_and_pod():
    result = allocate(pods(HEALTHY))
    text = result.explain()
    for pod in result.pod_ids:
        assert pod in text
    for stage in ("baseline", "live_performance", "regime_tilt", "drawdown_ladder"):
        assert stage in text
    assert "cash" in text


def test_weight_vector_matches_the_weight_map():
    result = allocate(pods(HEALTHY))
    np.testing.assert_allclose(
        result.weight_vector(), [result.weights[p] for p in result.pod_ids], atol=0.0
    )


def test_single_pod_takes_the_whole_book_when_healthy():
    result = allocate(
        [track(deterministic_returns(120, 0.0006, 0.004), pod="only")],
        policy=AllocationPolicy(scaling=ScalingPolicy.neutral()),
    )
    assert result.weights["only"] == pytest.approx(1.0, abs=1e-12)
    assert result.cash_weight == pytest.approx(0.0, abs=1e-12)


def test_no_records_is_refused():
    with pytest.raises(NotLiveEvidenceError, match="at least one"):
        allocate([])


def test_a_non_policy_object_is_refused():
    with pytest.raises(PolicyError, match="AllocationPolicy"):
        allocate(pods(HEALTHY), policy={"method": METHOD_RISK_PARITY})


def test_an_unknown_method_is_refused_at_policy_construction():
    with pytest.raises(PolicyError, match="unknown method"):
        AllocationPolicy(method="magic")


def test_policy_is_immutable():
    policy = AllocationPolicy()
    with pytest.raises(AttributeError):
        policy.method = "mean_cvar"


def test_result_carries_the_policy_that_produced_it():
    policy = AllocationPolicy(scaling=ScalingPolicy(min_observations=42))
    result = allocate(pods(HEALTHY), policy=policy)
    assert result.policy is policy
    assert result.policy.scaling.min_observations == 42
