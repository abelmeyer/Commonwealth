"""The dynamic-vs-static series Mission Control's line consumes (SPEC §11, Track BB).

Three claims:

1. **The series is the walk-forward, faithfully.** Every row's equities are
   the compounded out-of-sample returns; the fields are the documented
   contract; the whole thing serialises to JSON without help.
2. **Equity is stamped where it became knowable.** ``known_ts`` is the date
   the row's return settled — strictly after the decision date — because a
   chart is as capable of look-ahead as a backtest is.
3. **The regime overlay reaches the dynamic arm honestly.** Regime
   observations are truncated to each decision date (no future labels), the
   rotation state carries across the walk exactly as a live deployment would
   carry it, and the static arm never sees a regime at all.
"""
from __future__ import annotations

import datetime as _dt
import json

import pytest

from allocator import (
    REGIME_RISK_ON_LOW_VOL,
    REGIME_STRESS_DELEVERAGING,
    AllocationPolicy,
    PolicyError,
    RegimeObservation,
    ScalingPolicy,
    compare_dynamic_vs_static,
    rules_rotation_table,
    walk_forward_weights,
)
from tests.allocator.conftest import EPOCH, deterministic_returns, track

FAMILIES = {"pod-carry": "carry", "pod-momo": "momentum"}


def two_pods(length=120):
    return [
        track(deterministic_returns(length, 0.0006, 0.004, phase=0.0), pod="pod-carry"),
        track(deterministic_returns(length, 0.0004, 0.008, phase=1.0), pod="pod-momo"),
    ]


def rotation_policy():
    return AllocationPolicy(rotation_table=rules_rotation_table(), pod_families=FAMILIES)


def stress_history(onset_day, length, start=EPOCH):
    """risk-on until ``onset_day``, stress thereafter."""
    labels = [
        REGIME_STRESS_DELEVERAGING if i >= onset_day else REGIME_RISK_ON_LOW_VOL
        for i in range(length)
    ]
    return [
        RegimeObservation(start + _dt.timedelta(days=i), label)
        for i, label in enumerate(labels)
    ]


SERIES_FIELDS = (
    "known_ts",
    "decision_ts",
    "dynamic_return",
    "static_return",
    "dynamic_equity",
    "static_equity",
    "dynamic_minus_static",
)


# --------------------------------------------------------------------------
# 1. The series is the walk-forward, faithfully
# --------------------------------------------------------------------------


def test_series_carries_exactly_the_documented_fields():
    comparison = compare_dynamic_vs_static(two_pods(), min_history=60)
    rows = comparison.series()
    assert len(rows) == len(comparison.dynamic.dates) > 0
    for row in rows:
        assert tuple(row) == SERIES_FIELDS


def test_series_equities_are_the_compounded_walk_forward_returns():
    comparison = compare_dynamic_vs_static(two_pods(), min_history=60)
    rows = comparison.series()
    dynamic_equity = 1.0
    static_equity = 1.0
    for i, row in enumerate(rows):
        dynamic_equity *= 1.0 + comparison.dynamic.returns[i]
        static_equity *= 1.0 + comparison.static.returns[i]
        assert row["dynamic_equity"] == pytest.approx(dynamic_equity, rel=1e-12)
        assert row["static_equity"] == pytest.approx(static_equity, rel=1e-12)
        assert row["dynamic_minus_static"] == pytest.approx(
            dynamic_equity - static_equity, abs=1e-12
        )


def test_series_is_json_serialisable_as_is():
    rows = compare_dynamic_vs_static(two_pods(), min_history=60).series()
    round_tripped = json.loads(json.dumps(rows))
    assert len(round_tripped) == len(rows)
    assert round_tripped[0]["known_ts"] == rows[0]["known_ts"]


# --------------------------------------------------------------------------
# 2. Equity is stamped where it became knowable
# --------------------------------------------------------------------------


def test_every_row_settles_strictly_after_its_decision():
    rows = compare_dynamic_vs_static(two_pods(), min_history=60).series()
    for row in rows:
        assert row["known_ts"] > row["decision_ts"], (
            "an equity point plotted at or before its decision date is a chart "
            "with look-ahead"
        )
    settled = [row["known_ts"] for row in rows]
    assert settled == sorted(settled)


def test_settlement_is_the_next_joint_observation_date():
    comparison = compare_dynamic_vs_static(two_pods(), min_history=60)
    rows = comparison.series()
    # Daily tracks: each decision settles exactly one day later.
    for row in rows:
        decision = _dt.date.fromisoformat(row["decision_ts"])
        settled = _dt.date.fromisoformat(row["known_ts"])
        assert (settled - decision).days == 1


# --------------------------------------------------------------------------
# 3. The regime overlay reaches the dynamic arm honestly
# --------------------------------------------------------------------------


