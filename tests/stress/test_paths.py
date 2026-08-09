"""The generator's structural guarantees — the ones that are exact, not statistical.

Three of the four properties the charter asks for live here, and all three are
checked as *identities* rather than as moment comparisons, because an identity
that holds to the last bit cannot be satisfied by a generator that is merely
approximately right:

* **byte-identical under a repeated seed** — compared as raw bytes, not with a
  tolerance;
* **zero jumps reduces to plain diffusion** — the returned array is rebuilt
  from the published diffusion substream and the closed-form GBM increment,
  and compared for *exact* equality;
* **components are independent** — switching jumps on changes the returns only
  in the cells where a jump actually landed, and nowhere else.

The statistical properties (moments, correlation) are in ``test_moments.py``
and in the correlation tests at the bottom of this file, where the tolerance is
derived rather than chosen.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from stress import rng
from stress.params import (
    AssetParams,
    FundingParams,
    JumpParams,
    RegimeParams,
    RegimeSwitching,
    StressSpec,
    correlation_from_offdiagonals,
)
from stress.paths import StressPaths, generate_paths
from stress.scenarios import CALM, CRASH, PLAIN_DIFFUSION, VOL_REGIME

SEED = 4242


def _two_asset_spec(**overrides) -> StressSpec:
    base = dict(
        name="two_asset",
        description="two-asset fixture",
        assets=(
            AssetParams("A", drift_per_year=0.05, vol_per_year=0.40),
            AssetParams("B", drift_per_year=-0.02, vol_per_year=0.90),
        ),
        correlation=correlation_from_offdiagonals(2, uniform=0.30),
        steps_per_year=365.0,
    )
    base.update(overrides)
    return StressSpec(**base)


# --- reproducibility --------------------------------------------------------
def test_same_seed_gives_byte_identical_paths():
    first = generate_paths(CRASH, 40, 60, SEED)
    second = generate_paths(CRASH, 40, 60, SEED)
    for field in (
        "log_returns",
        "regimes",
        "funding_rates",
        "idio_jump_counts",
        "systemic_jump_counts",
    ):
        assert getattr(first, field).tobytes() == getattr(second, field).tobytes(), field


def test_a_different_seed_gives_different_paths():
    first = generate_paths(CRASH, 40, 60, SEED)
    second = generate_paths(CRASH, 40, 60, SEED + 1)
    assert first.log_returns.tobytes() != second.log_returns.tobytes()


def test_generated_arrays_are_read_only():
    paths = generate_paths(CALM, 5, 10, SEED)
    with pytest.raises(ValueError):
        paths.log_returns[0, 0, 0] = 0.0


# --- the exact reduction to plain diffusion ---------------------------------
def test_zero_jump_configuration_is_exactly_plain_diffusion():
    """No jumps, one regime ⇒ the returns ARE the closed-form GBM increment.

    Rebuilt here from the published diffusion substream and the textbook
    formula ``(μ − ½σ²)Δt + σ√Δt·L·ε`` — an independent expression of the same
    mathematics, not a call back into the generator. Exact equality: if the
    jump machinery contributed anything at all, even a rounding-scale term,
    this would fail.
    """
    spec = _two_asset_spec()
    paths = generate_paths(spec, 17, 23, SEED)

    dt = spec.dt
    epsilon = rng.substream(SEED, rng.DIFFUSION).standard_normal((17, 23, 2))
    chol = np.linalg.cholesky(np.asarray(spec.correlation))
    shocks = epsilon @ chol.T
    mu = np.array([0.05, -0.02])
    sigma = np.array([0.40, 0.90])
    expected = (mu - 0.5 * sigma ** 2) * dt + (sigma * math.sqrt(dt)) * shocks

    np.testing.assert_array_equal(paths.log_returns, expected)
    assert paths.idio_jump_counts.sum() == 0
    assert paths.systemic_jump_counts.sum() == 0


def test_zero_jump_paths_have_no_jumps_even_under_regime_switching():
    paths = generate_paths(VOL_REGIME, 50, 200, SEED)
    assert paths.idio_jump_counts.sum() == 0
    assert paths.systemic_jump_counts.sum() == 0


def test_turning_jumps_on_moves_returns_only_where_a_jump_landed():
    """Component independence, as an identity.

    Same seed, same everything, jumps switched on. The diffusion and regime
    substreams are untouched, so the two runs must agree *exactly* in every
    cell where no jump fired — which is what makes "zero jumps reduces to plain
    diffusion" a statement about the generator rather than about one
    configuration of it.
    """
    quiet = _two_asset_spec()
    loud = _two_asset_spec(
        assets=(
            AssetParams("A", 0.05, 0.40, JumpParams(60.0, -0.05, 0.02)),
            AssetParams("B", -0.02, 0.90, JumpParams(60.0, -0.05, 0.02), systemic_beta=1.3),
        ),
        systemic_jumps=JumpParams(40.0, -0.10, 0.03),
    )
    quiet_paths = generate_paths(quiet, 30, 120, SEED)
    loud_paths = generate_paths(loud, 30, 120, SEED)

    np.testing.assert_array_equal(quiet_paths.regimes, loud_paths.regimes)
    jumped = (loud_paths.idio_jump_counts > 0) | (
        loud_paths.systemic_jump_counts[:, :, None] > 0
    )
    assert jumped.any(), "fixture is meant to fire jumps"
    assert not jumped.all(), "fixture is meant to leave quiet cells too"
    np.testing.assert_array_equal(
        quiet_paths.log_returns[~jumped], loud_paths.log_returns[~jumped]
    )
    assert not np.array_equal(
        quiet_paths.log_returns[jumped], loud_paths.log_returns[jumped]
    )


def test_the_systemic_jump_hits_every_asset_in_the_same_step():
    """One event, all assets, scaled by β — the co-movement a covariance matrix
    estimated in calm markets does not contain."""
    spec = _two_asset_spec(
        assets=(
            AssetParams("A", 0.0, 0.0, systemic_beta=1.0),
            AssetParams("B", 0.0, 0.0, systemic_beta=1.4),
        ),
        systemic_jumps=JumpParams(120.0, -0.10, 0.03),
    )
    paths = generate_paths(spec, 25, 80, SEED)
    fired = paths.systemic_jump_counts > 0
    assert fired.any()

    # With no diffusion and no idiosyncratic jumps, every return is β × the
    # same common shock, so dividing it out must make the assets identical.
    scaled = paths.log_returns / np.array([1.0, 1.4])
    np.testing.assert_allclose(scaled[:, :, 0], scaled[:, :, 1], atol=1e-15)
    # And the quiet steps are exactly zero: no jump, no move.
    assert np.all(paths.log_returns[~fired] == 0.0)
    # β > 1 means the high-beta name falls further in a common event.
    assert paths.log_returns[fired][:, 1].mean() < paths.log_returns[fired][:, 0].mean()


def test_compensated_jumps_leave_the_price_drift_unchanged():
    """``compensate_jumps`` makes ``E[S_T] = S_0·e^{μT}`` regardless of jumps.

    The knob that separates 'fat tails' from 'lower mean'. Checked on the
    price, not the log return, because that is what the compensator is defined
    to fix.
    """
    mu, lam = 0.20, 30.0
    spec = _two_asset_spec(
        assets=(
            AssetParams("A", mu, 0.30, JumpParams(lam, -0.05, 0.02)),
            AssetParams("B", mu, 0.30, JumpParams(lam, -0.05, 0.02)),
        ),
        compensate_jumps=True,
    )
    paths = generate_paths(spec, 4000, 40, SEED)
    growth = np.exp(paths.log_returns.sum(axis=1))  # (n_paths, n_assets)
    horizon_years = 40 * spec.dt
    assert growth.mean() == pytest.approx(math.exp(mu * horizon_years), rel=0.01)

    uncompensated = generate_paths(_two_asset_spec(
        assets=spec.assets, compensate_jumps=False), 4000, 40, SEED)
    # Without the compensator the same jumps drag the drift down — that is the
    # default, and it is the honest one for a stress scenario.
    assert np.exp(uncompensated.log_returns.sum(axis=1)).mean() < growth.mean()


# --- regimes ----------------------------------------------------------------
def test_regime_shares_match_the_stationary_distribution():
    paths = generate_paths(CRASH, 300, 900, SEED)
    expected = CRASH.regime_switching.stationary(CRASH.dt)
    np.testing.assert_allclose(paths.regime_shares(), expected, atol=0.02)


def test_stress_regime_steps_are_more_volatile_than_calm_ones():
    paths = generate_paths(VOL_REGIME, 300, 900, SEED)
    calm_mask = paths.regimes == 0
    btc = paths.log_returns[:, :, 0]
    ratio = btc[~calm_mask].std() / btc[calm_mask].std()
    # The scenario says 3x. Measured on ~10% of cells, so a loose band; it is
    # here to catch a regime index applied to the wrong axis, not to re-measure
    # the multiplier (that is test_moments.py's job).
    assert 2.7 < ratio < 3.3


# --- correlation ------------------------------------------------------------
def test_cross_asset_correlation_matches_the_target_in_each_regime():
    """Correlation is conditioned on the regime, so it is measured that way.

    Pooling across regimes would measure a mixture — and a mixture of a 0.75
    and a 0.95 correlation is neither, which is exactly the mistake this
    package exists to stop the allocator making.
    """
    paths = generate_paths(VOL_REGIME, 400, 800, SEED)
    for index, regime in enumerate(VOL_REGIME.regime_switching.regimes):
        mask = paths.regimes == index
        sample = paths.log_returns[mask]  # (n_cells, n_assets)
        assert sample.shape[0] > 20_000
        measured = np.corrcoef(sample, rowvar=False)
        target = np.asarray(VOL_REGIME.correlation_in(regime))
        # SE of a sample correlation is ~(1-ρ²)/√n; with n > 20k that is under
        # 0.005, so 0.02 is a four-plus-sigma band.
        np.testing.assert_allclose(measured, target, atol=0.02)


def test_correlation_would_be_wrong_if_the_override_were_ignored():
    # Guards the assertion above from being vacuous: the two targets differ by
    # far more than the tolerance the previous test allows.
    calm = np.asarray(VOL_REGIME.correlation)
    stress = np.asarray(VOL_REGIME.regime_switching.regimes[1].correlation_override)
    assert np.abs(calm - stress).max() > 0.15


# --- funding ----------------------------------------------------------------
def test_assets_without_a_funding_leg_carry_zero_funding():
    paths = generate_paths(PLAIN_DIFFUSION, 10, 50, SEED)
    assert np.all(paths.funding_rates == 0.0)
    np.testing.assert_array_equal(paths.net_log_returns(), paths.log_returns)


def test_funding_costs_a_long_on_average_in_calm():
    paths = generate_paths(CALM, 200, 200, SEED)
    # The rate is an OU process around +0.1095 with a ~0.08 stationary spread,
    # so it dips below zero perhaps a tenth of the time — funding genuinely
    # does flip sign in benign markets. What must hold is the level and the
    # netting identity, not a sign on every cell.
    assert paths.funding_rates.mean() == pytest.approx(0.1095, abs=0.01)
    np.testing.assert_allclose(
        paths.net_log_returns(), paths.log_returns - paths.funding_rates * paths.dt, atol=0
    )
    assert paths.net_log_returns().mean() < paths.log_returns.mean()


def test_funding_inverts_in_the_stressed_regime():
    from stress.scenarios import FUNDING_STRESS

    paths = generate_paths(FUNDING_STRESS, 400, 900, SEED)
    inversion = paths.regimes == 1
    calm_rate = paths.funding_rates[:, :, 0][~inversion].mean()
    stressed_rate = paths.funding_rates[:, :, 0][inversion].mean()
    assert calm_rate > 0.0
    assert stressed_rate < 0.0
    # Mean reversion has a ~10-day half-life against a ~20-day regime, so the
    # rate reaches most of the way to the -1.095 target but not all of it.
    assert stressed_rate < -0.4


def test_funding_shock_correlation_is_honoured():
    spec = _two_asset_spec(
        assets=(
            AssetParams(
                "A",
                0.0,
                0.4,
                funding=FundingParams(
                    long_run_rate=0.1,
                    mean_reversion_per_year=26.0,
                    vol_per_year=0.6,
                    shock_correlation=0.8,
                ),
            ),
            AssetParams("B", 0.0, 0.4),
        ),
    )
    paths = generate_paths(spec, 200, 400, SEED)
    changes = np.diff(paths.funding_rates[:, :, 0], axis=1).ravel()
    returns = paths.log_returns[:, 1:, 0].ravel()
    # The funding INNOVATION is 0.8-correlated with the price shock; the
    # observed correlation of the *change* is diluted by the mean-reversion
    # pull, so this checks the sign and that it is strongly positive rather
    # than pinning 0.8 exactly.
    assert np.corrcoef(changes, returns)[0, 1] > 0.6


def test_zero_funding_correlation_leaves_funding_and_price_independent():
    paths = generate_paths(CALM, 300, 400, SEED)  # CALM sets rho = 0
    changes = np.diff(paths.funding_rates[:, :, 0], axis=1).ravel()
    returns = paths.log_returns[:, 1:, 0].ravel()
    assert abs(np.corrcoef(changes, returns)[0, 1]) < 0.02


# --- derived views ----------------------------------------------------------
def test_prices_are_positive_and_compound_the_log_returns():
    paths = generate_paths(CRASH, 20, 50, SEED)
    prices = paths.prices()
    assert np.all(prices > 0.0)
    np.testing.assert_allclose(
        prices[:, -1, :],
        np.array(paths.initial_prices) * np.exp(paths.log_returns.sum(axis=1)),
        rtol=1e-12,
    )


def test_terminal_simple_returns_are_never_below_minus_one():
    paths = generate_paths(CRASH, 500, 90, SEED)
    matrix = paths.terminal_simple_returns()
    assert matrix.shape == (500, 3)
    assert np.all(matrix > -1.0)


def test_terminal_returns_respect_the_horizon():
    paths = generate_paths(CALM, 10, 40, SEED)
    np.testing.assert_allclose(
        paths.terminal_simple_returns(horizon_steps=7),
        np.expm1(paths.log_returns[:, :7, :].sum(axis=1)),
    )
    with pytest.raises(ValueError, match=r"horizon_steps must be in \[1, 40\]"):
        paths.terminal_simple_returns(horizon_steps=41)


def test_net_of_funding_terminal_returns_differ_from_gross():
    paths = generate_paths(CALM, 50, 90, SEED)
    gross = paths.terminal_simple_returns()
    net = paths.terminal_simple_returns(net_of_funding=True)
    assert np.all(net < gross)


def test_index_of_reports_the_available_assets():
    paths = generate_paths(CALM, 2, 2, SEED)
    assert paths.index_of("ETH-USD") == 1
    with pytest.raises(KeyError, match="no asset 'DOGE'"):
        paths.index_of("DOGE")


def test_metadata_survives_generation():
    paths = generate_paths(CRASH, 3, 4, 99)
    assert paths.scenario == "crash"
    assert paths.assets == CRASH.asset_names
    assert paths.regime_names == ("calm", "stress")
    assert paths.seed == 99
    assert (paths.n_paths, paths.n_steps, paths.n_assets) == (3, 4, 3)
    assert paths.dt == pytest.approx(1.0 / 365.0)
    assert isinstance(paths, StressPaths)


@pytest.mark.parametrize("n_paths, n_steps", [(0, 5), (5, 0), (-1, 5)])
def test_degenerate_sizes_are_rejected(n_paths, n_steps):
    with pytest.raises(ValueError, match="must both be >= 1"):
        generate_paths(CALM, n_paths, n_steps, SEED)


def test_hourly_and_daily_steps_agree_on_annualized_vol():
    """``steps_per_year`` is the only place the step size is stated, so the
    same scenario must mean the same thing at a different resolution."""
    daily = generate_paths(_two_asset_spec(), 200, 365, SEED)
    hourly = generate_paths(_two_asset_spec(steps_per_year=8760.0), 200, 8760, SEED)
    daily_vol = daily.log_returns[:, :, 0].std() * math.sqrt(365)
    hourly_vol = hourly.log_returns[:, :, 0].std() * math.sqrt(8760)
    assert daily_vol == pytest.approx(0.40, rel=0.02)
    assert hourly_vol == pytest.approx(0.40, rel=0.02)
