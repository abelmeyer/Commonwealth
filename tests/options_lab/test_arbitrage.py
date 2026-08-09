"""Arbitrage-check tests: known-arbitrage surfaces in, detection out.

QuantLib is the oracle for PRICING (``test_quantlib_validation_grid.py``) but
deliberately not for this. There is no reference implementation to defer to
here, and there does not need to be: the conditions are definitions, so a
surface can be constructed to violate one on purpose and the check either
finds it or the check is wrong. Three independent kinds of evidence:

1. Surfaces built to be arbitrageable — a literature-documented SVI parameter
   set, a vol spike, a term structure that crosses — must be flagged, in the
   right place and of the right kind.
2. Surfaces built to be clean must pass, so the check is not simply pessimistic.
3. The butterfly criterion is cross-validated against first principles:
   ``g(k) < 0`` must coincide with call prices that are not convex in strike,
   computed independently by differencing Black prices.
"""
from __future__ import annotations

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

import numpy as np

from options_lab.arbitrage import (
    ArbitrageError,
    ArbitrageReport,
    butterfly_g,
    butterfly_violations,
    calendar_violations,
    check_arbitrage,
    risk_neutral_density,
)
from options_lab.black_scholes import normalized_call_price
from options_lab.vol_surface import SmileSlice, SVIParams, SVISlice, VolSurface

_K = np.linspace(-1.5, 1.5, 301)


def _flat(vol: float, maturity: float) -> SmileSlice:
    return SmileSlice(maturity=maturity, vol_fn=lambda k, v=vol: np.full_like(k, v))


# The Axel Vogt parameter set, reproduced in Gatheral & Jacquier (2014),
# "Arbitrage-free SVI volatility surfaces", as their worked example of a raw
# SVI slice that looks entirely reasonable — smooth, positive variance
# everywhere, plausible skew — and yet admits butterfly arbitrage. Using a
# published example rather than one tuned here means the check is being tested
# against an answer that was fixed before the check existed.
_VOGT = SVIParams(a=-0.0410, b=0.1331, rho=0.3060, m=0.3586, sigma=0.4153)


# ---------------------------------------------------------------------------
# Butterfly
# ---------------------------------------------------------------------------


def test_vogt_slice_is_flagged_for_butterfly_arbitrage():
    slice_ = SVISlice(maturity=1.0, forward=1.0, params=_VOGT)
    assert slice_.params.min_total_variance > 0.0, "the point of this example is that w > 0"

    report = check_arbitrage(VolSurface(slices=(slice_,)))
    assert not report.is_arbitrage_free
    assert report.of_kind("butterfly")
    assert not report.of_kind("calendar"), "a single-maturity surface has no calendar condition"

    worst = report.worst
    assert worst is not None
    assert worst.value < -1e-3, "a documented arbitrage should be far below the noise floor"
    # Gatheral & Jacquier locate this slice's negative-density region on the
    # upside wing; pinning the location catches a check that fires everywhere.
    assert 0.3 < worst.log_moneyness < 1.3


def test_a_local_vol_spike_creates_and_is_caught_as_butterfly_arbitrage():
    """A bump in the smile at one strike prices that strike above its neighbours' average.

    The call price at the bump is then higher than the midpoint of the calls
    either side of it, so a long butterfly spread struck around it costs
    negative money. This is the most direct way a fitted surface goes wrong on
    real quotes — one stale or wide mid pulling a knot upward — so it is worth
    testing separately from the parametric example.
    """
    bumped = SmileSlice(
        maturity=0.5,
        vol_fn=lambda k: 0.20 + 0.10 * np.exp(-(k ** 2) / (2 * 0.05 ** 2)),
    )
    violations = butterfly_violations(bumped, _K)
    assert violations
    assert all(abs(v.log_moneyness) < 0.3 for v in violations), (
        "violations should sit where the bump is, not smeared across the wings"
    )


