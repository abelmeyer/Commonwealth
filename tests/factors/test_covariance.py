"""factors.covariance: Ledoit-Wolf shrinkage (SPEC §11: mandatory).

Checked three ways, matching the standard this repo already sets in
``tests/allocator/test_covariance.py``:

1. **The closed-form single-factor case** (the charter's own phrase): with a
   single factor (K=1) the identity-target IS the sample variance by
   construction (``mu = trace(sample)/1 = sample`` exactly), so shrinkage
   must be exactly 0.0 and the output exactly the sample variance, for ANY
   input. That is a real closed form, not a placeholder — an implementation
   with a sign error in ``d²`` or the wrong normalisation would not
   generally satisfy it exactly.
2. **Against an independently written reference**, transcribed from the same
   Ledoit & Wolf (2004) formula with explicit loops rather than the
   vectorised form the module uses.
3. **Against exact invariants** — trace preservation, shrinkage bounded in
   [0, 1], symmetry/PSD, and the "shrinkage rescues a singular sample"
   regime a factor covariance can land in with a short history.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from factors.covariance import (
    factor_covariance,
    factor_model_covariance,
    idiosyncratic_variance,
    ledoit_wolf_shrinkage,
    sample_covariance,
)
from factors.errors import InsufficientDataError


def reference_ledoit_wolf(panel):
    """Ledoit & Wolf (2004), written out with explicit loops -- independent
    of ``factors.covariance``'s vectorised implementation on purpose."""
    n, k = panel.shape
    mean = panel.mean(axis=0)
    x = panel - mean

    sample = np.zeros((k, k))
    for t in range(n):
        sample += np.outer(x[t], x[t])
    sample /= n

    mu = np.trace(sample) / k
    target = mu * np.eye(k)

    d2 = 0.0
    for i in range(k):
        for j in range(k):
            d2 += (sample[i, j] - target[i, j]) ** 2
    d2 /= k

    b_bar2 = 0.0
    for t in range(n):
        outer = np.outer(x[t], x[t])
        for i in range(k):
            for j in range(k):
                b_bar2 += (outer[i, j] - sample[i, j]) ** 2
    b_bar2 /= (n ** 2) * k

    if d2 <= 0.0:
        return sample, 0.0
    b2 = min(b_bar2, d2)
    shrinkage = b2 / d2
    return shrinkage * target + (1.0 - shrinkage) * sample, shrinkage


@pytest.mark.parametrize("seed", range(8))
def test_single_factor_closed_form_shrinkage_is_exactly_zero(seed):
    """K=1: the target IS the sample variance, so there is nothing to
    shrink toward. This must hold exactly (not approximately) for any
    single-series input, including ones with real, nonzero variance."""
    rng = np.random.default_rng(seed)
    n = int(rng.integers(3, 100))
    panel = rng.normal(rng.uniform(-1, 1), rng.uniform(0.01, 5.0), size=(n, 1))

    sigma, shrinkage = ledoit_wolf_shrinkage(panel)

    assert shrinkage == 0.0
    expected_sample = sample_covariance(panel, ddof=0)
    np.testing.assert_allclose(sigma, expected_sample, rtol=1e-12, atol=1e-18)


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("shape", [(30, 3), (12, 5), (80, 4), (6, 6), (50, 1)])
def test_matches_an_independently_written_reference(seed, shape):
    rng = np.random.default_rng(seed)
    n, k = shape
    panel = rng.normal(0.0, 0.01, size=(n, k))

    sigma, shrinkage = ledoit_wolf_shrinkage(panel)
    expected_sigma, expected_shrinkage = reference_ledoit_wolf(panel)

    np.testing.assert_allclose(sigma, expected_sigma, rtol=1e-12, atol=1e-18)
    assert shrinkage == pytest.approx(expected_shrinkage, rel=1e-12)


@pytest.mark.parametrize("seed", range(10))
def test_shrinkage_is_a_valid_intensity(seed):
    rng = np.random.default_rng(200 + seed)
    panel = rng.normal(0.0, 0.02, size=(int(rng.integers(5, 60)), int(rng.integers(1, 8))))
    _, shrinkage = ledoit_wolf_shrinkage(panel)
    assert 0.0 <= shrinkage <= 1.0


def test_trace_is_preserved_exactly():
    """Shrinkage redistributes variance across the diagonal; it never
    creates or destroys total variance."""
    rng = np.random.default_rng(300)
    panel = rng.normal(0.0, 0.015, size=(40, 5))
    sigma, _ = ledoit_wolf_shrinkage(panel)
    unshrunk = sample_covariance(panel, ddof=0)
    assert np.trace(sigma) == pytest.approx(np.trace(unshrunk), rel=1e-12)


