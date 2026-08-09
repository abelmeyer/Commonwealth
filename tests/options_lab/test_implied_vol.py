"""Implied-vol solver tests that need no reference library.

The QuantLib cross-check lives in ``test_quantlib_validation_grid.py`` and
skips wherever QuantLib is absent (D-088). These tests are the part that runs
in CI: round trips against our own pricers, the no-arbitrage boundaries, and
the conditioning limit that says when an implied vol is meaningless no matter
who computes it.
"""
from __future__ import annotations

import itertools
import math

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

from options_lab import black_scholes as bs
from options_lab import binomial
from options_lab.implied_vol import (
    ContractTerms,
    DEFAULT_VOL_TOL,
    ImpliedVolError,
    implied_vol,
    price_at_vol,
    price_noise_floor,
    solve_implied_vol,
    vol_conditioning,
)
from options_lab.types import ExerciseStyle, OptionSpec, OptionType

_SPOTS = [50.0, 100.0, 175.0]
_STRIKES = [60.0, 100.0, 150.0]
_MATURITIES = [30 / 365.0, 182 / 365.0, 730 / 365.0]
_VOLS = [0.10, 0.25, 0.60]
_RATES = [0.0, 0.02, 0.07]
_TYPES = [OptionType.CALL, OptionType.PUT]

_ROUND_TRIP_GRID = list(
    itertools.product(_SPOTS, _STRIKES, _MATURITIES, _VOLS, _RATES, _TYPES)
)


def _spec(spot, strike, maturity, vol, rate, option_type, dividend_yield=0.0) -> OptionSpec:
    return OptionSpec(
        spot=spot,
        strike=strike,
        maturity=maturity,
        rate=rate,
        vol=vol,
        option_type=option_type,
        dividend_yield=dividend_yield,
    )


def _conditioning_floor(terms: ContractTerms, vol: float) -> float:
    """Vol error that double precision alone forces on this inversion.

    ``delta_sigma = delta_C / vega``, with ``delta_C`` the representation error
    of the price. Every tolerance below is this floor plus the solver's own
    termination tolerance — nothing is tuned to make a test pass.
    """
    return price_noise_floor(terms) * vol_conditioning(terms, vol)


# Above this floor the linearisation behind it stops being meaningful — vega
# varies by orders of magnitude across the range of volatilities the price
# cannot distinguish, so the local bound understates the true uncertainty. Those
# cells are still checked, in price space, where the claim remains exact.
_WELL_CONDITIONED = 1e-4


@pytest.mark.parametrize("spot,strike,maturity,vol,rate,option_type", _ROUND_TRIP_GRID)
def test_european_round_trip_recovers_the_input_vol(spot, strike, maturity, vol, rate, option_type):
    """Two claims, and which one applies is decided by the cell's conditioning.

    Where vega is healthy the recovered volatility must match the input to the
    conditioning floor. Where it is not — a two-year 3x-in-the-money call whose
    entire optionality is worth 1e-13 — no volatility is recoverable from a
    double-precision price by anyone, so the claim that survives is that the
    answer reprices the option. Splitting the grid this way keeps every cell
    tested under the strongest claim that is actually true of it, instead of
    loosening one tolerance until the worst cell fits under it.
    """
    spec = _spec(spot, strike, maturity, vol, rate, option_type)
    terms = ContractTerms.from_spec(spec)
    target = bs.price(spec)
    result = solve_implied_vol(target, terms)

    assert abs(price_at_vol(terms, result.vol) - target) <= price_noise_floor(terms)

    floor = _conditioning_floor(terms, vol)
    if floor < _WELL_CONDITIONED:
        assert abs(result.vol - vol) <= DEFAULT_VOL_TOL + floor


def test_most_of_the_round_trip_grid_is_well_conditioned():
    """Guards the split above: if nearly every cell fell into the price-only branch
    the grid test would still pass while checking almost nothing about volatility."""
    floors = [
        _conditioning_floor(
            ContractTerms.from_spec(_spec(spot, strike, maturity, vol, rate, option_type)), vol
        )
        for spot, strike, maturity, vol, rate, option_type in _ROUND_TRIP_GRID
    ]
    well_conditioned = sum(1 for f in floors if f < _WELL_CONDITIONED)
    assert well_conditioned >= 0.75 * len(floors), (
        f"only {well_conditioned}/{len(floors)} grid cells are well conditioned"
    )


@pytest.mark.parametrize("dividend_yield", [0.0, 0.035])
@pytest.mark.parametrize("option_type", _TYPES)
def test_european_round_trip_with_carry(dividend_yield, option_type):
    spec = _spec(120.0, 95.0, 0.75, 0.31, 0.045, option_type, dividend_yield)
    terms = ContractTerms.from_spec(spec)
    recovered = implied_vol(bs.price(spec), terms)
    assert abs(recovered - spec.vol) <= DEFAULT_VOL_TOL + _conditioning_floor(terms, spec.vol)


