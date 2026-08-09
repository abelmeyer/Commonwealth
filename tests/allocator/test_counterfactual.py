"""The dynamic-vs-static counterfactual (SPEC §11, mandatory line).

The property that matters most here is that the comparison is genuinely
**out of sample**. A counterfactual computed in-sample would show the dynamic
allocator winning on data its performance-scaling stage had already read — the
overfit this project exists to refuse, reintroduced in the very artifact meant
to police it. So the first test below is the one that would catch that: weights
used to score period t+1 must be reproducible from data up to t alone.
"""
from __future__ import annotations

import numpy as np
import pytest

from allocator import (
    AllocationPolicy,
    InsufficientLiveTrackError,
    PolicyError,
    ScalingPolicy,
    allocate,
    compare_dynamic_vs_static,
    walk_forward_weights,
)
from tests.allocator.conftest import deterministic_returns, track


def book(length=200):
    return [
        track(deterministic_returns(length, 0.0008, 0.004), pod="pod-a"),
        track(deterministic_returns(length, 0.0003, 0.008, phase=1.0), pod="pod-b"),
        track(deterministic_returns(length, 0.0005, 0.012, phase=2.0), pod="pod-c"),
    ]


def test_walk_forward_weights_use_only_data_up_to_the_decision_date():
    """The out-of-sample guarantee, checked by reconstruction.

    Each date's weights are recomputed from a record truncated to that date and
    must match exactly. If any stage were peeking at later observations, this
    would diverge.
    """
    records = book(length=120)
    policy = AllocationPolicy()
    dates, weights, _ = walk_forward_weights(records, policy, min_history=60)

    assert len(dates) >= 5
    from allocator.counterfactual import _truncate

    for index in (0, len(dates) // 2, len(dates) - 1):
        cutoff = dates[index]
        truncated = [_truncate(rec, cutoff) for rec in records]
        expected = allocate(truncated, policy=policy, as_of=cutoff)
        assert weights[index] == pytest.approx(expected.weights, abs=1e-15)


def test_realised_returns_are_the_next_periods_not_the_current_one():
    """weights chosen on date t are scored on t+1. Off-by-one here would be a
    look-ahead that flatters the allocator."""
    records = book(length=100)
    dates, weights, realised = walk_forward_weights(records, AllocationPolicy(), min_history=60)

    from allocator import scenarios_from_live

    scenarios = scenarios_from_live(records)
    calendar = list(scenarios.known_ts)
    panel = scenarios.matrix()

    for index, date in enumerate(dates):
        next_row = panel[calendar.index(date) + 1]
        expected = sum(
            weights[index][pod] * next_row[j] for j, pod in enumerate(scenarios.pod_ids)
        )
        assert realised[index] == pytest.approx(expected, abs=1e-15)


def test_both_arms_walk_the_same_calendar():
    comparison = compare_dynamic_vs_static(book(length=150), min_history=60)
    assert comparison.dynamic.dates == comparison.static.dates
    assert comparison.dynamic.returns.size == comparison.static.returns.size
    assert comparison.dynamic.returns.size > 0


def test_the_static_arm_is_pure_risk_parity_with_no_overlays():
    comparison = compare_dynamic_vs_static(book(length=150), min_history=60)
    static_policy = comparison.static.policy

    assert static_policy.apply_ladder is False
    assert static_policy.scaling.sensitivity == 0.0
    assert static_policy.tilt_table.is_neutral is True


def test_a_neutral_dynamic_policy_is_identical_to_static():
    """Sanity: if every overlay is switched off, the two arms must coincide
    exactly, and the verdict must say the overlays added nothing."""
    neutral = AllocationPolicy.static_baseline()
    comparison = compare_dynamic_vs_static(book(length=150), dynamic_policy=neutral, min_history=60)

    np.testing.assert_allclose(
        comparison.dynamic.returns, comparison.static.returns, atol=1e-15
    )
    assert comparison.total_return_difference == pytest.approx(0.0, abs=1e-12)
    assert "identical out of sample" in comparison.verdict()


def test_the_verdict_can_report_that_dynamic_costs_money():
    """SPEC §11: 'If dynamic adds nothing, that is the finding and it ships.'
    The reporting path for a losing overlay must exist and be reachable."""
    records = book(length=200)
    # A deliberately perverse policy: heavy sizing on a very short track, which
    # is chasing noise by construction.
    bad = AllocationPolicy(
        scaling=ScalingPolicy(
            min_observations=2, shrinkage_observations=0, sensitivity=2.0,
            min_multiplier=0.05, max_multiplier=20.0,
        )
    )
    comparison = compare_dynamic_vs_static(records, dynamic_policy=bad, min_history=60)
    verdict = comparison.verdict()

    assert comparison.total_return_difference != 0.0
    assert ("dynamic adds" in verdict) or ("dynamic COSTS" in verdict)
    if comparison.total_return_difference < 0:
        assert "that is the finding and it ships" in verdict


def test_table_reports_both_arms_on_the_same_metrics():
    comparison = compare_dynamic_vs_static(book(length=150), min_history=60)
    table = comparison.as_table()

    assert set(table) == {"dynamic", "static"}
    for row in table.values():
        assert set(row) == {"total_return", "sharpe", "max_drawdown"}
        assert row["max_drawdown"] <= 0.0


def test_equity_curve_matches_the_compounded_returns():
    comparison = compare_dynamic_vs_static(book(length=150), min_history=60)
    line = comparison.dynamic
    np.testing.assert_allclose(line.equity_curve(), np.cumprod(1.0 + line.returns), rtol=1e-15)
    assert line.total_return() == pytest.approx(line.equity_curve()[-1] - 1.0, rel=1e-15)


def test_line_drawdown_measures_from_committed_capital():
    """Same invariant as LiveTrackRecord.drawdown_series: a line that loses from
    the first period must not be measured against its own depressed start."""
    comparison = compare_dynamic_vs_static(book(length=150), min_history=60)
    line = comparison.static
    equity = np.concatenate(([1.0], line.equity_curve()))
    peaks = np.maximum.accumulate(equity)
    expected = float(np.min(equity[1:] / peaks[1:] - 1.0))
    assert line.max_drawdown() == pytest.approx(expected, abs=1e-15)


def test_too_little_history_is_refused_rather_than_silently_empty():
    """An empty walk-forward would render as a flat counterfactual line — a
    picture of nothing that reads as a picture of parity."""
    with pytest.raises(InsufficientLiveTrackError, match="more than min_history"):
        compare_dynamic_vs_static(book(length=40), min_history=60)


def test_min_history_must_be_sane():
    with pytest.raises(PolicyError, match="at least 2"):
        walk_forward_weights(book(length=100), AllocationPolicy(), min_history=1)


def test_a_non_policy_dynamic_arm_is_refused():
    with pytest.raises(PolicyError, match="AllocationPolicy"):
        compare_dynamic_vs_static(book(length=150), dynamic_policy="aggressive")


def test_mixed_annualisation_conventions_are_refused():
    records = [
        track(deterministic_returns(150, 0.0008, 0.004), pod="a", periods_per_year=252),
        track(deterministic_returns(150, 0.0003, 0.008, phase=1.0), pod="b", periods_per_year=8760),
    ]
    with pytest.raises(PolicyError, match="annualisation"):
        compare_dynamic_vs_static(records, min_history=60)
