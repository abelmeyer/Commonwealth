"""SVI slice/surface fitting tests.

No reference library: the oracle for a calibration is a surface whose
parameters we chose ourselves, sampled and fed back through the fitter. That
makes the acceptance criterion "did it recover the answer we planted", which
is a stronger statement than "did it agree with another implementation".
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

import numpy as np

from options_lab.arbitrage import ArbitrageError, check_arbitrage
from options_lab.vol_surface import (
    SliceQuotes,
    SmileSlice,
    SVIParams,
    SVISlice,
    VolSurface,
    fit_svi_slice,
    fit_svi_surface,
    quotes_from_slice,
)

_FORWARD = 100.0
_STRIKES = _FORWARD * np.exp(np.linspace(-0.6, 0.6, 21))

# A skewed but entirely well-behaved equity-style smile: variance floor of 4%,
# wings opening up, downside skew.
_TRUE = SVIParams(a=0.04, b=0.10, rho=-0.40, m=0.0, sigma=0.20)


def _slice(params: SVIParams = _TRUE, maturity: float = 1.0) -> SVISlice:
    return SVISlice(maturity=maturity, forward=_FORWARD, params=params)


def test_fit_recovers_the_parameters_it_was_generated_from():
    """Exact data, so the fit has a zero-residual optimum to find and must find it."""
    quotes = quotes_from_slice(_slice(), _STRIKES, forward=_FORWARD)
    fit = fit_svi_slice(quotes)

    assert fit.converged
    assert fit.vol_rmse < 1e-10
    for fitted, expected in zip(fit.slice.params.as_tuple(), _TRUE.as_tuple()):
        assert fitted == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize(
    "params",
    [
        SVIParams(a=0.04, b=0.10, rho=-0.40, m=0.0, sigma=0.20),
        SVIParams(a=0.01, b=0.25, rho=-0.75, m=0.12, sigma=0.10),  # steep downside skew
        SVIParams(a=0.09, b=0.02, rho=0.30, m=-0.05, sigma=0.60),  # nearly flat, upside skew
        SVIParams(a=0.0, b=0.15, rho=0.0, m=0.0, sigma=0.35),      # symmetric, zero floor
    ],
)
def test_fit_reproduces_the_smile_across_shapes(params):
    """Parameters can be non-identifiable at the edges; the CURVE never is.

    Raw SVI is not a one-to-one parameterisation of the curves it can draw —
    a nearly flat smile, for instance, is matched almost as well by many
    ``(b, sigma)`` pairs. Asserting on the fitted volatilities rather than the
    fitted parameters tests the thing that is actually determined and that
    callers actually use.
    """
    quotes = quotes_from_slice(_slice(params), _STRIKES, forward=_FORWARD)
    fit = fit_svi_slice(quotes)
    assert fit.vol_rmse < 1e-6

    k = np.linspace(-0.8, 0.8, 81)
    assert np.allclose(fit.slice.implied_vol(k), _slice(params).implied_vol(k), atol=1e-5)


def test_fit_is_robust_to_quote_noise():
    """Half a vol point of noise on each quote must not move the fit by more than that."""
    truth = _slice()
    clean = quotes_from_slice(truth, _STRIKES, forward=_FORWARD)
    noise = np.random.default_rng(20260809).normal(scale=0.005, size=clean.implied_vols.shape)
    noisy = SliceQuotes(
        maturity=clean.maturity,
        forward=clean.forward,
        strikes=clean.strikes,
        implied_vols=clean.implied_vols + noise,
    )

    fit = fit_svi_slice(noisy)
    assert fit.vol_rmse < 0.01
    k = clean.log_moneyness
    # Least squares averages the noise down, so the fitted curve should sit
    # closer to the truth than the individual quotes do.
    assert float(np.max(np.abs(fit.slice.implied_vol(k) - truth.implied_vol(k)))) < 0.005


def test_weights_move_the_fit_towards_the_weighted_quotes():
    """A quote weighted 1000x must be matched more closely than when it is weighted 1x."""
    quotes = quotes_from_slice(_slice(), _STRIKES, forward=_FORWARD)
    vols = quotes.implied_vols.copy()
    outlier = len(vols) // 4
    vols[outlier] += 0.05

    weights = np.ones_like(vols)
    unweighted = fit_svi_slice(
        SliceQuotes(quotes.maturity, quotes.forward, quotes.strikes, vols, weights)
    )
    weights = weights.copy()
    weights[outlier] = 1000.0
    weighted = fit_svi_slice(
        SliceQuotes(quotes.maturity, quotes.forward, quotes.strikes, vols, weights)
    )

    k = quotes.log_moneyness[outlier]
    assert abs(weighted.slice.implied_vol(k) - vols[outlier]) < abs(
        unweighted.slice.implied_vol(k) - vols[outlier]
    )


def test_fit_never_produces_negative_variance():
    """The constraint the projection exists to enforce, on data that provokes it.

    Quotes that fall towards a near-zero vol at one strike push the
    unconstrained least squares towards a negative asymptote ``a``; the
    projection onto ``0 <= a`` and ``|d| <= c`` is what keeps the result a
    variance curve. A violation here would be silent in the fit and fatal in
    the arbitrage check, which cannot evaluate ``g`` at negative ``w``.
    """
    strikes = _FORWARD * np.exp(np.linspace(-0.5, 0.5, 15))
    vols = np.full(strikes.shape, 0.30)
    vols[len(vols) // 2] = 0.01
    fit = fit_svi_slice(SliceQuotes(0.5, _FORWARD, strikes, vols))

    assert fit.slice.params.min_total_variance >= 0.0
    assert float(np.min(fit.slice.total_variance(np.linspace(-3.0, 3.0, 601)))) >= 0.0


def test_slice_quotes_reject_an_under_determined_chain():
    with pytest.raises(ValueError, match="five parameters"):
        SliceQuotes(1.0, _FORWARD, np.array([90.0, 100.0, 110.0]), np.array([0.2, 0.19, 0.2]))


def test_slice_quotes_reject_mismatched_inputs():
    with pytest.raises(ValueError, match="matching 1-D arrays"):
        SliceQuotes(1.0, _FORWARD, _STRIKES, np.full(5, 0.2))


@pytest.mark.parametrize(
    "kwargs,message",
    [
        (dict(a=0.04, b=-0.1, rho=0.0, m=0.0, sigma=0.2), "b must be non-negative"),
        (dict(a=0.04, b=0.1, rho=1.0, m=0.0, sigma=0.2), "rho must lie strictly inside"),
        (dict(a=0.04, b=0.1, rho=0.0, m=0.0, sigma=0.0), "sigma must be positive"),
        (dict(a=-0.5, b=0.1, rho=0.0, m=0.0, sigma=0.2), "minimum total variance"),
    ],
)
def test_svi_params_reject_impossible_values(kwargs, message):
    with pytest.raises(ValueError, match=message):
        SVIParams(**kwargs)


def test_svi_derivatives_agree_with_finite_differences():
    """The analytic w' and w'' are the fast path in the arbitrage check; they must be right."""
    params = SVIParams(a=0.03, b=0.18, rho=-0.55, m=0.08, sigma=0.25)
    k = np.linspace(-1.0, 1.0, 51)
    h = 1e-5
    up, down, mid = params.total_variance(k + h), params.total_variance(k - h), params.total_variance(k)

    assert np.allclose(params.d_total_variance(k), (up - down) / (2 * h), atol=1e-8)
    assert np.allclose(params.d2_total_variance(k), (up - 2 * mid + down) / (h * h), atol=1e-5)