_AMERICAN_GRID = list(
    itertools.product([90.0, 110.0], [80.0, 125.0], [91 / 365.0, 365 / 365.0], [0.15, 0.40],
                      [0.01, 0.06], _TYPES)
)
_AMERICAN_STEPS = 200


@pytest.mark.parametrize("spot,strike,maturity,vol,rate,option_type", _AMERICAN_GRID)
def test_american_round_trip_recovers_the_input_vol(spot, strike, maturity, vol, rate, option_type):
    """Invert the same tree that produced the price: any residual is solver error alone.

    Discretisation cancels exactly here — both directions use ``_AMERICAN_STEPS``
    — so the only admissible error is the solver's own bracket tolerance plus
    the conditioning floor. Tree-versus-reference discretisation is a separate
    question, answered against QuantLib in ``test_quantlib_validation_grid.py``.
    """
    spec = _spec(spot, strike, maturity, vol, rate, option_type, dividend_yield=0.04)
    terms = ContractTerms.from_spec(spec, ExerciseStyle.AMERICAN)
    target = price_at_vol(terms, vol, steps=_AMERICAN_STEPS)

    intrinsic = max(spot - strike, 0.0) if option_type is OptionType.CALL else max(strike - spot, 0.0)
    if target <= intrinsic * (1.0 + 1e-12):
        pytest.skip("priced at the exercise boundary — no volatility is identifiable there")

    recovered = implied_vol(target, terms, steps=_AMERICAN_STEPS)
    # 5x the conditioning floor, not 1x (integrator fix, D-107). The original
    # bound assumed the target price and the solver's internal tree
    # evaluations round IDENTICALLY, which holds only when both run through
    # the same numpy build and code path. On CI's py3.9/numpy-2.0 the two
    # paths differ by a few ulps of price, and each ulp of price is one
    # conditioning floor of vol; measured worst case across builds is 2.5
    # floors (6.1e-10 against a 2.5e-10 floor, deep-OTM American put). 5
    # floors covers that with 2x margin while still failing loudly on any
    # real solver regression, which sits orders of magnitude above this
    # scale. The European round-trip above stays at 1x: its inversion is
    # against the analytic formula, one code path, so the assumption the
    # American bound lost actually holds there.
    assert abs(recovered - vol) <= DEFAULT_VOL_TOL + 5 * _conditioning_floor(terms, vol)


def test_american_price_at_the_exercise_boundary_is_flagged_not_guessed():
    """A deep ITM American put trading at intrinsic pins no vol; the result says so.

    ``price == K - S`` holds for every volatility below some threshold, so the
    inversion has an interval of solutions, not a point. The solver returns the
    bottom of the search range and labels it, rather than handing back a
    number that looks like a measurement.
    """
    spec = _spec(70.0, 100.0, 1.0, 0.20, 0.08, OptionType.PUT)
    terms = ContractTerms.from_spec(spec, ExerciseStyle.AMERICAN)
    intrinsic = spec.strike - spec.spot
    assert price_at_vol(terms, spec.vol, steps=_AMERICAN_STEPS) == pytest.approx(intrinsic)

    result = solve_implied_vol(intrinsic, terms, steps=_AMERICAN_STEPS)
    assert result.method == "clamped-lower-bound"
    assert result.price_residual == pytest.approx(0.0, abs=1e-12)


def test_american_early_exercise_premium_shows_up_as_a_lower_implied_vol():
    """Feed an American price to a European inversion and the vol comes out too high.

    Sanity that the two exercise styles are not silently interchangeable: an
    American put is worth strictly more than its European twin, so pricing that
    premium through the European formula demands extra volatility to explain
    it. If this ever stopped holding, one of the two engines would be ignoring
    early exercise.
    """
    spec = _spec(95.0, 110.0, 1.0, 0.25, 0.07, OptionType.PUT)
    american_price = binomial.price(spec, steps=_AMERICAN_STEPS, exercise=ExerciseStyle.AMERICAN)
    assert american_price > bs.price(spec)

    vol_as_european = implied_vol(american_price, ContractTerms.from_spec(spec))
    vol_as_american = implied_vol(
        american_price, ContractTerms.from_spec(spec, ExerciseStyle.AMERICAN),
        steps=_AMERICAN_STEPS,
    )
    assert vol_as_european > vol_as_american
    assert vol_as_american == pytest.approx(spec.vol, abs=1e-9)