def test_clean_smiles_are_not_flagged():
    """No false positives on surfaces that are arbitrage-free by construction."""
    clean = [
        _flat(0.20, 0.5),
        SVISlice(maturity=1.0, forward=1.0, params=SVIParams(a=0.04, b=0.10, rho=-0.40, m=0.0, sigma=0.20)),
        SVISlice(maturity=2.0, forward=1.0, params=SVIParams(a=0.02, b=0.05, rho=-0.70, m=0.05, sigma=0.30)),
    ]
    for slice_ in clean:
        assert butterfly_violations(slice_, _K) == ()


def test_a_flat_smile_has_exactly_the_lognormal_density():
    """Sanity anchor: with constant vol the implied density is Black-Scholes' own.

    ``risk_neutral_density`` returns the density of log-strike, which for a
    flat slice is the lognormal density of ``k`` under the forward measure:
    mean ``-w/2``, variance ``w``. Matching it confirms the ``g``-to-density
    conversion, not just the sign of ``g``.
    """
    total_variance = 0.04 * 0.5
    slice_ = _flat(0.20, 0.5)
    k = np.linspace(-1.0, 1.0, 101)
    expected = np.exp(-((k + 0.5 * total_variance) ** 2) / (2 * total_variance)) / np.sqrt(
        2 * np.pi * total_variance
    )
    assert np.allclose(risk_neutral_density(slice_, k), expected, rtol=1e-6)


_CROSS_VALIDATION_SLICES = [
    SVISlice(maturity=1.0, forward=1.0, params=_VOGT),
    SVISlice(maturity=1.0, forward=1.0, params=SVIParams(a=0.04, b=0.10, rho=-0.40, m=0.0, sigma=0.20)),
    SmileSlice(maturity=0.5, vol_fn=lambda k: 0.20 + 0.10 * np.exp(-(k ** 2) / (2 * 0.05 ** 2))),
    SmileSlice(maturity=0.25, vol_fn=lambda k: 0.30 - 0.08 * k),
]


def _density_by_differencing_prices(slice_, n_points: int):
    """The implied density the long way: Black prices on a strike grid, differenced twice.

    Returns ``(k_interior, density)``. ``d2C/dK2`` is the density of the strike;
    multiplying by ``K`` converts it to the density of log-strike, which is
    what ``risk_neutral_density`` returns.
    """
    k = np.linspace(-1.2, 1.2, n_points)
    w = np.asarray(slice_.total_variance(k), dtype=float)
    prices = np.array([normalized_call_price(float(ki), float(wi)) for ki, wi in zip(k, w)])
    strikes = np.exp(k)  # forward = 1, so K/F = exp(k)
    slopes = np.diff(prices) / np.diff(strikes)
    curvature = 2.0 * np.diff(slopes) / (strikes[2:] - strikes[:-2])
    return k[1:-1], strikes[1:-1] * curvature


@pytest.mark.parametrize("slice_", _CROSS_VALIDATION_SLICES)
def test_butterfly_g_agrees_with_call_price_convexity(slice_):
    """Cross-validate ``g`` against the definition it is a shortcut for.

    Butterfly arbitrage IS non-convexity of call price in strike. ``g`` is
    Gatheral & Jacquier's closed-form restatement of that in surface
    coordinates, and this test recomputes the underlying condition the long
    way and checks the two agree — the one test here that does not take the
    ``g`` formula on trust.

    The tolerance is set by the REFERENCE, not by us: a second divided
    difference on a grid of spacing ``h`` carries an ``O(h**2)`` truncation
    error proportional to the fourth derivative of the price, and the spiked
    smile in this list has a very large one. 1% of the peak density is that
    error's size at this resolution; the companion test below shows it is
    truncation error by refining the grid and watching it fall by four.
    """
    k, reference = _density_by_differencing_prices(slice_, 1201)
    ours = risk_neutral_density(slice_, k)
    peak = float(np.max(np.abs(ours)))
    assert np.allclose(ours, reference, rtol=2e-3, atol=0.01 * peak)

    # Where the density is unambiguously negative, g must say so too, and
    # nowhere else. Points nearer to zero than the reference's own error are
    # excluded: the sign of a number smaller than its uncertainty is noise.
    resolved = np.abs(reference) > 0.01 * peak
    assert np.array_equal(
        (butterfly_g(slice_, k) < 0.0)[resolved], (reference < 0.0)[resolved]
    )


