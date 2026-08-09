"""Ledoit-Wolf shrinkage and the live scenario panel (SPEC §11: shrinkage mandatory).

The estimator is checked three ways, because each catches a different class of
error:

1. **Against an independently written reference** in this file, transcribed
   directly from Ledoit & Wolf (2004) with explicit loops rather than the
   vectorised form the package uses. Two implementations agreeing on the same
   inputs is evidence about the formula; one implementation agreeing with itself
   is not.
2. **Against exact invariants** that hold for any input — trace preservation,
   symmetry, shrinkage bounded in [0, 1], and positive semi-definiteness even
   when the sample covariance is singular. These are the properties the
   allocator actually depends on.
3. **Against the degenerate cases** where the sample covariance is singular
   (fewer observations than pods), which is precisely the regime a young
   victors' village lives in and the reason SPEC §11 mandates shrinkage.
"""
from __future__ import annotations

import numpy as np
import pytest

from allocator import (
    InsufficientLiveTrackError,
    PolicyError,
    correlation_from_covariance,
    ledoit_wolf_covariance,
    pod_covariance,
    risk_parity_weights,
    sample_covariance,
    scenarios_from_live,
)
from tests.allocator.conftest import deterministic_returns, track


def panel_to_scenarios(panel, pod_prefix="pod"):
    """Build a LiveScenarioSet from a raw (n_obs x n_pods) array."""
    records = [
        track([float(x) for x in panel[:, j]], pod=f"{pod_prefix}-{j}")
        for j in range(panel.shape[1])
    ]
    return scenarios_from_live(records)


def reference_ledoit_wolf(panel):
    """Ledoit & Wolf (2004), written out with explicit loops.

    Independent of the package implementation on purpose: same paper, different
    code path, so agreement is informative.
    """
    n, p = panel.shape
    mean = panel.mean(axis=0)
    x = panel - mean

    sample = np.zeros((p, p))
    for k in range(n):
        sample += np.outer(x[k], x[k])
    sample /= n

    mu = np.trace(sample) / p
    target = mu * np.eye(p)

    d2 = 0.0
    for i in range(p):
        for j in range(p):
            d2 += (sample[i, j] - target[i, j]) ** 2
    d2 /= p

    b_bar2 = 0.0
    for k in range(n):
        outer = np.outer(x[k], x[k])
        for i in range(p):
            for j in range(p):
                b_bar2 += (outer[i, j] - sample[i, j]) ** 2
    b_bar2 /= (n ** 2) * p

    if d2 <= 0.0:
        return sample, 0.0
    b2 = min(b_bar2, d2)
    shrinkage = b2 / d2
    return shrinkage * target + (1.0 - shrinkage) * sample, shrinkage


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("shape", [(30, 3), (12, 5), (80, 4), (6, 6)])
def test_matches_an_independently_written_reference(seed, shape):
    rng = np.random.default_rng(seed)
    n, p = shape
    panel = rng.normal(0.0, 0.01, size=(n, p))
    scenarios = panel_to_scenarios(panel)

    sigma, shrinkage = ledoit_wolf_covariance(scenarios)
    expected_sigma, expected_shrinkage = reference_ledoit_wolf(panel)

    np.testing.assert_allclose(sigma, expected_sigma, rtol=1e-12, atol=1e-18)
    assert shrinkage == pytest.approx(expected_shrinkage, rel=1e-12)


@pytest.mark.parametrize("seed", range(10))
def test_shrinkage_is_a_valid_intensity(seed):
    rng = np.random.default_rng(200 + seed)
    panel = rng.normal(0.0, 0.02, size=(int(rng.integers(5, 60)), int(rng.integers(2, 8))))
    _, shrinkage = ledoit_wolf_covariance(panel_to_scenarios(panel))
    assert 0.0 <= shrinkage <= 1.0


@pytest.mark.parametrize("seed", range(10))
def test_trace_is_preserved_exactly(seed):
    """Shrinkage redistributes variance across the diagonal; it never creates or
    destroys total variance. An implementation that got the target's scale wrong
    would fail here and nowhere else."""
    rng = np.random.default_rng(300 + seed)
    panel = rng.normal(0.0, 0.015, size=(40, 5))
    scenarios = panel_to_scenarios(panel)

    sigma, _ = ledoit_wolf_covariance(scenarios)
    unshrunk = sample_covariance(scenarios, ddof=0)

    assert np.trace(sigma) == pytest.approx(np.trace(unshrunk), rel=1e-12)


@pytest.mark.parametrize("seed", range(8))
def test_result_is_symmetric_and_positive_semi_definite(seed):
    rng = np.random.default_rng(400 + seed)
    panel = rng.normal(0.0, 0.01, size=(int(rng.integers(3, 30)), 6))
    sigma, _ = ledoit_wolf_covariance(panel_to_scenarios(panel))

    np.testing.assert_allclose(sigma, sigma.T, rtol=0.0, atol=0.0)
    assert np.linalg.eigvalsh(sigma)[0] >= -1e-15