# ---------------------------------------------------------------------------
# Surface container
# ---------------------------------------------------------------------------


def _term_structure() -> VolSurface:
    """Three maturities with total variance rising in T — a legitimate surface."""
    return VolSurface(
        slices=(
            _slice(SVIParams(a=0.010, b=0.05, rho=-0.4, m=0.0, sigma=0.15), maturity=0.25),
            _slice(SVIParams(a=0.020, b=0.08, rho=-0.4, m=0.0, sigma=0.18), maturity=0.50),
            _slice(SVIParams(a=0.045, b=0.12, rho=-0.4, m=0.0, sigma=0.20), maturity=1.00),
        )
    )


def test_surface_sorts_its_slices_and_rejects_duplicate_maturities():
    surface = VolSurface(
        slices=(_slice(maturity=1.0), _slice(maturity=0.25), _slice(maturity=0.5))
    )
    assert surface.maturities == (0.25, 0.5, 1.0)

    with pytest.raises(ValueError, match="duplicate maturities"):
        VolSurface(slices=(_slice(maturity=0.5), _slice(maturity=0.5)))


def test_surface_interpolation_is_exact_on_the_quoted_maturities():
    surface = _term_structure()
    k = np.linspace(-0.5, 0.5, 11)
    for slice_ in surface.slices:
        assert np.allclose(
            surface.total_variance(k, slice_.maturity), slice_.total_variance(k), rtol=0, atol=0
        )


