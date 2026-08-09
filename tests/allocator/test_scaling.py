"""Live-performance scaling (SPEC §11, deliverable 4 — arithmetic half).

The type-level guarantee is tested in ``test_live_only_api.py``. This module
tests the behaviour: that the multiplier is monotone in live Sharpe, bounded on
both sides, held at exactly 1.0 until a track is long enough to mean anything,
and shrunk toward 1.0 in proportion to how much evidence there is.

The last property is the statistically honest one and the easiest to lose in a
refactor, so it is pinned against hand-computed values rather than only as an
inequality.
"""
from __future__ import annotations

import math

import pytest

from allocator import (
    PolicyError,
    ScalingPolicy,
    as_multiplier_map,
    performance_multiplier,
    performance_multipliers,
)
from tests.allocator.conftest import deterministic_returns, track


def test_short_track_is_held_at_exactly_one():
    """Below the minimum, a pod sits at its risk-parity baseline: not scaled
    down (it has done nothing wrong), not scaled up (it has proved nothing)."""
    record = track(deterministic_returns(30, 0.002, 0.004), pod="young")
    scale = performance_multiplier(record, ScalingPolicy(min_observations=60))

    assert scale.multiplier == 1.0
    assert scale.live_sharpe is None
    assert "too short" in scale.reason
    assert "30/60" in scale.reason


def test_minimum_track_boundary_is_inclusive():
    """Exactly min_observations is enough."""
    policy = ScalingPolicy(min_observations=60)
    assert performance_multiplier(track(deterministic_returns(59, 0.002, 0.004)), policy).live_sharpe is None
    assert performance_multiplier(track(deterministic_returns(60, 0.002, 0.004)), policy).live_sharpe is not None


def test_multiplier_matches_the_hand_computed_formula():
    """multiplier = clip(1 + sensitivity * (S - neutral) * n/(n+n0)).

    Computed here from the record's own Sharpe so the test pins the *formula*,
    not a magic number that would change with any tweak to the fixture.
    """
    record = track(deterministic_returns(100, 0.001, 0.004), pod="steady")
    policy = ScalingPolicy(
        min_observations=60,
        shrinkage_observations=120,
        neutral_sharpe=0.0,
        sensitivity=0.25,
        min_multiplier=0.5,
        max_multiplier=1.5,
    )

    scale = performance_multiplier(record, policy)

    sharpe = record.live_sharpe()
    shrinkage = 100 / (100 + 120)
    expected = 1.0 + 0.25 * sharpe * shrinkage
    expected = min(1.5, max(0.5, expected))

    assert scale.multiplier == pytest.approx(expected, rel=1e-12)
    assert scale.live_sharpe == pytest.approx(sharpe, rel=1e-12)
    assert scale.observations == 100


def test_shrinkage_pulls_a_short_track_closer_to_neutral():
    """Same measured Sharpe, less evidence -> less tilt. The core honesty
    property: a lucky month must not size like a proven year."""
    short = track(deterministic_returns(60, 0.001, 0.004), pod="short")
    long = track(deterministic_returns(600, 0.001, 0.004), pod="long")
    policy = ScalingPolicy(min_observations=60, shrinkage_observations=120)

    # Same underlying process, so the measured Sharpes are close; assert that
    # first so the comparison below is about evidence, not about performance.
    assert short.live_sharpe() == pytest.approx(long.live_sharpe(), rel=0.05)

    short_scale = performance_multiplier(short, policy)
    long_scale = performance_multiplier(long, policy)

    assert abs(short_scale.multiplier - 1.0) < abs(long_scale.multiplier - 1.0)


def test_shrinkage_approaches_full_strength_with_a_very_long_track():
    record = track(deterministic_returns(12_000, 0.001, 0.004), pod="veteran")
    policy = ScalingPolicy(min_observations=60, shrinkage_observations=120, max_multiplier=100.0)

    scale = performance_multiplier(record, policy)
    unshrunk = 1.0 + policy.sensitivity * record.live_sharpe()

    assert scale.multiplier == pytest.approx(unshrunk, rel=0.02)


def test_zero_shrinkage_constant_disables_shrinkage():
    record = track(deterministic_returns(100, 0.001, 0.004), pod="p")
    policy = ScalingPolicy(min_observations=60, shrinkage_observations=0, max_multiplier=100.0)
    scale = performance_multiplier(record, policy)
    assert scale.multiplier == pytest.approx(1.0 + 0.25 * record.live_sharpe(), rel=1e-12)


def test_multiplier_is_monotone_in_live_sharpe():
    """A better live Sharpe must never buy a smaller allocation."""
    policy = ScalingPolicy(min_observations=60, max_multiplier=100.0, min_multiplier=0.01)
    records = [
        track(deterministic_returns(120, mean, 0.004), pod=f"pod-{i}")
        for i, mean in enumerate([-0.002, -0.0005, 0.0, 0.0005, 0.002])
    ]
    ordered = sorted(records, key=lambda r: r.live_sharpe())
    multipliers = [performance_multiplier(r, policy).multiplier for r in ordered]
    assert multipliers == sorted(multipliers)