def test_shrinkage_rescues_a_singular_sample_covariance():
    """The case SPEC §11 mandates shrinkage for: more pods than joint
    observations. The sample covariance is singular and risk parity on it is
    undefined; the shrunk estimate is usable."""
    rng = np.random.default_rng(7)
    panel = rng.normal(0.0, 0.01, size=(4, 6))  # 4 observations, 6 pods
    scenarios = panel_to_scenarios(panel)

    raw = sample_covariance(scenarios, ddof=0)
    assert np.linalg.matrix_rank(raw) < 6

    sigma, shrinkage = ledoit_wolf_covariance(scenarios)
    assert shrinkage > 0.0
    assert np.linalg.eigvalsh(sigma)[0] > 0.0

    weights = risk_parity_weights(sigma)
    assert weights.sum() == pytest.approx(1.0, abs=1e-12)
    assert np.all(weights > 0.0)


def test_uncorrelated_equal_variance_panel_needs_no_shrinkage_direction():
    """When the sample already equals the target, the estimator returns it
    unchanged rather than dividing by a zero distance."""
    panel = np.array([[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0]]) * 0.01
    sigma, shrinkage = ledoit_wolf_covariance(panel_to_scenarios(panel))
    np.testing.assert_allclose(sigma, np.eye(2) * sigma[0, 0], atol=1e-18)
    assert shrinkage == 0.0


def test_shrinkage_pulls_correlations_toward_zero():
    """The economic content: a noisy off-diagonal is discounted, so the
    optimizer is told 'we do not know' rather than a spurious correlation."""
    rng = np.random.default_rng(5)
    base = rng.normal(0.0, 0.01, size=(10, 1))
    panel = np.hstack([base, base * 0.9 + rng.normal(0.0, 0.002, size=(10, 1))])
    scenarios = panel_to_scenarios(panel)

    raw_corr = correlation_from_covariance(sample_covariance(scenarios, ddof=0))
    shrunk_corr = correlation_from_covariance(ledoit_wolf_covariance(scenarios)[0])

    assert abs(shrunk_corr[0, 1]) < abs(raw_corr[0, 1])


def test_pod_covariance_shrinks_by_default():
    scenarios = panel_to_scenarios(np.random.default_rng(9).normal(0, 0.01, size=(20, 4)))
    shrunk = pod_covariance(scenarios)
    unshrunk = pod_covariance(scenarios, shrink=False)
    assert not np.allclose(shrunk, unshrunk)
    np.testing.assert_allclose(shrunk, ledoit_wolf_covariance(scenarios)[0], atol=0.0)


# --------------------------------------------------------------------------
# The scenario panel itself
# --------------------------------------------------------------------------


def test_scenarios_align_on_the_intersection_of_dates():
    """Pods observed on different days contribute only their overlap."""
    import datetime as dt

    a = track(deterministic_returns(10, 0.001, 0.005), pod="a", start=dt.date(2026, 1, 1))
    b = track(deterministic_returns(10, 0.001, 0.005), pod="b", start=dt.date(2026, 1, 6))

    scenarios = scenarios_from_live([a, b])

    assert scenarios.n_scenarios == 5
    assert scenarios.known_ts[0] == dt.date(2026, 1, 6)
    assert scenarios.known_ts[-1] == dt.date(2026, 1, 10)
    assert scenarios.pod_ids == ("a", "b")


def test_scenarios_never_impute_a_missing_day():
    """Filling a gap with zero would tell the estimator the pod was flat when it
    was unobserved, biasing correlations toward zero — which reads as *lower*
    portfolio risk and a *larger* allocation."""
    import datetime as dt

    a = track([0.01, 0.02, 0.03], pod="a", start=dt.date(2026, 1, 1))
    b_obs = [
        o
        for o in track([0.01, 0.02, 0.03], pod="b", start=dt.date(2026, 1, 1)).observations
        if o.known_ts != dt.date(2026, 1, 2)
    ]
    from allocator import live_track_record

    b = live_track_record("b", b_obs)

    scenarios = scenarios_from_live([a, b])

    assert scenarios.n_scenarios == 2
    assert dt.date(2026, 1, 2) not in scenarios.known_ts
    assert not np.any(scenarios.matrix() == 0.0)


def test_disjoint_calendars_are_refused():
    import datetime as dt

    a = track([0.01, 0.02], pod="a", start=dt.date(2026, 1, 1))
    b = track([0.01, 0.02], pod="b", start=dt.date(2026, 6, 1))
    with pytest.raises(InsufficientLiveTrackError, match="no common known_ts"):
        scenarios_from_live([a, b])


def test_duplicate_pod_ids_are_refused():
    a = track([0.01, 0.02], pod="same")
    b = track([0.03, 0.04], pod="same")
    with pytest.raises(Exception, match="unique"):
        scenarios_from_live([a, b])


def test_mixed_annualisation_conventions_are_refused():
    """A daily pod and an hourly pod cannot share one Sharpe convention."""
    a = track([0.01, 0.02], pod="a", periods_per_year=252)
    b = track([0.01, 0.02], pod="b", periods_per_year=8760)
    with pytest.raises(Exception, match="annualisation"):
        scenarios_from_live([a, b])


def test_covariance_needs_two_joint_observations():
    scenarios = scenarios_from_live([track([0.01], pod="a")])
    with pytest.raises(InsufficientLiveTrackError, match="at least 2"):
        ledoit_wolf_covariance(scenarios)


def test_covariance_refuses_a_raw_array():
    """Closing the loophole: the estimator takes a LiveScenarioSet, not a panel."""
    with pytest.raises(PolicyError, match="LiveScenarioSet"):
        ledoit_wolf_covariance(np.zeros((10, 3)))
