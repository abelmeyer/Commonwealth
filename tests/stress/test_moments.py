"""Generated paths must hit the moments their parameters imply — within a stated bar.

**The tolerance, and why it is defensible.** Every assertion here is
``|measured − closed form| ≤ 4 × SE``, where SE is a *batch-means* Monte-Carlo
standard error computed from the sample itself (:func:`stress.moments.batch_standard_errors`):
the 400 paths are split into 20 disjoint batches, the statistic is computed
within each, and ``SE = std(batch estimates, ddof=1)/√20``. Paths are i.i.d. by
construction and steps within a path are not — the regime chain is persistent —
so batching by whole paths puts all the dependence inside a batch, where it is
harmless, and leaves the batch estimates independent, where the CLT applies.
This is the standard estimator for exactly this situation, and it adapts to
each statistic: a skewness has a far wider bar than a mean, automatically,
without anyone choosing a number per assertion.

Four sigma is a two-sided p ≈ 6×10⁻⁵ per assertion. It is not a guess about
what will pass: sweeping seeds 1–30 over all five scenarios × three assets ×
four moments — 1,800 assertions — the largest |z| observed was **3.45** and no
assertion exceeded 4. So the band is a genuine bound on Monte-Carlo error, not
a tolerance widened until the tests went green. The seeds are fixed here for
reproducibility, so nothing in this file can flake; the sweep is what makes the
fixed seeds an honest choice rather than a lucky one.

Two limits of the bar, stated rather than left to be discovered:

* batch estimates of skewness and kurtosis are finite-sample biased, so the SE
  is honest to a few percent, not to the last digit — far below a 4× band at
  these sample sizes;
* the closed form is the **stationary** marginal, so a spec that pins its
  initial regime is only matched after the chain mixes. Every scenario in the
  library starts stationary, by design.

**What the closed form is.** Cumulants of independent components add; a
compound Poisson has ``κ_n = λΔt·E[Y^n]``; regimes mix as raw moments weighted
by the stationary distribution. Nothing here is fitted, and no constant was
read off a simulation.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from stress.moments import (
    batch_standard_errors,
    empirical_moments,
    theoretical_funding_mean,
    theoretical_funding_variance,
    theoretical_moments,
)
from stress.params import (
    AssetParams,
    FundingParams,
    JumpParams,
    RegimeParams,
    RegimeSwitching,
    StressSpec,
    correlation_from_offdiagonals,
)
from stress.paths import generate_paths
from stress.scenarios import CALM, CRASH, FUNDING_STRESS, PLAIN_DIFFUSION, SCENARIOS, VOL_REGIME

MOMENT_SEED = 2026
N_PATHS = 400
N_STEPS = 750
N_BATCHES = 20
SIGMA_BAND = 4.0

MOMENT_FIELDS = ("mean", "variance", "skewness", "excess_kurtosis")


@pytest.fixture(scope="module")
def generated():
    """One generation per scenario, shared across the parametrized checks."""
    return {
        name: generate_paths(spec, N_PATHS, N_STEPS, MOMENT_SEED)
        for name, spec in SCENARIOS.items()
    }


@pytest.mark.parametrize("scenario_name", sorted(SCENARIOS))
def test_generated_paths_match_their_target_moments(generated, scenario_name):
    spec = SCENARIOS[scenario_name]
    paths = generated[scenario_name]
    failures = []
    for asset in spec.asset_names:
        block = paths.log_returns[:, :, paths.index_of(asset)]
        measured = empirical_moments(block)
        target = theoretical_moments(spec, asset)
        errors = batch_standard_errors(block, N_BATCHES)
        for field in MOMENT_FIELDS:
            deviation = getattr(measured, field) - getattr(target, field)
            standard_error = getattr(errors, field)
            assert standard_error > 0.0, "{} {} has a zero error bar".format(asset, field)
            z_score = deviation / standard_error
            if abs(z_score) > SIGMA_BAND:
                failures.append(
                    "{} {}: measured {:.6g} vs target {:.6g} "
                    "({:+.2f} SE, SE={:.3g})".format(
                        asset, field, getattr(measured, field), getattr(target, field),
                        z_score, standard_error,
                    )
                )
    assert not failures, "\n".join(failures)


def test_plain_diffusion_matches_hand_computed_gbm_moments():
    """The reference case, against the textbook formulas written out here.

    If :func:`theoretical_moments` and the generator were wrong in the *same*
    way, the parametrized test above would still pass. This one cannot be
    fooled that way: the target is written independently.
    """
    dt = PLAIN_DIFFUSION.dt
    for asset in PLAIN_DIFFUSION.asset_names:
        params = PLAIN_DIFFUSION.assets[PLAIN_DIFFUSION.index_of(asset)]
        mu, sigma = params.drift_per_year, params.vol_per_year
        target = theoretical_moments(PLAIN_DIFFUSION, asset)
        assert target.mean == pytest.approx((mu - 0.5 * sigma ** 2) * dt)
        assert target.variance == pytest.approx(sigma ** 2 * dt)
        assert target.skewness == pytest.approx(0.0, abs=1e-12)
        assert target.excess_kurtosis == pytest.approx(0.0, abs=1e-12)
        assert target.annualized_vol(PLAIN_DIFFUSION.steps_per_year) == pytest.approx(sigma)
        assert target.stdev == pytest.approx(sigma * math.sqrt(dt))


def test_a_zero_jump_scenario_has_no_skew_and_no_excess_kurtosis(generated):
    """The distributional half of "zero jumps reduces to plain diffusion"."""
    paths = generated["plain_diffusion"]
    for index in range(paths.n_assets):
        measured = empirical_moments(paths.log_returns[:, :, index])
        errors = batch_standard_errors(paths.log_returns[:, :, index], N_BATCHES)
        assert abs(measured.skewness) < SIGMA_BAND * errors.skewness
        assert abs(measured.excess_kurtosis) < SIGMA_BAND * errors.excess_kurtosis


def test_regime_switching_alone_produces_fat_tails(generated):
    """No jumps in ``vol_regime`` — every bit of its excess kurtosis is the
    regime mixture. The number matters: 5.3 is not a rounding artifact."""
    assert VOL_REGIME.systemic_jumps.is_off
    assert all(a.idiosyncratic_jumps.is_off for a in VOL_REGIME.assets)
    target = theoretical_moments(VOL_REGIME, "BTC-USD")
    assert target.excess_kurtosis > 5.0
    measured = empirical_moments(generated["vol_regime"].log_returns[:, :, 0])
    assert measured.excess_kurtosis > 4.0


def test_jumps_add_skew_and_kurtosis_on_top_of_regime_switching():
    """``crash`` differs from ``vol_regime`` only by its jumps; the tail shape
    must move in the direction the jumps point (down, and fatter)."""
    quiet = theoretical_moments(VOL_REGIME, "BTC-USD")
    loud = theoretical_moments(CRASH, "BTC-USD")
    assert loud.skewness < quiet.skewness - 0.4
    assert loud.excess_kurtosis > quiet.excess_kurtosis + 1.0
    assert loud.mean < quiet.mean


def test_calm_is_nearly_gaussian_and_crash_is_not():
    calm = theoretical_moments(CALM, "BTC-USD")
    crash = theoretical_moments(CRASH, "BTC-USD")
    assert abs(calm.excess_kurtosis) < 0.1
    assert crash.excess_kurtosis > 5.0


def test_higher_beta_assets_carry_more_of_the_systemic_jump():
    """β enters the variance as β², so the loading ordering must survive into
    the moments — the "diversifier" is the one that falls furthest."""
    variances = [theoretical_moments(CRASH, a).variance for a in CRASH.asset_names]
    assert variances[0] < variances[1] < variances[2]
    means = [theoretical_moments(CRASH, a).mean for a in CRASH.asset_names]
    assert means[0] > means[1] > means[2]


def test_the_jump_intensity_multiplier_actually_scales_the_tail():
    def kurtosis_with(multiplier):
        spec = StressSpec(
            name="m",
            description="jump multiplier probe",
            assets=(AssetParams("A", 0.0, 0.4, JumpParams(10.0, -0.05, 0.03)),),
            correlation=np.eye(1),
            regime_switching=RegimeSwitching(
                regimes=(
                    RegimeParams("calm"),
                    RegimeParams("stress", jump_intensity_multiplier=multiplier),
                ),
                mean_duration_years=(0.3, 0.05),
            ),
        )
        return theoretical_moments(spec, "A").excess_kurtosis

    assert kurtosis_with(1.0) < kurtosis_with(4.0) < kurtosis_with(16.0)


# --- funding ----------------------------------------------------------------
def test_funding_mean_matches_the_regime_weighted_long_run_level(generated):
    """Exact, and independent of κ and ξ — see :func:`theoretical_funding_mean`."""
    for name in ("calm", "vol_regime", "crash", "funding_stress"):
        spec, paths = SCENARIOS[name], generated[name]
        for asset in spec.asset_names:
            rates = paths.funding_rates[:, :, paths.index_of(asset)]
            target = theoretical_funding_mean(spec, asset)
            error = rates.mean(axis=1).std(ddof=1) / math.sqrt(rates.shape[0])
            assert abs(rates.mean() - target) < SIGMA_BAND * error, name


def test_funding_stress_drives_the_mean_rate_negative():
    """The scenario's headline claim, in one number: the regime-weighted level
    is negative even though funding is positive most of the time."""
    assert theoretical_funding_mean(FUNDING_STRESS, "BTC-USD") < 0.0
    assert theoretical_funding_mean(CALM, "BTC-USD") > 0.0


def test_single_regime_funding_variance_matches_the_ar1_formula():
    """Measured on the tail of the path: the rate starts at a deterministic
    value, so its variance needs several reversion half-lives to fill in."""
    kappa, xi = 26.0, 0.6
    spec = StressSpec(
        name="f",
        description="single-regime funding probe",
        assets=(
            AssetParams(
                "A",
                0.0,
                0.4,
                funding=FundingParams(
                    long_run_rate=0.1, mean_reversion_per_year=kappa, vol_per_year=xi
                ),
            ),
        ),
        correlation=np.eye(1),
    )
    target = theoretical_funding_variance(spec, "A")
    dt = spec.dt
    persistence = 1.0 - kappa * dt
    assert target == pytest.approx(xi ** 2 * dt / (1.0 - persistence ** 2))

    paths = generate_paths(spec, 400, 900, MOMENT_SEED)
    burn_in = int(5.0 / (kappa * dt))  # five reversion time constants
    tail = paths.funding_rates[:, burn_in:, 0]
    assert tail.var() == pytest.approx(target, rel=0.05)
    assert tail.mean() == pytest.approx(0.1, abs=0.01)


def test_funding_variance_is_refused_for_switching_specs():
    with pytest.raises(ValueError, match="single-regime specs only"):
        theoretical_funding_variance(FUNDING_STRESS, "BTC-USD")


def test_funding_moments_are_zero_for_an_asset_without_funding():
    assert theoretical_funding_mean(PLAIN_DIFFUSION, "BTC-USD") == 0.0
    assert theoretical_funding_variance(PLAIN_DIFFUSION, "BTC-USD") == 0.0


# --- the estimators themselves ----------------------------------------------
def test_empirical_moments_recover_a_known_normal_sample():
    sample = np.random.default_rng(1).normal(0.3, 2.0, 2_000_000)
    measured = empirical_moments(sample)
    assert measured.mean == pytest.approx(0.3, abs=0.01)
    assert measured.variance == pytest.approx(4.0, abs=0.02)
    assert measured.skewness == pytest.approx(0.0, abs=0.01)
    assert measured.excess_kurtosis == pytest.approx(0.0, abs=0.02)


def test_batch_standard_error_of_a_mean_matches_the_textbook_formula():
    """A calibration check on the estimator itself: for i.i.d. draws the batch
    SE of the mean must agree with σ/√n."""
    block = np.random.default_rng(2).normal(0.0, 1.0, (400, 750))
    errors = batch_standard_errors(block, N_BATCHES)
    assert errors.mean == pytest.approx(1.0 / math.sqrt(block.size), rel=0.35)


def test_batch_standard_errors_reject_impossible_requests():
    block = np.zeros((10, 5))
    with pytest.raises(ValueError, match="at least 2 batches"):
        batch_standard_errors(block, 1)
    with pytest.raises(ValueError, match="as many paths"):
        batch_standard_errors(block, 20)
    with pytest.raises(ValueError, match=r"\(n_paths, n_steps\) block"):
        batch_standard_errors(np.zeros(10), 2)


def test_empirical_moments_need_a_sample():
    with pytest.raises(ValueError, match="at least 2 samples"):
        empirical_moments(np.array([1.0]))


def test_constant_series_have_zero_variance_and_no_shape():
    measured = empirical_moments(np.full(100, 0.5))
    assert measured.variance == 0.0
    assert measured.skewness == 0.0
    assert measured.excess_kurtosis == 0.0


def test_theoretical_moments_reject_an_unknown_asset():
    with pytest.raises(KeyError, match="no asset 'XRP-USD'"):
        theoretical_moments(CALM, "XRP-USD")


def test_a_two_asset_correlation_does_not_change_marginal_moments():
    """Marginals are marginals: correlation moves the joint distribution, and
    a moment target stated per asset must be blind to it."""
    assets = (AssetParams("A", 0.1, 0.5), AssetParams("B", 0.1, 0.5))
    independent = StressSpec(
        name="i", description="d", assets=assets, correlation=np.eye(2)
    )
    coupled = StressSpec(
        name="c",
        description="d",
        assets=assets,
        correlation=correlation_from_offdiagonals(2, uniform=0.9),
    )
    assert theoretical_moments(independent, "A") == theoretical_moments(coupled, "A")
