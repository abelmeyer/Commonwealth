"""Track AE acceptance: pricers and the implied-vol solver against QuantLib.

The grid is the one the track charter names — spot x strike x maturity x vol x
rate — with spot and strike varying INDEPENDENTLY rather than through a single
moneyness axis. That matters: a pricer that is subtly wrong about scale (a
missing discount on the strike leg, a spot/strike swap in a wing) reproduces
every moneyness-parameterised test perfectly and fails here.
``test_quantlib_grid.py`` covers the complementary axes (moneyness and
dividend yield) for the three pricers; this module adds the independent
spot/strike sweep and the implied-vol inversion.

QuantLib is a DEV-ONLY dependency and CI does not install it (D-088), so this
module skips there and has to be run by hand. That is the whole reason the
non-QuantLib tests in ``test_implied_vol.py``, ``test_vol_surface.py`` and
``test_arbitrage.py`` exist in the form they do: everything that can be
checked against a known answer without a reference library is checked there,
so what skips in CI is only the cross-implementation confirmation.

**On tolerances.** Every tolerance in this file is derived from a stated
property of the comparison and then measured against, never widened until the
suite goes green:

- Closed form against closed form (Black-Scholes and its greeks): both sides
  evaluate the same formula in double precision, so the gap is accumulated
  rounding in intermediates of order ``max(spot, strike)``. The bound is a few
  tens of ULP of that scale. Observed worst case across the grid is ~1e-15
  relative to scale, two orders inside the bound; the slack is there for
  platform differences in the cumulative-normal implementation, since
  QuantLib does not use ``erf``.
- Tree against tree at equal step counts: the same recursion, so the residual
  is implementation detail at the tree edges — an order of magnitude tighter
  than either tree's discretisation error against the true price.
- Inversions: an implied volatility is only as well determined as vega makes
  it. The bound is the solver's own tolerance, plus QuantLib's, plus the price
  uncertainty divided by vega. Cells where that last term is large are not
  quietly dropped — they are checked in price space instead, and
  ``test_implied_vol.py`` asserts they are the minority.
"""
from __future__ import annotations

import itertools
import statistics

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")
ql = pytest.importorskip("QuantLib", reason="QuantLib is dev-only — requirements-optionslab.txt")

from options_lab import binomial
from options_lab import black_scholes as bs
from options_lab.implied_vol import (
    ContractTerms,
    DEFAULT_VOL_TOL,
    implied_vol,
    price_at_vol,
    price_noise_floor,
    vol_conditioning,
)
from options_lab.types import ExerciseStyle, OptionType
from tests.options_lab import qlref

# --- the five axes ---------------------------------------------------------
_SPOTS = [50.0, 100.0, 175.0]
_STRIKES = [60.0, 100.0, 150.0]
_DAYS = [30, 182, 730]
_VOLS = [0.10, 0.25, 0.60]
_RATES = [0.0, 0.02, 0.07]
_TYPES = [OptionType.CALL, OptionType.PUT]

_GRID = list(itertools.product(_SPOTS, _STRIKES, _DAYS, _VOLS, _RATES, _TYPES))

# Closed-form-versus-closed-form bound, as a fraction of the contract scale.
_CLOSED_FORM_RTOL = 1e-13

# Tree-versus-tree bound at equal step counts, as a fraction of the contract
# scale. Observed worst case is 6e-6; the room above it absorbs the fact that
# QuantLib's binomial engine builds its terminal layer slightly differently.
_TREE_RTOL = 5e-5
_TREE_STEPS = 200

# Above this the conditioning estimate stops being a usable bound, because
# vega varies by orders of magnitude across the volatilities the price cannot
# distinguish. Same constant and same reasoning as test_implied_vol.py.
_WELL_CONDITIONED = 1e-4


def _spec(spot, strike, days, vol, rate, option_type, dividend_yield=0.0):
    return qlref.spec_from_days(
        spot=spot, strike=strike, days=days, vol=vol, rate=rate,
        option_type=option_type, dividend_yield=dividend_yield,
    )


def _conditioning_floor(terms: ContractTerms, vol: float) -> float:
    return price_noise_floor(terms) * vol_conditioning(terms, vol)


# ---------------------------------------------------------------------------
# European: closed form against QuantLib's AnalyticEuropeanEngine
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("spot,strike,days,vol,rate,option_type", _GRID)
def test_european_price_matches_quantlib(spot, strike, days, vol, rate, option_type):
    spec = _spec(spot, strike, days, vol, rate, option_type)
    scale = max(spot, strike)
    assert bs.price(spec) == pytest.approx(
        qlref.analytic_european(spec).NPV(), abs=_CLOSED_FORM_RTOL * scale
    )