def test_surface_interpolation_preserves_the_calendar_ordering():
    """Interpolating linearly in total variance cannot invent a calendar arbitrage.

    A convex combination of two ordered slices is ordered with respect to both,
    so if the quoted slices pass the calendar check then so does every
    maturity between them. This is the property that motivated interpolating
    variance instead of volatility, so it is worth asserting rather than
    assuming.
    """
    surface = _term_structure()
    k = np.linspace(-1.0, 1.0, 41)
    maturities = np.linspace(0.25, 1.0, 25)
    previous = surface.total_variance(k, maturities[0])
    for maturity in maturities[1:]:
        current = surface.total_variance(k, maturity)
        assert np.all(current >= previous - 1e-15)
        previous = current


def test_surface_refuses_to_extrapolate():
    surface = _term_structure()
    for maturity in (0.1, 2.0):
        with pytest.raises(ValueError, match="does not extrapolate"):
            surface.total_variance(np.array([0.0]), maturity)


def test_surface_needs_at_least_one_slice():
    with pytest.raises(ValueError, match="at least one slice"):
        VolSurface(slices=())


# ---------------------------------------------------------------------------
# Fit + check, end to end
# ---------------------------------------------------------------------------


def _quotes_from_surface(surface: VolSurface) -> list[SliceQuotes]:
    return [quotes_from_slice(s, _STRIKES, forward=_FORWARD) for s in surface.slices]


def test_fit_surface_reproduces_a_clean_surface_and_certifies_it():
    truth = _term_structure()
    fit = fit_svi_surface(_quotes_from_surface(truth))

    assert fit.vol_rmse < 1e-8
    assert fit.is_arbitrage_free, fit.arbitrage.summary()
    assert fit.surface.maturities == truth.maturities


def test_fit_surface_always_attaches_a_verdict():
    """The report is not optional — a caller cannot end up with an unchecked surface."""
    fit = fit_svi_surface(_quotes_from_surface(_term_structure()))
    assert fit.arbitrage.n_points_checked > 0
    assert check_arbitrage(fit.surface).is_arbitrage_free


def test_fit_surface_raises_on_arbitrageable_quotes_when_asked_to():
    """Quotes that cross in maturity produce a surface that says so.

    Slices are fitted independently, so a market whose own quotes have a
    shorter expiry carrying more total variance than a longer one comes
    straight through the fitter. That is deliberate: the check is meant to
    detect the condition, not to be structurally incapable of failing.
    """
    crossing = [
        quotes_from_slice(
            SmileSlice(maturity=0.25, vol_fn=lambda k: np.full_like(k, 0.45), forward=_FORWARD),
            _STRIKES, forward=_FORWARD,
        ),
        quotes_from_slice(
            SmileSlice(maturity=1.00, vol_fn=lambda k: np.full_like(k, 0.18), forward=_FORWARD),
            _STRIKES, forward=_FORWARD,
        ),
    ]
    permissive = fit_svi_surface(crossing)
    assert not permissive.is_arbitrage_free
    assert permissive.arbitrage.of_kind("calendar")

    with pytest.raises(ArbitrageError, match="calendar"):
        fit_svi_surface(crossing, require_no_arbitrage=True)


def test_fit_surface_rejects_an_empty_quote_list():
    with pytest.raises(ValueError, match="at least one slice"):
        fit_svi_surface([])


def test_quotes_round_trip_through_log_moneyness():
    quotes = quotes_from_slice(_slice(), _STRIKES, forward=_FORWARD)
    assert np.allclose(_FORWARD * np.exp(quotes.log_moneyness), _STRIKES)
    assert np.allclose(
        quotes.total_variance, quotes.implied_vols ** 2 * quotes.maturity
    )
    assert quotes.implied_vols[len(quotes.implied_vols) // 2] == pytest.approx(
        math.sqrt(_TRUE.total_variance(np.array([0.0]))[0] / 1.0)
    )