def test_future_regime_observations_cannot_reach_an_earlier_decision():
    """Weights on dates before the stress onset must be byte-identical to a
    run with no regime history at all: the truncation is the same one the
    live records get."""
    records = two_pods()
    policy = rotation_policy()
    history = stress_history(onset_day=90, length=120)

    blind_dates, blind_weights, _ = walk_forward_weights(records, policy, min_history=60)
    aware_dates, aware_weights, _ = walk_forward_weights(
        records, policy, min_history=60, regime_history=history
    )
    assert blind_dates == aware_dates
    onset = EPOCH + _dt.timedelta(days=90)
    checked = 0
    for date, blind, aware in zip(blind_dates, blind_weights, aware_weights):
        if date < onset:
            assert aware == blind
            checked += 1
    assert checked > 0, "the pre-onset window must be non-empty for this test to bite"


def test_a_sustained_stress_regime_de_grosses_the_dynamic_arm_mid_walk():
    records = two_pods()
    policy = rotation_policy()
    history = stress_history(onset_day=90, length=120)

    dates, weights, _ = walk_forward_weights(
        records, policy, min_history=60, regime_history=history
    )
    qualification = EPOCH + _dt.timedelta(days=90 + 4)  # 5th consecutive stress day
    before = [sum(w.values()) for d, w in zip(dates, weights) if d < qualification]
    after = [sum(w.values()) for d, w in zip(dates, weights) if d >= qualification]
    assert before and after, "the walk must straddle the rotation for this test to bite"
    for total in before:
        assert total == pytest.approx(1.0, abs=1e-9)
    for total in after:
        assert total == pytest.approx(0.60, abs=1e-9)


def test_rotation_state_carries_through_a_post_rotation_flicker():
    """After rotating to stress, a 3-day flicker back to risk-on (below the
    5-day persistence floor) must leave the walk positioned for stress — the
    carried state is what makes the walk a simulation of a live deployment
    rather than 60 independent decisions."""
    records = two_pods()
    policy = rotation_policy()
    start = EPOCH
    labels = (
        [REGIME_RISK_ON_LOW_VOL] * 90
        + [REGIME_STRESS_DELEVERAGING] * 10
        + [REGIME_RISK_ON_LOW_VOL] * 3
        + [REGIME_STRESS_DELEVERAGING] * 17
    )
    history = [
        RegimeObservation(start + _dt.timedelta(days=i), label)
        for i, label in enumerate(labels)
    ]
    dates, weights, _ = walk_forward_weights(
        records, policy, min_history=60, regime_history=history
    )
    flicker = [
        sum(w.values())
        for d, w in zip(dates, weights)
        if EPOCH + _dt.timedelta(days=100) <= d < EPOCH + _dt.timedelta(days=103)
    ]
    assert flicker, "the flicker window must intersect the walk for this test to bite"
    for total in flicker:
        assert total == pytest.approx(0.60, abs=1e-9), (
            "the flicker un-rotated the walk; hysteresis state is not being carried"
        )


def test_the_static_arm_never_sees_a_regime():
    """Identical static line with and without a regime history: the benchmark
    is regime-blind by construction."""
    records = two_pods()
    history = stress_history(onset_day=70, length=120)
    with_regimes = compare_dynamic_vs_static(
        records, dynamic_policy=rotation_policy(), min_history=60, regime_history=history
    )
    without = compare_dynamic_vs_static(
        records, dynamic_policy=rotation_policy(), min_history=60
    )
    assert with_regimes.static.returns == pytest.approx(without.static.returns, abs=0.0)


def test_the_dynamic_arm_actually_differs_once_the_regime_bites():
    """The overlay must be measurable in the line itself — otherwise the
    Mission Control chart is two copies of one curve and the counterfactual
    measures nothing."""
    records = two_pods()
    history = stress_history(onset_day=90, length=120)
    comparison = compare_dynamic_vs_static(
        records, dynamic_policy=rotation_policy(), min_history=60, regime_history=history
    )
    gaps = [abs(row["dynamic_return"] - row["static_return"]) for row in comparison.series()]
    assert max(gaps) > 0.0


def test_regime_history_rejects_lookalike_observations():
    class Lookalike:
        as_of = EPOCH
        label = REGIME_STRESS_DELEVERAGING
        confidence = 1.0

    with pytest.raises(PolicyError, match="RegimeObservation"):
        walk_forward_weights(
            two_pods(), AllocationPolicy(), min_history=60, regime_history=[Lookalike()]
        )


def test_a_neutral_dynamic_arm_with_regimes_still_matches_static_baseline_weights():
    """Regime observations without a rotation table (and with neutral scaling
    and no ladder) must change nothing: the labels only act through the
    pre-registered table."""
    records = two_pods()
    history = stress_history(onset_day=70, length=120)
    neutral = AllocationPolicy(scaling=ScalingPolicy.neutral(), apply_ladder=False)
    with_regimes = walk_forward_weights(
        records, neutral, min_history=60, regime_history=history
    )
    without = walk_forward_weights(records, neutral, min_history=60)
    assert with_regimes[0] == without[0]
    assert with_regimes[1] == without[1]