@pytest.mark.parametrize("slice_", _CROSS_VALIDATION_SLICES)
def test_the_residual_against_differenced_prices_is_the_references_truncation_error(slice_):
    """Halve the grid spacing and the disagreement falls by four — the O(h**2) signature.

    This is what turns the tolerance above into a measurement rather than a
    setting. If ``g`` were subtly wrong, the gap would converge to a non-zero
    constant instead of to zero, and this ratio would drop towards one.
    """

    def max_error(n_points: int) -> float:
        k, reference = _density_by_differencing_prices(slice_, n_points)
        return float(np.max(np.abs(risk_neutral_density(slice_, k) - reference)))

    coarse, fine = max_error(601), max_error(1201)
    assert fine == pytest.approx(coarse / 4.0, rel=0.1)


def test_call_prices_are_monotone_and_bounded_on_a_clean_slice():
    """The other two static conditions within a slice, as a guard on the price map itself.

    Not part of the arbitrage report — they are implied by convexity plus the
    boundary behaviour of the Black formula — but if ``normalized_call_price``
    were wrong, ``g``'s cross-validation above would be comparing two flavours
    of the same mistake.
    """
    k = np.linspace(-1.2, 1.2, 241)
    slice_ = SVISlice(maturity=1.0, forward=1.0, params=SVIParams(a=0.04, b=0.10, rho=-0.40, m=0.0, sigma=0.20))
    w = np.asarray(slice_.total_variance(k), dtype=float)
    prices = np.array([normalized_call_price(float(ki), float(wi)) for ki, wi in zip(k, w)])
    strikes = np.exp(k)

    slopes = np.diff(prices) / np.diff(strikes)
    assert np.all(slopes <= 0.0), "call price must fall as strike rises"
    assert np.all(slopes >= -1.0), "a call spread cannot be worth more than the strike gap"
    assert np.all(prices > 0.0) and np.all(prices < 1.0)


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------


def test_a_falling_term_structure_of_total_variance_is_caught_everywhere():
    """40 vol for three months against 18 vol for a year: w falls from 0.040 to 0.032."""
    surface = VolSurface(slices=(_flat(0.40, 0.25), _flat(0.18, 1.0)))
    report = check_arbitrage(surface)

    assert not report.is_arbitrage_free
    calendar = report.of_kind("calendar")
    assert len(calendar) == report.n_points_checked, "a flat crossing violates at every k"
    assert all(v.maturity == 1.0 for v in calendar), "the later expiry is the one at fault"
    assert calendar[0].value == pytest.approx(0.18 ** 2 - 0.40 ** 2 * 0.25, abs=1e-12)


def test_a_wing_only_crossing_is_localised_rather_than_reported_everywhere():
    """Where a surface breaks is the diagnostic, so partial crossings must stay partial.

    The one-year slice carries more total variance than the six-month slice at
    and below the money but less far out on the upside wing — the shape a
    steep short-dated skew produces. A check that reported "calendar
    arbitrage" for the whole slice would send someone re-fitting the wrong end
    of the smile.
    """
    early = SmileSlice(maturity=0.5, vol_fn=lambda k: 0.20 + 0.08 * np.maximum(k, 0.0))
    late = SmileSlice(maturity=1.0, vol_fn=lambda k: np.full_like(k, 0.205))
    report = check_arbitrage(VolSurface(slices=(early, late)))

    calendar = report.of_kind("calendar")
    assert calendar, "the upside wing does cross"
    assert 0 < len(calendar) < report.n_points_checked
    assert all(v.log_moneyness > 0.0 for v in calendar)
    assert not report.of_kind("butterfly")


def test_equal_total_variance_across_maturities_is_not_an_arbitrage():
    """A zero forward variance is degenerate but not free money; the check must not fire.

    Guards the tolerance's sign convention: ``w2 >= w1`` is the condition, and
    ``w2 == w1`` satisfies it. A strict inequality here would flag every
    surface with a flat variance segment.
    """
    surface = VolSurface(
        slices=(_flat(0.20, 1.0), SmileSlice(maturity=2.0, vol_fn=lambda k: np.full_like(k, 0.20 / np.sqrt(2.0))))
    )
    assert check_arbitrage(surface).is_arbitrage_free