def test_result_is_symmetric_and_positive_semi_definite():
    rng = np.random.default_rng(400)
    panel = rng.normal(0.0, 0.01, size=(10, 6))
    sigma, _ = ledoit_wolf_shrinkage(panel)
    np.testing.assert_allclose(sigma, sigma.T, rtol=0.0, atol=0.0)
    assert np.linalg.eigvalsh(sigma)[0] >= -1e-15


def test_shrinkage_rescues_a_singular_sample_covariance():
    """The regime SPEC §11 mandates shrinkage for: a factor-return history
    shorter than the number of factors. The raw sample covariance is
    singular; the shrunk estimate is not."""
    rng = np.random.default_rng(7)
    panel = rng.normal(0.0, 0.01, size=(4, 6))  # 4 periods, 6 factors
    raw = sample_covariance(panel, ddof=0)
    assert np.linalg.matrix_rank(raw) < 6

    sigma, shrinkage = ledoit_wolf_shrinkage(panel)
    assert shrinkage > 0.0
    assert np.linalg.eigvalsh(sigma)[0] > 0.0


def test_ledoit_wolf_shrinkage_needs_at_least_two_observations():
    with pytest.raises(InsufficientDataError):
        ledoit_wolf_shrinkage(np.zeros((1, 3)))


def test_factor_covariance_labels_axes_by_factor_name():
    idx = pd.date_range("2026-01-01", periods=30, freq="D", tz="UTC")
    factor_returns = pd.DataFrame(
        np.random.default_rng(1).normal(0, 0.01, size=(30, 3)),
        index=idx, columns=["market", "size", "momentum"],
    )
    sigma, shrinkage = factor_covariance(factor_returns)
    assert list(sigma.index) == ["market", "size", "momentum"]
    assert list(sigma.columns) == ["market", "size", "momentum"]
    assert 0.0 <= shrinkage <= 1.0


def test_factor_covariance_no_shrink_matches_raw_sample():
    idx = pd.date_range("2026-01-01", periods=20, freq="D", tz="UTC")
    factor_returns = pd.DataFrame(
        np.random.default_rng(2).normal(0, 0.01, size=(20, 2)),
        index=idx, columns=["market", "size"],
    )
    sigma, shrinkage = factor_covariance(factor_returns, shrink=False)
    assert shrinkage == 0.0
    expected = sample_covariance(factor_returns.to_numpy(), ddof=1)
    np.testing.assert_allclose(sigma.to_numpy(), expected)


def test_idiosyncratic_variance_matches_hand_computed_per_asset_variance():
    residuals = pd.DataFrame({
        "a": [0.01, -0.02, 0.015, -0.005],
        "b": [0.0, 0.0, 0.0, 0.0],
    })
    got = idiosyncratic_variance(residuals)
    assert got["a"] == pytest.approx(float(residuals["a"].var(ddof=1)))
    assert got["b"] == pytest.approx(0.0)


def test_idiosyncratic_variance_is_nan_for_under_observed_asset():
    residuals = pd.DataFrame({"a": [0.01, -0.02, 0.03], "b": [0.01, np.nan, np.nan]})
    got = idiosyncratic_variance(residuals)
    assert np.isnan(got["b"])
    assert not np.isnan(got["a"])


def test_factor_model_covariance_reconstructs_b_sigma_f_bt_plus_d():
    exposures = pd.DataFrame(
        {"market": [1.0, 1.2], "size": [-0.5, 0.3]}, index=["btc", "eth"],
    )
    factor_sigma = pd.DataFrame(
        [[0.02, 0.001], [0.001, 0.01]], index=["market", "size"], columns=["market", "size"],
    )
    idio_var = pd.Series({"btc": 0.001, "eth": 0.0015})

    got = factor_model_covariance(exposures, factor_sigma, idio_var)

    b = exposures.to_numpy()
    expected = b @ factor_sigma.to_numpy() @ b.T + np.diag(idio_var.to_numpy())
    np.testing.assert_allclose(got.to_numpy(), expected)
    assert list(got.index) == ["btc", "eth"]


def test_factor_model_covariance_drops_assets_without_finite_idio_var():
    exposures = pd.DataFrame({"market": [1.0, 1.0]}, index=["btc", "ghost"])
    factor_sigma = pd.DataFrame([[0.02]], index=["market"], columns=["market"])
    idio_var = pd.Series({"btc": 0.001, "ghost": np.nan})

    got = factor_model_covariance(exposures, factor_sigma, idio_var)
    assert list(got.index) == ["btc"]


def test_factor_model_covariance_needs_at_least_one_finite_asset():
    exposures = pd.DataFrame({"market": [1.0]}, index=["ghost"])
    factor_sigma = pd.DataFrame([[0.02]], index=["market"], columns=["market"])
    idio_var = pd.Series({"ghost": np.nan})
    with pytest.raises(InsufficientDataError):
        factor_model_covariance(exposures, factor_sigma, idio_var)
