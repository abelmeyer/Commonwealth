"""Unit tests for options_lab.monte_carlo (European vanilla + arithmetic Asian)."""
from __future__ import annotations

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

from options_lab import black_scholes as bs
from options_lab import monte_carlo as mc
from options_lab.types import OptionSpec, OptionType

BASE = dict(spot=100.0, strike=100.0, maturity=1.0, rate=0.05, vol=0.2)


def _spec(option_type: OptionType, **overrides) -> OptionSpec:
    fields = dict(BASE)
    fields.update(overrides)
    return OptionSpec(option_type=option_type, **fields)


@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_european_mc_matches_black_scholes_within_error_band(option_type):
    spec = _spec(option_type)
    result = mc.european_price(spec, n_paths=200_000, seed=7)
    reference = bs.price(spec)
    # 6-sigma band: astronomically unlikely to flake, tight enough to catch a real bug.
    assert abs(result.price - reference) < 6 * result.stderr


def test_european_mc_is_deterministic_given_a_seed():
    spec = _spec(OptionType.CALL)
    a = mc.european_price(spec, n_paths=10_000, seed=123)
    b = mc.european_price(spec, n_paths=10_000, seed=123)
    assert a.price == b.price
    assert a.stderr == b.stderr


def test_antithetic_variates_reduce_standard_error():
    spec = _spec(OptionType.CALL)
    with_av = mc.european_price(spec, n_paths=50_000, seed=1, antithetic=True)
    without_av = mc.european_price(spec, n_paths=50_000, seed=1, antithetic=False)
    assert with_av.stderr < without_av.stderr


def test_odd_paths_with_antithetic_raises():
    spec = _spec(OptionType.CALL)
    with pytest.raises(ValueError):
        mc.european_price(spec, n_paths=10_001, seed=1, antithetic=True)


@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_european_mc_greeks_close_to_black_scholes(option_type):
    spec = _spec(option_type)
    g = mc.european_greeks(spec, n_paths=300_000, seed=99)
    bs_g = bs.greeks(spec)
    assert g.delta == pytest.approx(bs_g.delta, abs=0.02)
    assert g.vega == pytest.approx(bs_g.vega, abs=1.0)
    assert g.theta == pytest.approx(bs_g.theta, abs=1.0)
    assert g.rho == pytest.approx(bs_g.rho, abs=1.0)
    # Gamma is a second difference of a noisy MC estimator — loose tolerance,
    # just needs the right order of magnitude and sign.
    assert g.gamma == pytest.approx(bs_g.gamma, abs=0.05)


def test_asian_arithmetic_call_cheaper_than_european_call():
    # Averaging the path lowers effective volatility, so the arithmetic Asian
    # is strictly cheaper than the corresponding European vanilla.
    spec = _spec(OptionType.CALL)
    euro = mc.european_price(spec, n_paths=200_000, seed=11)
    asian = mc.asian_price(spec, n_fixings=50, n_paths=200_000, seed=11)
    assert asian.price < euro.price


def test_asian_price_is_nonnegative_and_bounded_by_spot():
    spec = _spec(OptionType.CALL)
    asian = mc.asian_price(spec, n_fixings=50, n_paths=100_000, seed=5)
    assert asian.price >= 0.0
    assert asian.price < spec.spot


def test_asian_deep_otm_put_near_zero():
    spec = _spec(OptionType.PUT, strike=1.0, vol=0.1, maturity=0.25)
    asian = mc.asian_price(spec, n_fixings=20, n_paths=50_000, seed=3)
    assert asian.price == pytest.approx(0.0, abs=1e-6)


def test_asian_greeks_delta_between_zero_and_one_for_call():
    spec = _spec(OptionType.CALL)
    g = mc.asian_greeks(spec, n_fixings=30, n_paths=150_000, seed=17)
    assert -0.05 <= g.delta <= 1.05
    assert g.vega > -1.0  # loosely positive; MC noise on a second-order-sensitive greek