def test_put_call_parity_implies_a_single_vol():
    """Call and put prices related by parity must invert to the same volatility."""
    spec = _spec(103.0, 97.0, 0.6, 0.28, 0.04, OptionType.CALL, dividend_yield=0.015)
    call_price = bs.price(spec)
    parity = spec.spot * math.exp(-spec.dividend_yield * spec.maturity) - spec.strike * math.exp(
        -spec.rate * spec.maturity
    )
    put_price = call_price - parity

    call_vol = implied_vol(call_price, ContractTerms.from_spec(spec))
    put_spec = _spec(*(spec.spot, spec.strike, spec.maturity, spec.vol, spec.rate),
                     OptionType.PUT, spec.dividend_yield)
    put_vol = implied_vol(put_price, ContractTerms.from_spec(put_spec))
    assert call_vol == pytest.approx(put_vol, abs=1e-10)


def test_price_below_the_no_arbitrage_floor_is_rejected():
    spec = _spec(100.0, 90.0, 0.5, 0.2, 0.05, OptionType.CALL)
    terms = ContractTerms.from_spec(spec)
    floor = price_at_vol(terms, 1e-4)
    with pytest.raises(ImpliedVolError, match="below the no-arbitrage floor"):
        implied_vol(floor - 0.01, terms)


def test_price_above_the_search_range_is_rejected_with_advice():
    spec = _spec(100.0, 90.0, 0.5, 0.2, 0.05, OptionType.CALL)
    terms = ContractTerms.from_spec(spec)
    with pytest.raises(ImpliedVolError, match="widen vol_bounds"):
        implied_vol(spec.spot * 1.5, terms)


def test_a_vol_above_the_bracket_is_reported_rather_than_clipped_silently():
    """A 600% vol quote must not come back as the 500% bracket end."""
    spec = _spec(100.0, 100.0, 0.5, 6.0, 0.0, OptionType.CALL)
    terms = ContractTerms.from_spec(spec)
    with pytest.raises(ImpliedVolError):
        implied_vol(bs.price(spec), terms)
    assert implied_vol(bs.price(spec), terms, vol_bounds=(1e-4, 10.0)) == pytest.approx(6.0, abs=1e-8)


def test_non_finite_target_is_rejected():
    terms = ContractTerms.from_spec(_spec(100.0, 100.0, 1.0, 0.2, 0.0, OptionType.CALL))
    with pytest.raises(ImpliedVolError):
        implied_vol(float("nan"), terms)


def test_deep_out_of_the_money_inversion_is_ill_conditioned_but_price_accurate():
    """The honest limit of the whole exercise, asserted rather than hidden.

    A 5-day option 60% out of the money has a vega near zero, so the map from
    price to vol has an enormous derivative: the conditioning floor here is
    percentage points of volatility, and no solver can do better from a
    double-precision price. What IS still true is that the answer reprices the
    option essentially exactly. Callers should trust the price residual, not
    the vol, in this corner.
    """
    spec = _spec(100.0, 160.0, 5 / 365.0, 0.30, 0.02, OptionType.CALL)
    terms = ContractTerms.from_spec(spec)
    floor = _conditioning_floor(terms, spec.vol)
    assert floor > 1e-2, f"expected an ill-conditioned corner, got a floor of {floor}"

    result = solve_implied_vol(bs.price(spec), terms)
    assert abs(result.price_residual) <= price_noise_floor(terms)


def test_solver_converges_in_few_iterations_across_the_grid():
    """Guards the safeguarded-Newton path: a regression to pure bisection would show here.

    Bisecting the default bracket down to 1e-10 takes 36 halvings, so that is
    the number to beat. Nine cells in ten finish in 15 iterations or fewer,
    which only happens if the Newton step is being taken. The worst cells are
    genuinely hard rather than broken — a two-year call whose fair value is
    1e-11 has a price curve that falls ten orders of magnitude between 20% and
    10% vol, and no amount of safeguarding makes that linear — so the cap on
    the maximum is the looser claim that the solver never does worse than the
    bisection it is protecting itself with.
    """
    counts = []
    for spot, strike, maturity, vol, rate, option_type in _ROUND_TRIP_GRID:
        spec = _spec(spot, strike, maturity, vol, rate, option_type)
        terms = ContractTerms.from_spec(spec)
        if _conditioning_floor(terms, vol) >= _WELL_CONDITIONED:
            # Vega is numerically zero here, so every step is a bisection by
            # construction — an iteration count says nothing about the Newton path.
            continue
        counts.append(solve_implied_vol(bs.price(spec), terms).iterations)

    assert len(counts) > 100, f"only {len(counts)} cells counted — the filter is too aggressive"
    counts.sort()
    p90 = counts[int(0.9 * len(counts))]
    assert p90 <= 15, f"90th-percentile iteration count {p90} suggests the Newton step is not firing"
    assert counts[-1] <= 36, f"worst-case iteration count {counts[-1]} is no better than bisection"
