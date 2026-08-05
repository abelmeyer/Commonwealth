"""Unit tests for options_lab.binomial (CRR tree, European + American)."""
from __future__ import annotations

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

from options_lab import black_scholes as bs
from options_lab.binomial import greeks, price
from options_lab.types import ExerciseStyle, OptionSpec, OptionType

BASE = dict(spot=100.0, strike=100.0, maturity=1.0, rate=0.05, vol=0.2)


def _spec(option_type: OptionType, **overrides) -> OptionSpec:
    fields = dict(BASE)
    fields.update(overrides)
    return OptionSpec(option_type=option_type, **fields)


@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_european_converges_to_black_scholes_as_steps_grow(option_type):
    spec = _spec(option_type)
    bs_price = bs.price(spec)
    coarse = abs(price(spec, steps=25) - bs_price)
    fine = abs(price(spec, steps=1000) - bs_price)
    assert fine < coarse
    assert fine < 5e-3


@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_american_at_least_as_valuable_as_european(option_type):
    spec = _spec(option_type, rate=0.08, dividend_yield=0.04)
    euro = price(spec, steps=400, exercise=ExerciseStyle.EUROPEAN)
    amer = price(spec, steps=400, exercise=ExerciseStyle.AMERICAN)
    assert amer >= euro - 1e-9


def test_american_call_equals_european_call_with_no_dividends():
    # Classic result: never optimal to exercise an American call early absent dividends.
    spec = _spec(OptionType.CALL, dividend_yield=0.0)
    euro = price(spec, steps=400, exercise=ExerciseStyle.EUROPEAN)
    amer = price(spec, steps=400, exercise=ExerciseStyle.AMERICAN)
    assert amer == pytest.approx(euro, abs=1e-6)


def test_american_put_early_exercise_premium_is_positive_itm():
    # Deep ITM American put on a non-dividend stock: early exercise has real value.
    spec = _spec(OptionType.PUT, spot=50.0, strike=100.0, rate=0.08, vol=0.3)
    euro = price(spec, steps=400, exercise=ExerciseStyle.EUROPEAN)
    amer = price(spec, steps=400, exercise=ExerciseStyle.AMERICAN)
    assert amer > euro + 1e-3


@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_greeks_close_to_black_scholes_for_european(option_type):
    spec = _spec(option_type)
    tree_g = greeks(spec, steps=800)
    bs_g = bs.greeks(spec)
    assert tree_g.delta == pytest.approx(bs_g.delta, abs=5e-4)
    assert tree_g.gamma == pytest.approx(bs_g.gamma, abs=5e-3)
    assert tree_g.vega == pytest.approx(bs_g.vega, abs=5e-2)
    assert tree_g.theta == pytest.approx(bs_g.theta, abs=5e-2)
    assert tree_g.rho == pytest.approx(bs_g.rho, abs=5e-2)


def test_gamma_stable_as_steps_increase():
    """Regression guard: node-based gamma must converge, not blow up like a naive spot-bump FD did."""
    spec = _spec(OptionType.CALL)
    bs_gamma = bs.greeks(spec).gamma
    g_400 = greeks(spec, steps=400).gamma
    g_2000 = greeks(spec, steps=2000).gamma
    assert abs(g_2000 - bs_gamma) < abs(g_400 - bs_gamma) + 1e-6
    assert g_2000 == pytest.approx(bs_gamma, abs=2e-3)


def test_steps_too_few_raises():
    with pytest.raises(ValueError):
        price(_spec(OptionType.CALL), steps=1)


def test_probability_out_of_range_raises():
    # Huge rate relative to vol over a coarse step blows the risk-neutral
    # probability out of (0, 1) — must fail loudly, not silently misprice.
    spec = _spec(OptionType.CALL, rate=2.0, vol=0.01)
    with pytest.raises(ValueError):
        price(spec, steps=2)