@pytest.mark.parametrize("spot,strike,days,vol,rate,option_type", _GRID)
def test_european_greeks_match_quantlib(spot, strike, days, vol, rate, option_type):
    """Each greek is compared at its own dimension, not against one flat number.

    delta is dimensionless, gamma scales as 1/price, and vega, theta and rho
    scale as price. A single absolute tolerance across all five would be
    simultaneously too loose for gamma on a 175-dollar underlying and too
    tight for vega on it — which is exactly the kind of scale bug the
    independent spot and strike axes exist to expose.
    """
    spec = _spec(spot, strike, days, vol, rate, option_type)
    scale = max(spot, strike)
    ours = bs.greeks(spec)
    reference = qlref.analytic_european(spec)

    assert ours.delta == pytest.approx(reference.delta(), abs=_CLOSED_FORM_RTOL)
    assert ours.gamma == pytest.approx(reference.gamma(), abs=_CLOSED_FORM_RTOL / scale)
    assert ours.vega == pytest.approx(reference.vega(), abs=_CLOSED_FORM_RTOL * scale)
    assert ours.theta == pytest.approx(reference.theta(), abs=_CLOSED_FORM_RTOL * scale)
    assert ours.rho == pytest.approx(reference.rho(), abs=_CLOSED_FORM_RTOL * scale)


# ---------------------------------------------------------------------------
# American: CRR against QuantLib's CRR, then against an independent PDE
# ---------------------------------------------------------------------------

_AMERICAN_GRID = list(
    itertools.product([90.0, 110.0], [80.0, 100.0, 125.0], [91, 365], [0.15, 0.40],
                      [0.01, 0.06], _TYPES)
)
# A dividend yield large enough that early exercise is live on the call side
# too — with q = 0 an American call is never exercised early and the American
# grid would silently be a second European grid.
_AMERICAN_DIVIDEND = 0.04


@pytest.mark.parametrize("spot,strike,days,vol,rate,option_type", _AMERICAN_GRID)
def test_american_price_matches_quantlib_tree(spot, strike, days, vol, rate, option_type):
    spec = _spec(spot, strike, days, vol, rate, option_type, _AMERICAN_DIVIDEND)
    ours = binomial.price(spec, steps=_TREE_STEPS, exercise=ExerciseStyle.AMERICAN)
    reference = qlref.binomial_option(spec, ExerciseStyle.AMERICAN, _TREE_STEPS).NPV()
    assert ours == pytest.approx(reference, abs=_TREE_RTOL * max(spot, strike))


# Reference resolution for the convergence test. QuantLib's default FD grid
# (100 x 100) carries ~5e-3 of error, which is the same size as the effect
# being measured; 3000 x 3000 with damping puts the reference's own error near
# 1e-4 and makes the comparison meaningful.
_FINE_FD = dict(t_grid=3000, x_grid=3000, damping_steps=100)

_CONVERGENCE_CASES = [
    (100.0, 100.0, 365, 0.25, 0.05, 0.02, OptionType.PUT),
    (95.0, 110.0, 182, 0.35, 0.03, 0.06, OptionType.CALL),
    (110.0, 100.0, 730, 0.20, 0.06, 0.00, OptionType.PUT),
]


def _fine_pde_price(spec) -> float:
    option = ql.VanillaOption(qlref.payoff(spec), qlref.exercise(spec, ExerciseStyle.AMERICAN))
    option.setPricingEngine(
        ql.FdBlackScholesVanillaEngine(
            qlref.process(spec), _FINE_FD["t_grid"], _FINE_FD["x_grid"], _FINE_FD["damping_steps"]
        )
    )
    return option.NPV()


@pytest.mark.parametrize("spot,strike,days,vol,rate,dividend,option_type", _CONVERGENCE_CASES)
def test_american_tree_converges_to_an_independent_pde_solution(
    spot, strike, days, vol, rate, dividend, option_type
):
    """The claim ``test_american_price_matches_quantlib_tree`` cannot make.

    Matching QuantLib's CRR tree step for step says the recursion is right; it
    says nothing about whether the recursion converges to the true American
    price, because a shared modelling error would cancel. A finely resolved
    finite-difference solve of the same PDE is a genuinely different
    discretisation, so agreement in the limit is evidence about the answer
    rather than about the method. CRR converges to the American price
    non-monotonically — the exercise boundary sits between nodes and the error
    oscillates as the tree refines — so the assertion is on the trend across a
    16x refinement, not on a step-by-step ratio.
    """
    spec = _spec(spot, strike, days, vol, rate, option_type, dividend)
    reference = _fine_pde_price(spec)

    def error(steps: int) -> float:
        return abs(
            binomial.price(spec, steps=steps, exercise=ExerciseStyle.AMERICAN) - reference
        )

    coarse, fine = error(100), error(1600)
    assert fine < coarse / 5.0, f"error {coarse:.3e} -> {fine:.3e} over a 16x refinement"
    assert fine < 1e-3 * max(spot, strike)