def test_calendar_check_compares_only_adjacent_maturities():
    """Three ordered slices report each crossing once, not once per pair."""
    surface = VolSurface(slices=(_flat(0.30, 0.25), _flat(0.10, 0.5), _flat(0.05, 1.0)))
    k = np.array([-0.5, 0.0, 0.5])
    violations = calendar_violations(surface, k)
    assert len(violations) == 2 * len(k)
    assert {v.maturity for v in violations} == {0.5, 1.0}


# ---------------------------------------------------------------------------
# Report plumbing
# ---------------------------------------------------------------------------


def test_interpolated_maturities_can_be_checked_too():
    """Butterfly-freeness at the quoted expiries does not extend to the dates between.

    The calendar condition is inherited by the surface's linear-in-variance
    interpolation, but the butterfly condition is not — the density is
    nonlinear in ``w`` — so an interpolated smile has to be looked at
    explicitly. ``slice_view`` is what makes that possible, and it must agree
    with the real slice where the two coincide.
    """
    surface = VolSurface(
        slices=(
            SVISlice(maturity=0.5, forward=1.0, params=SVIParams(a=0.02, b=0.06, rho=-0.4, m=0.0, sigma=0.18)),
            SVISlice(maturity=1.0, forward=1.0, params=SVIParams(a=0.05, b=0.12, rho=-0.4, m=0.0, sigma=0.22)),
        )
    )
    k = np.linspace(-1.0, 1.0, 21)
    assert np.allclose(surface.slice_view(1.0).total_variance(k), surface.slices[-1].total_variance(k))

    interpolated = [0.6, 0.75, 0.9]
    report = check_arbitrage(surface, extra_maturities=interpolated)
    assert report.is_arbitrage_free, report.summary()
    for maturity in interpolated:
        assert butterfly_violations(surface.slice_view(maturity), _K) == ()


def test_report_summary_reads_usefully_in_both_states():
    clean = check_arbitrage(VolSurface(slices=(_flat(0.2, 0.5), _flat(0.2, 1.0))))
    assert clean.is_arbitrage_free
    assert "arbitrage-free" in clean.summary()
    assert clean.worst is None

    broken = check_arbitrage(VolSurface(slices=(_flat(0.40, 0.25), _flat(0.18, 1.0))))
    summary = broken.summary()
    assert "calendar" in summary and "butterfly" in summary
    assert "worst" in summary


def test_arbitrage_error_carries_the_report():
    report = check_arbitrage(VolSurface(slices=(_flat(0.40, 0.25), _flat(0.18, 1.0))))
    error = ArbitrageError(report)
    assert error.report is report
    assert "calendar" in str(error)


def test_check_rejects_a_degenerate_grid():
    surface = VolSurface(slices=(_flat(0.2, 1.0),))
    with pytest.raises(ValueError, match="at least 3 grid points"):
        check_arbitrage(surface, n_points=2)
    with pytest.raises(ValueError, match="must be increasing"):
        check_arbitrage(surface, k_range=(1.0, -1.0))


def test_empty_report_is_arbitrage_free():
    assert ArbitrageReport(violations=(), n_points_checked=10, k_range=(-1.0, 1.0)).is_arbitrage_free


def test_finite_difference_derivatives_reproduce_the_analytic_ones():
    """SVI slices take the analytic path; everything else takes finite differences.

    Both paths have to give the same verdict, or the check would be softer on
    hand-built surfaces than on fitted ones. Compared through ``g`` rather than
    through the derivatives directly, since ``g`` is what the decision is made on.
    """
    params = SVIParams(a=0.03, b=0.18, rho=-0.55, m=0.08, sigma=0.25)
    analytic = SVISlice(maturity=1.0, forward=1.0, params=params)
    numeric = SmileSlice(
        maturity=1.0, vol_fn=lambda k: np.sqrt(params.total_variance(k) / 1.0)
    )
    assert np.allclose(butterfly_g(analytic, _K), butterfly_g(numeric, _K), atol=1e-7)
