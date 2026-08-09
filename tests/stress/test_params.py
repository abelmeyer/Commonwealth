"""Parameter validation: a malformed scenario must fail loudly at construction.

A stress scenario is a pre-registration artifact. The failure mode this file
guards against is a scenario that *looks* fine, generates paths without
complaint, and quietly means something other than what its author wrote — a
non-PSD correlation matrix silently repaired, a funding override naming a
regime that does not exist, a negative jump intensity. Every one of those is an
error here rather than a surprise in a CVaR three modules later.
"""
from __future__ import annotations

import numpy as np
import pytest

from stress.params import (
    AssetParams,
    FundingParams,
    JumpParams,
    RegimeParams,
    RegimeSwitching,
    StressSpec,
    annualized_funding_rate,
    correlation_from_offdiagonals,
    equal_weights,
    uniform_correlation,
)


def _spec(**overrides) -> StressSpec:
    base = dict(
        name="t",
        description="a test scenario",
        assets=(AssetParams("A", vol_per_year=0.4), AssetParams("B", vol_per_year=0.6)),
        correlation=correlation_from_offdiagonals(2, uniform=0.5),
    )
    base.update(overrides)
    return StressSpec(**base)


# --- jumps ------------------------------------------------------------------
def test_jump_raw_moments_match_the_normal_moment_formulas():
    jumps = JumpParams(intensity_per_year=3.0, mean_log_size=-0.1, stdev_log_size=0.2)
    m, d = -0.1, 0.2
    assert jumps.raw_moment(1) == pytest.approx(m)
    assert jumps.raw_moment(2) == pytest.approx(m ** 2 + d ** 2)
    assert jumps.raw_moment(3) == pytest.approx(m ** 3 + 3 * m * d ** 2)
    assert jumps.raw_moment(4) == pytest.approx(m ** 4 + 6 * m ** 2 * d ** 2 + 3 * d ** 4)


def test_jump_raw_moments_match_a_monte_carlo_draw():
    # An independent check of the algebra above: the closed form must agree
    # with sampling the same normal.
    jumps = JumpParams(1.0, mean_log_size=-0.1, stdev_log_size=0.2)
    sample = np.random.default_rng(0).normal(-0.1, 0.2, 2_000_000)
    for order in (1, 2, 3, 4):
        assert jumps.raw_moment(order) == pytest.approx(
            float((sample ** order).mean()), abs=5e-4
        )


def test_jump_loading_scales_the_moments_as_a_power():
    jumps = JumpParams(1.0, mean_log_size=-0.1, stdev_log_size=0.2)
    for order in (1, 2, 3, 4):
        assert jumps.raw_moment(order, loading=1.4) == pytest.approx(
            (1.4 ** order) * jumps.raw_moment(order)
        )


def test_jump_compensator_is_the_martingale_correction():
    jumps = JumpParams(1.0, mean_log_size=-0.1, stdev_log_size=0.2)
    assert jumps.compensator() == pytest.approx(np.exp(-0.1 + 0.5 * 0.04) - 1.0)


def test_no_jump_configuration_is_off():
    assert JumpParams.none().is_off
    assert not JumpParams(1.0, 0.0, 0.1).is_off


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(intensity_per_year=-1.0), "intensity_per_year must be >= 0"),
        (dict(intensity_per_year=1.0, stdev_log_size=-0.1), "stdev_log_size must be >= 0"),
        (dict(intensity_per_year=float("nan")), "must be finite"),
    ],
)
def test_jump_params_reject_nonsense(kwargs, message):
    with pytest.raises(ValueError, match=message):
        JumpParams(**kwargs)


def test_raw_moment_beyond_fourth_order_is_refused():
    with pytest.raises(ValueError, match="orders 1..4"):
        JumpParams(1.0, 0.0, 0.1).raw_moment(5)


# --- correlation ------------------------------------------------------------
def test_correlation_helper_builds_a_symmetric_unit_diagonal_matrix():
    matrix = correlation_from_offdiagonals(3, uniform=0.6, pairs={(0, 2): 0.1})
    np.testing.assert_allclose(np.diag(matrix), 1.0)
    np.testing.assert_allclose(matrix, matrix.T)
    assert matrix[0, 2] == matrix[2, 0] == 0.1
    assert matrix[0, 1] == 0.6


def test_correlation_helper_refuses_to_touch_the_diagonal():
    with pytest.raises(ValueError, match="cannot override the diagonal"):
        correlation_from_offdiagonals(2, pairs={(1, 1): 0.5})


def test_non_positive_definite_correlation_is_rejected_not_repaired():
    # A "correlation matrix" no joint distribution can have. Nudging its
    # eigenvalues would let a scenario mean something its author never wrote.
    broken = np.array([[1.0, 0.9, -0.9], [0.9, 1.0, 0.9], [-0.9, 0.9, 1.0]])
    with pytest.raises(ValueError, match="not positive definite"):
        _spec(
            assets=tuple(AssetParams(n) for n in "ABC"),
            correlation=broken,
        )


@pytest.mark.parametrize(
    "matrix, message",
    [
        (np.array([[1.0, 0.5], [0.4, 1.0]]), "symmetric"),
        (np.array([[1.0, 0.5], [0.5, 0.9]]), "unit diagonal"),
        (np.eye(3), "must be 2x2"),
    ],
)
def test_correlation_shape_and_form_are_enforced(matrix, message):
    with pytest.raises(ValueError, match=message):
        _spec(correlation=matrix)


def test_a_regime_correlation_override_is_validated_too():
    with pytest.raises(ValueError, match="correlation_override for regime 'stress'"):
        _spec(
            regime_switching=RegimeSwitching(
                regimes=(
                    RegimeParams("calm"),
                    RegimeParams("stress", correlation_override=np.eye(3)),
                ),
                mean_duration_years=(0.3, 0.05),
            )
        )


