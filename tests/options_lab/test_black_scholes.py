"""Unit tests for options_lab.black_scholes — no external dependencies.

These are self-consistency / property checks (parity, bounds, greeks as the
finite-difference derivative of the price formula itself). Absolute
correctness against an external oracle lives in test_quantlib_grid.py.
"""
from __future__ import annotations

import math

import pytest

from options_lab.black_scholes import greeks, price
from options_lab.types import OptionSpec, OptionType

CASES = [
    dict(spot=100.0, strike=100.0, maturity=1.0, rate=0.05, vol=0.2),
    dict(spot=42.0, strike=40.0, maturity=0.5, rate=0.10, vol=0.20),
    dict(spot=80.0, strike=100.0, maturity=2.0, rate=0.03, vol=0.35),
    dict(spot=150.0, strike=100.0, maturity=0.25, rate=0.01, vol=0.5),
    dict(spot=100.0, strike=100.0, maturity=1.0, rate=0.05, vol=0.2, dividend_yield=0.03),
]


def _spec(option_type: OptionType, **kwargs) -> OptionSpec:
    return OptionSpec(option_type=option_type, **kwargs)


@pytest.mark.parametrize("case", CASES)
def test_put_call_parity(case):
    call = price(_spec(OptionType.CALL, **case))
    put = price(_spec(OptionType.PUT, **case))
    lhs = call - put
    rhs = case["spot"] * math.exp(-case.get("dividend_yield", 0.0) * case["maturity"]) - case["strike"] * math.exp(
        -case["rate"] * case["maturity"]
    )
    assert lhs == pytest.approx(rhs, abs=1e-10)


@pytest.mark.parametrize("case", CASES)
def test_call_price_bounds(case):
    call = price(_spec(OptionType.CALL, **case))
    S, K, T, r = case["spot"], case["strike"], case["maturity"], case["rate"]
    q = case.get("dividend_yield", 0.0)
    lower = max(S * math.exp(-q * T) - K * math.exp(-r * T), 0.0)
    upper = S * math.exp(-q * T)
    assert lower - 1e-9 <= call <= upper + 1e-9


@pytest.mark.parametrize("case", CASES)
def test_put_price_bounds(case):
    put = price(_spec(OptionType.PUT, **case))
    S, K, T, r = case["spot"], case["strike"], case["maturity"], case["rate"]
    q = case.get("dividend_yield", 0.0)
    lower = max(K * math.exp(-r * T) - S * math.exp(-q * T), 0.0)
    upper = K * math.exp(-r * T)
    assert lower - 1e-9 <= put <= upper + 1e-9


@pytest.mark.parametrize("case", CASES)
def test_call_delta_in_range(case):
    q = case.get("dividend_yield", 0.0)
    d = greeks(_spec(OptionType.CALL, **case)).delta
    assert 0.0 <= d <= math.exp(-q * case["maturity"]) + 1e-12


@pytest.mark.parametrize("case", CASES)
def test_put_delta_in_range(case):
    q = case.get("dividend_yield", 0.0)
    d = greeks(_spec(OptionType.PUT, **case)).delta
    assert -math.exp(-q * case["maturity"]) - 1e-12 <= d <= 0.0


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_gamma_and_vega_positive(case, option_type):
    g = greeks(_spec(option_type, **case))
    assert g.gamma > 0.0
    assert g.vega > 0.0


@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_call_and_put_share_gamma_and_vega(option_type):
    # Gamma and vega don't depend on option_type in Black-Scholes.
    case = dict(spot=100.0, strike=90.0, maturity=0.75, rate=0.04, vol=0.25)
    call = greeks(_spec(OptionType.CALL, **case))
    put = greeks(_spec(OptionType.PUT, **case))
    assert call.gamma == pytest.approx(put.gamma, rel=1e-12)
    assert call.vega == pytest.approx(put.vega, rel=1e-12)


def test_deep_itm_call_approaches_intrinsic_forward_value():
    spec = _spec(OptionType.CALL, spot=1000.0, strike=10.0, maturity=1.0, rate=0.05, vol=0.2)
    S, K, T, r = spec.spot, spec.strike, spec.maturity, spec.rate
    intrinsic_like = S - K * math.exp(-r * T)
    assert price(spec) == pytest.approx(intrinsic_like, rel=1e-6)


def test_deep_otm_call_near_zero():
    spec = _spec(OptionType.CALL, spot=10.0, strike=1000.0, maturity=0.1, rate=0.05, vol=0.2)
    assert price(spec) == pytest.approx(0.0, abs=1e-8)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("option_type", [OptionType.CALL, OptionType.PUT])
def test_greeks_match_finite_difference_of_price(case, option_type):
    """Cross-check the closed-form greeks against numerical derivatives of `price`."""
    spec = _spec(option_type, **case)
    g = greeks(spec)

    def bumped(**overrides) -> OptionSpec:
        fields = dict(case)
        fields.update(overrides)
        return _spec(option_type, **fields)

    h_s = spec.spot * 1e-5
    fd_delta = (price(bumped(spot=spec.spot + h_s)) - price(bumped(spot=spec.spot - h_s))) / (2 * h_s)
    assert g.delta == pytest.approx(fd_delta, abs=1e-5)

    fd_gamma = (
        price(bumped(spot=spec.spot + h_s)) - 2 * price(spec) + price(bumped(spot=spec.spot - h_s))
    ) / (h_s ** 2)
    assert g.gamma == pytest.approx(fd_gamma, rel=1e-3, abs=1e-4)

    h_v = 1e-6
    fd_vega = (price(bumped(vol=spec.vol + h_v)) - price(bumped(vol=spec.vol - h_v))) / (2 * h_v)
    assert g.vega == pytest.approx(fd_vega, abs=1e-4)

    h_r = 1e-6
    fd_rho = (price(bumped(rate=spec.rate + h_r)) - price(bumped(rate=spec.rate - h_r))) / (2 * h_r)
    assert g.rho == pytest.approx(fd_rho, abs=1e-4)

    h_t = min(spec.maturity, 1.0) * 1e-6
    # theta = d(price)/dt = -d(price)/d(maturity)
    fd_theta = -(price(bumped(maturity=spec.maturity + h_t)) - price(bumped(maturity=spec.maturity - h_t))) / (
        2 * h_t
    )
    assert g.theta == pytest.approx(fd_theta, abs=1e-4)


@pytest.mark.parametrize(
    "bad_field,bad_value",
    [("spot", 0.0), ("spot", -1.0), ("strike", 0.0), ("maturity", 0.0), ("maturity", -1.0), ("vol", 0.0)],
)
def test_invalid_spec_raises(bad_field, bad_value):
    fields = dict(spot=100.0, strike=100.0, maturity=1.0, rate=0.05, vol=0.2, option_type=OptionType.CALL)
    fields[bad_field] = bad_value
    with pytest.raises(ValueError):
        OptionSpec(**fields)