# ---------------------------------------------------------------------------
# Implied volatility
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("spot,strike,days,vol,rate,option_type", _GRID)
def test_european_implied_vol_matches_quantlib(spot, strike, days, vol, rate, option_type):
    """Both sides invert the same closed form, so only three error terms exist.

    Our bracket tolerance, QuantLib's Brent tolerance (also in volatility
    units — see ``qlref.IMPLIED_VOL_ACCURACY``), and the price uncertainty
    divided by vega. Nothing else can contribute, and the sum of the three is
    the bound. Where the third term dominates, both solvers are inverting a
    price that does not determine a volatility, and the surviving claim is the
    price-space one.
    """
    spec = _spec(spot, strike, days, vol, rate, option_type)
    terms = ContractTerms.from_spec(spec)
    reference_option = qlref.analytic_european(spec)
    target = reference_option.NPV()

    ours = implied_vol(target, terms)
    assert abs(price_at_vol(terms, ours) - target) <= price_noise_floor(terms)

    floor = _conditioning_floor(terms, vol)
    if floor >= _WELL_CONDITIONED:
        return
    theirs = qlref.implied_vol(reference_option, spec, target)
    tolerance = DEFAULT_VOL_TOL + qlref.IMPLIED_VOL_ACCURACY + floor
    assert abs(ours - theirs) <= tolerance
    assert abs(ours - vol) <= tolerance


@pytest.mark.parametrize("spot,strike,days,vol,rate,option_type", _AMERICAN_GRID)
def test_american_implied_vol_inverts_quantlibs_tree_price(
    spot, strike, days, vol, rate, option_type
):
    """Hand our solver a price QuantLib produced and it must recover the vol QuantLib used.

    The tightest American statement available, because both sides price with
    CRR at the same step count: the discretisation is common to them and drops
    out, leaving only the small implementation gap between the two trees. That
    gap is measured here rather than assumed, and converted into volatility by
    dividing by the tree's own vega. The factor of two covers the second-order
    (volga) term over an interval this short and the variation of vega across
    it.
    """
    spec = _spec(spot, strike, days, vol, rate, option_type, _AMERICAN_DIVIDEND)
    terms = ContractTerms.from_spec(spec, ExerciseStyle.AMERICAN)
    ours_at_true_vol = binomial.price(spec, steps=_TREE_STEPS, exercise=ExerciseStyle.AMERICAN)

    intrinsic = (
        max(spot - strike, 0.0) if option_type is OptionType.CALL else max(strike - spot, 0.0)
    )
    if ours_at_true_vol <= intrinsic * (1.0 + 1e-12):
        pytest.skip("priced at the exercise boundary — no volatility is identifiable there")

    target = qlref.binomial_option(spec, ExerciseStyle.AMERICAN, _TREE_STEPS).NPV()
    recovered = implied_vol(target, terms, steps=_TREE_STEPS)

    tree_gap = abs(ours_at_true_vol - target)
    vega = binomial.greeks(spec, steps=_TREE_STEPS, exercise=ExerciseStyle.AMERICAN).vega
    assert abs(recovered - vol) <= DEFAULT_VOL_TOL + 2.0 * tree_gap / vega


def test_american_implied_vol_agrees_with_quantlibs_own_inversion():
    """The looser cross-check, aggregated so its own weakness is visible.

    ``VanillaOption.impliedVolatility`` ignores the engine attached to the
    option and builds its own — finite differences for American exercise — so
    QuantLib inverts a different price function from the tree it priced with.
    The gap between our tree and that FD engine at the known volatility is
    measured per cell and divided by vega to bound the disagreement.

    On a handful of low-vega cells that bound comes out large enough to be
    worthless on its own, which is why this is one aggregate test rather than
    a parametrised sweep: the median bound is asserted to be small, so the
    check demonstrably has teeth across the grid instead of passing everywhere
    by being vacuous somewhere.
    """
    bounds = []
    for spot, strike, days, vol, rate, option_type in _AMERICAN_GRID:
        spec = _spec(spot, strike, days, vol, rate, option_type, _AMERICAN_DIVIDEND)
        terms = ContractTerms.from_spec(spec, ExerciseStyle.AMERICAN)
        ours_at_true_vol = binomial.price(spec, steps=_TREE_STEPS, exercise=ExerciseStyle.AMERICAN)

        intrinsic = (
            max(spot - strike, 0.0) if option_type is OptionType.CALL else max(strike - spot, 0.0)
        )
        if ours_at_true_vol <= intrinsic * (1.0 + 1e-12):
            continue

        target = qlref.binomial_option(spec, ExerciseStyle.AMERICAN, _TREE_STEPS).NPV()
        fd_option = qlref.fd_american(spec)
        engine_gap = abs(ours_at_true_vol - fd_option.NPV())
        vega = binomial.greeks(spec, steps=_TREE_STEPS, exercise=ExerciseStyle.AMERICAN).vega

        ours = implied_vol(target, terms, steps=_TREE_STEPS)
        theirs = qlref.implied_vol(fd_option, spec, target)
        bound = DEFAULT_VOL_TOL + qlref.IMPLIED_VOL_ACCURACY + 2.0 * engine_gap / vega
        assert abs(ours - theirs) <= bound, (
            f"{option_type.value} S={spot} K={strike} {days}d vol={vol} r={rate}: "
            f"|{ours} - {theirs}| exceeds {bound}"
        )
        bounds.append(bound)

    assert len(bounds) > 50, f"only {len(bounds)} cells compared"
    median_bound = statistics.median(bounds)
    assert median_bound < 1e-3, (
        f"median derived bound {median_bound} is too loose for this test to mean anything"
    )