def test_uniform_correlation_is_equicorrelated():
    np.testing.assert_allclose(
        uniform_correlation(3, 0.4),
        [[1.0, 0.4, 0.4], [0.4, 1.0, 0.4], [0.4, 0.4, 1.0]],
    )


# --- regimes ----------------------------------------------------------------
def test_regime_names_must_be_unique():
    with pytest.raises(ValueError, match="regime names must be unique"):
        RegimeSwitching(
            regimes=(RegimeParams("calm"), RegimeParams("calm")),
            mean_duration_years=(0.3, 0.05),
        )


def test_regime_count_must_match_duration_count():
    with pytest.raises(ValueError, match="one entry per regime"):
        RegimeSwitching(regimes=(RegimeParams("calm"),), mean_duration_years=(0.3, 0.05))


def test_unknown_initial_regime_is_rejected():
    with pytest.raises(ValueError, match="initial_regime 'boom'"):
        RegimeSwitching(
            regimes=(RegimeParams("calm"),), mean_duration_years=(0.3,), initial_regime="boom"
        )


def test_pinned_initial_regime_gives_a_point_mass():
    switching = RegimeSwitching(
        regimes=(RegimeParams("calm"), RegimeParams("stress")),
        mean_duration_years=(0.3, 0.05),
        initial_regime="stress",
    )
    np.testing.assert_array_equal(switching.initial_distribution(1 / 365), [0.0, 1.0])


def test_default_initial_distribution_is_stationary():
    switching = RegimeSwitching(
        regimes=(RegimeParams("calm"), RegimeParams("stress")),
        mean_duration_years=(0.3, 0.05),
    )
    np.testing.assert_allclose(
        switching.initial_distribution(1 / 365), switching.stationary(1 / 365)
    )


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(name="", vol_multiplier=1.0), "needs a name"),
        (dict(name="x", vol_multiplier=0.0), "vol_multiplier must be > 0"),
        (dict(name="x", jump_intensity_multiplier=-1.0), "jump_intensity_multiplier must be >= 0"),
    ],
)
def test_regime_params_reject_nonsense(kwargs, message):
    with pytest.raises(ValueError, match=message):
        RegimeParams(**kwargs)


# --- funding ----------------------------------------------------------------
def test_annualized_funding_rate_scales_linearly():
    assert annualized_funding_rate(0.0001, 1095.0) == pytest.approx(0.1095)
    with pytest.raises(ValueError, match="intervals_per_year must be > 0"):
        annualized_funding_rate(0.0001, 0.0)


def test_funding_regime_override_selects_the_stressed_level():
    funding = FundingParams(
        long_run_rate=0.1,
        mean_reversion_per_year=10.0,
        vol_per_year=0.2,
        regime_overrides={"stress": -1.0},
    )
    assert funding.long_run_rate_in("calm") == 0.1
    assert funding.long_run_rate_in("stress") == -1.0


def test_funding_override_naming_an_unknown_regime_is_rejected():
    funding = FundingParams(
        long_run_rate=0.1,
        mean_reversion_per_year=10.0,
        vol_per_year=0.2,
        regime_overrides={"typo": -1.0},
    )
    with pytest.raises(ValueError, match="name unknown regimes"):
        _spec(assets=(AssetParams("A", funding=funding),), correlation=np.eye(1))


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(mean_reversion_per_year=0.0), "must be > 0"),
        (dict(mean_reversion_per_year=5.0, vol_per_year=-1.0), "vol_per_year must be >= 0"),
        (dict(mean_reversion_per_year=5.0, shock_correlation=1.5), r"\[-1, 1\]"),
    ],
)
def test_funding_params_reject_nonsense(kwargs, message):
    kwargs.setdefault("vol_per_year", 0.2)
    with pytest.raises(ValueError, match=message):
        FundingParams(long_run_rate=0.0, **kwargs)


# --- spec -------------------------------------------------------------------
def test_a_scenario_without_a_description_is_rejected():
    with pytest.raises(ValueError, match="unexplained stress path"):
        _spec(description="")


def test_asset_names_must_be_unique():
    with pytest.raises(ValueError, match="asset names must be unique"):
        _spec(assets=(AssetParams("A"), AssetParams("A")))


def test_index_of_reports_the_available_assets():
    with pytest.raises(KeyError, match="no asset 'Z'"):
        _spec().index_of("Z")


def test_spec_arrays_are_read_only():
    spec = _spec()
    with pytest.raises(ValueError):
        spec.correlation[0, 1] = 0.99


def test_describe_states_every_scenario_parameter():
    spec = _spec(
        assets=(
            AssetParams(
                "A",
                vol_per_year=0.37,
                idiosyncratic_jumps=JumpParams(3.0, -0.11, 0.22),
                systemic_beta=1.23,
                funding=FundingParams(0.19, 11.0, 0.29, regime_overrides={"stress": -0.77}),
            ),
            AssetParams("B", vol_per_year=0.41),
        ),
        systemic_jumps=JumpParams(4.0, -0.13, 0.07),
        regime_switching=RegimeSwitching(
            regimes=(RegimeParams("calm"), RegimeParams("stress", vol_multiplier=2.5)),
            mean_duration_years=(0.3, 0.05),
        ),
    )
    described = spec.describe()
    for value in ("0.37", "3", "-0.11", "0.22", "1.23", "0.19", "-0.77", "-0.13", "2.5"):
        assert value in described, "describe() omitted {}".format(value)
    assert "stationary_share" in described


def test_equal_weights_sum_to_one():
    weights = equal_weights(4)
    assert weights.sum() == pytest.approx(1.0)
    assert np.all(weights == 0.25)
