"""observatory.vol_regime: level/skew/term-slope against hand-computed values.

No reference implementation: level and skew are read straight off SVI's own
closed-form total variance and its derivative, so the oracle here is the
formula ``w(k) = a + b*(rho*(k-m) + sqrt((k-m)**2 + sigma**2))`` itself,
evaluated by hand at ``k=0`` and compared against what the module computes.
Term slope is checked against a pair of FLAT smiles, where implied vol at
each maturity is just the constant the slice was built with.
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

import numpy as np

from options_lab.arbitrage import ArbitrageError, check_arbitrage
from options_lab.vol_surface import SmileSlice, SurfaceFit, SVIParams, SVISlice, VolSurface

from observatory.vol_regime import vol_regime_features


def _fit(*slices) -> SurfaceFit:
    """Build a SurfaceFit the way fit_svi_surface would, without running the
    fitter -- these slices already have known parameters, so there is
    nothing to fit. ``slice_fits`` is left empty since vol_regime_features
    never reads it."""
    surface = VolSurface(slices=slices)
    return SurfaceFit(surface=surface, slice_fits=(), arbitrage=check_arbitrage(surface))


def _flat(vol: float, maturity: float, forward: float = 1.0) -> SmileSlice:
    return SmileSlice(maturity=maturity, vol_fn=lambda k, v=vol: np.full_like(k, v), forward=forward)


# Same parameters as tests/options_lab/test_vol_surface.py's _TRUE: a skewed
# but well-behaved equity-style smile.
_TRUE = SVIParams(a=0.04, b=0.10, rho=-0.40, m=0.0, sigma=0.20)


def test_level_and_skew_match_the_svi_closed_form_at_the_money():
    front = SVISlice(maturity=1.0, forward=100.0, params=_TRUE)
    fit = _fit(front)
    assert fit.arbitrage.is_arbitrage_free

    features = vol_regime_features(fit)

    w0 = _TRUE.a + _TRUE.b * _TRUE.sigma  # a + b*(rho*(0-m) + sqrt((0-m)**2+sigma**2)), m=0
    expected_level = math.sqrt(w0 / front.maturity)
    dw0 = _TRUE.b * _TRUE.rho  # b*(rho + (0-m)/sigma), m=0 -> x/sqrt(x**2+sigma**2) = 0
    expected_skew = dw0 / (2.0 * front.maturity * expected_level)

    assert features.level == pytest.approx(expected_level)
    assert features.skew == pytest.approx(expected_skew)
    assert features.skew < 0.0  # downside skew, matches rho < 0
    assert features.front_maturity == front.maturity
    assert math.isnan(features.term_slope)
    assert features.back_maturity is None


def test_skew_matches_a_linear_vol_function_derivative_exactly():
    """SmileSlice has no analytic derivative -- total_variance_derivatives
    falls back to central differences. For a LINEAR vol_fn, w(k) = vol(k)**2
    * T is an exact quadratic in k, so the central difference is exact (its
    truncation term is the third derivative, which is zero): skew must
    reproduce vol_fn's own slope at k=0, not merely approximate it.
    """
    slope = -0.05
    front = SmileSlice(maturity=0.5, vol_fn=lambda k: 0.30 + slope * k)
    fit = _fit(front)

    features = vol_regime_features(fit)

    assert features.level == pytest.approx(0.30)
    assert features.skew == pytest.approx(slope, abs=1e-8)


def test_term_slope_is_back_level_minus_front_level():
    front = _flat(0.30, maturity=0.25)
    back = _flat(0.24, maturity=1.00)
    fit = _fit(front, back)
    assert fit.arbitrage.is_arbitrage_free  # w rises with T even though vol falls

    features = vol_regime_features(fit)

    assert features.level == pytest.approx(0.30)
    assert features.term_slope == pytest.approx(0.24 - 0.30)
    assert features.term_slope < 0.0  # backwardation
    assert features.back_maturity == pytest.approx(1.00)


def test_term_slope_reads_the_front_and_back_slices_not_a_middle_one():
    front = _flat(0.30, maturity=0.25)
    middle = _flat(0.25, maturity=0.50)  # between front and back in total variance
    back = _flat(0.32, maturity=1.00)
    fit = _fit(front, middle, back)
    assert fit.arbitrage.is_arbitrage_free

    features = vol_regime_features(fit)

    assert features.term_slope == pytest.approx(0.32 - 0.30)


def test_single_slice_surface_yields_nan_term_slope_not_zero():
    fit = _fit(_flat(0.40, maturity=1.0))
    features = vol_regime_features(fit)
    assert math.isnan(features.term_slope)
    assert features.back_maturity is None


def test_arbitrage_flagged_surface_is_refused_not_silently_consumed():
    """A calendar crossing -- total variance falling from a shorter to a
    longer maturity -- must stop vol_regime_features cold, the same
    ArbitrageError fit_svi_surface(require_no_arbitrage=True) raises."""
    crossing = _fit(
        SmileSlice(maturity=0.25, vol_fn=lambda k: np.full_like(k, 0.45)),
        SmileSlice(maturity=1.00, vol_fn=lambda k: np.full_like(k, 0.18)),
    )
    assert not crossing.arbitrage.is_arbitrage_free

    with pytest.raises(ArbitrageError, match="calendar"):
        vol_regime_features(crossing)


def test_butterfly_flagged_surface_is_also_refused():
    """Same refusal path for the other arbitrage kind -- the Axel Vogt
    parameter set, a published example of a raw-SVI slice that passes the
    parameterisation's own sanity bound but is not butterfly-free."""
    vogt = SVIParams(a=-0.0410, b=0.1331, rho=0.3060, m=0.3586, sigma=0.4153)
    flagged = _fit(SVISlice(maturity=1.0, forward=1.0, params=vogt))
    assert not flagged.arbitrage.is_arbitrage_free

    with pytest.raises(ArbitrageError, match="butterfly"):
        vol_regime_features(flagged)