def test_multiplier_is_clipped_at_both_bounds():
    policy = ScalingPolicy(min_observations=10, min_multiplier=0.9, max_multiplier=1.1)

    strong = performance_multiplier(track(deterministic_returns(400, 0.01, 0.002), pod="hot"), policy)
    weak = performance_multiplier(track(deterministic_returns(400, -0.01, 0.002), pod="cold"), policy)

    assert strong.multiplier == 1.1
    assert "clipped at the max" in strong.reason
    assert weak.multiplier == 0.9
    assert "clipped at the min" in weak.reason


def test_neutral_policy_never_scales():
    """The static arm of the SPEC §11 counterfactual."""
    policy = ScalingPolicy.neutral()
    for mean in (-0.01, 0.0, 0.01):
        record = track(deterministic_returns(200, mean, 0.004), pod="p")
        assert performance_multiplier(record, policy).multiplier == 1.0


@pytest.mark.parametrize(
    "returns, label",
    [
        ([0.0] * 100, "exactly zero"),
        ([0.001] * 100, "identical non-zero"),
        ([-0.002] * 100, "identical negative"),
    ],
)
def test_constant_track_is_held_at_neutral_not_crashed(returns, label):
    """A pod with a constant return has an undefined Sharpe. The allocator must
    hold it at baseline rather than invent a number or blow up.

    The `identical non-zero` case is the one that matters: those returns have a
    floating-point standard deviation near 1e-19, not 0.0, so an exact
    `sd == 0` check misses it and the pod's Sharpe comes out around 1e16 —
    pinning the pod that is doing nothing at the MAXIMUM allocation.
    """
    record = track(returns, pod="flat")
    scale = performance_multiplier(record, ScalingPolicy(min_observations=10))
    assert scale.multiplier == 1.0, label
    assert scale.live_sharpe is None
    assert "undefined" in scale.reason


def test_degeneracy_is_judged_relative_to_return_scale():
    """A pod with genuinely tiny but real dispersion is NOT degenerate: its
    Sharpe is well defined and must be used. The threshold is relative, so this
    holds regardless of how small the returns themselves are."""
    returns = [0.001 + (1e-9 if i % 2 else -1e-9) for i in range(100)]
    record = track(returns, pod="quiet-but-real")
    scale = performance_multiplier(record, ScalingPolicy(min_observations=10, max_multiplier=100.0))
    assert scale.live_sharpe is not None
    assert scale.multiplier > 1.0


def test_multiplier_never_reaches_zero():
    """Zeroing a pod is a benching decision. If scaling could do it, the
    released capital would be renormalised across the other pods instead of
    going to cash — silently defeating the ladder."""
    with pytest.raises(PolicyError, match="strictly positive"):
        ScalingPolicy(min_multiplier=0.0)


def test_negative_sensitivity_is_refused():
    with pytest.raises(PolicyError, match="allocate \\*away\\*"):
        ScalingPolicy(sensitivity=-0.5)


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"min_observations": 1}, "at least 2"),
        ({"min_multiplier": 1.5}, "not exceed 1.0"),
        ({"max_multiplier": 0.5}, "at least 1.0"),
        ({"shrinkage_observations": -1}, "non-negative"),
        ({"neutral_sharpe": float("nan")}, "finite"),
    ],
)
def test_invalid_policies_are_refused(kwargs, match):
    with pytest.raises(PolicyError, match=match):
        ScalingPolicy(**kwargs)


def test_policy_is_immutable():
    policy = ScalingPolicy()
    with pytest.raises(AttributeError):
        policy.sensitivity = 99.0


def test_multipliers_across_pods_preserve_order_and_map_cleanly():
    records = [
        track(deterministic_returns(120, 0.002, 0.004), pod="a"),
        track(deterministic_returns(120, 0.0005, 0.004, phase=1.0), pod="b"),
    ]
    scales = performance_multipliers(records, ScalingPolicy(min_observations=60))
    mapping = as_multiplier_map(scales)

    assert [s.pod_id for s in scales] == ["a", "b"]
    assert set(mapping) == {"a", "b"}
    assert mapping["a"] > mapping["b"]


def test_reason_is_populated_for_every_branch():
    """Every scaling decision owes the operator a one-line account."""
    policy = ScalingPolicy(min_observations=60)
    for record in (
        track(deterministic_returns(10, 0.001, 0.004), pod="short"),
        track(deterministic_returns(120, 0.001, 0.004), pod="normal"),
        track([0.001] * 120, pod="flat"),
    ):
        scale = performance_multiplier(record, policy)
        assert scale.reason
        assert math.isfinite(scale.multiplier)
