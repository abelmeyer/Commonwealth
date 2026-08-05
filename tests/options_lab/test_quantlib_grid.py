"""The Track A acceptance test (SPEC §18 Phase 8): validate all three pricers
against a QuantLib reference grid.

QuantLib is a DEV-ONLY dependency (requirements-optionslab.txt), never
imported by options_lab/ itself — only from here. Skips cleanly wherever
that file isn't installed (CI's `tests` job included), matching the
mlflow-optional pattern already used in tests/cornucopia/test_trials.py.

Maturities are chosen as whole day counts against Actual365Fixed so our
`spec.maturity` (a plain year fraction) and QuantLib's date-arithmetic year
fraction are numerically IDENTICAL, not just close — any mismatch would be a
day-count artifact, not a pricer discrepancy, and would force tolerances
loose enough to hide real bugs.
"""
from __future__ import annotations

import itertools

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")
ql = pytest.importorskip("QuantLib", reason="QuantLib is dev-only — requirements-optionslab.txt")

from options_lab import black_scholes as bs
from options_lab import binomial
from options_lab import monte_carlo as mc
from options_lab.types import ExerciseStyle, OptionSpec, OptionType

_CALC_DATE = ql.Date(15, 6, 2024)
_DAY_COUNT = ql.Actual365Fixed()


def _spec(moneyness, days, vol, rate, dividend, option_type) -> OptionSpec:
    strike = 100.0
    return OptionSpec(
        spot=strike * moneyness,
        strike=strike,
        maturity=days / 365.0,
        rate=rate,
        vol=vol,
        option_type=option_type,
        dividend_yield=dividend,
    )


def _ql_process(spec: OptionSpec):
    ql.Settings.instance().evaluationDate = _CALC_DATE
    spot = ql.QuoteHandle(ql.SimpleQuote(spec.spot))
    r_ts = ql.YieldTermStructureHandle(ql.FlatForward(_CALC_DATE, spec.rate, _DAY_COUNT))
    q_ts = ql.YieldTermStructureHandle(ql.FlatForward(_CALC_DATE, spec.dividend_yield, _DAY_COUNT))
    vol_ts = ql.BlackVolTermStructureHandle(ql.BlackConstantVol(_CALC_DATE, ql.NullCalendar(), spec.vol, _DAY_COUNT))
    return ql.BlackScholesMertonProcess(spot, q_ts, r_ts, vol_ts)


def _ql_payoff(spec: OptionSpec):
    ql_type = ql.Option.Call if spec.option_type is OptionType.CALL else ql.Option.Put
    return ql.PlainVanillaPayoff(ql_type, spec.strike)


def _ql_maturity_date(spec: OptionSpec) -> ql.Date:
    days = round(spec.maturity * 365.0)
    return _CALC_DATE + days


def _ql_analytic_european(spec: OptionSpec) -> ql.VanillaOption:
    option = ql.VanillaOption(_ql_payoff(spec), ql.EuropeanExercise(_ql_maturity_date(spec)))
    option.setPricingEngine(ql.AnalyticEuropeanEngine(_ql_process(spec)))
    return option


def _ql_binomial(spec: OptionSpec, exercise: ExerciseStyle, steps: int) -> ql.VanillaOption:
    ql_exercise = (
        ql.EuropeanExercise(_ql_maturity_date(spec))
        if exercise is ExerciseStyle.EUROPEAN
        else ql.AmericanExercise(_CALC_DATE, _ql_maturity_date(spec))
    )
    option = ql.VanillaOption(_ql_payoff(spec), ql_exercise)
    option.setPricingEngine(ql.BinomialVanillaEngine(_ql_process(spec), "crr", steps))
    return option


# ---------------------------------------------------------------------------
# Black-Scholes vs QuantLib's AnalyticEuropeanEngine — the tightest check,
# since both sides are closed-form: essentially floating-point-exact.
# ---------------------------------------------------------------------------

_BS_MONEYNESS = [0.7, 0.9, 1.0, 1.1, 1.3]
_BS_DAYS = [30, 182, 365, 730]
_BS_VOL = [0.10, 0.25, 0.50]
_BS_RATE = [0.0, 0.05]
_BS_DIVIDEND = [0.0, 0.03]
_BS_TYPE = [OptionType.CALL, OptionType.PUT]

_BS_GRID = list(itertools.product(_BS_MONEYNESS, _BS_DAYS, _BS_VOL, _BS_RATE, _BS_DIVIDEND, _BS_TYPE))


@pytest.mark.parametrize("moneyness,days,vol,rate,dividend,option_type", _BS_GRID)
def test_black_scholes_price_matches_quantlib(moneyness, days, vol, rate, dividend, option_type):
    spec = _spec(moneyness, days, vol, rate, dividend, option_type)
    ours = bs.price(spec)
    ql_option = _ql_analytic_european(spec)
    assert ours == pytest.approx(ql_option.NPV(), abs=1e-8, rel=1e-8)


@pytest.mark.parametrize("moneyness,days,vol,rate,dividend,option_type", _BS_GRID)
def test_black_scholes_greeks_match_quantlib(moneyness, days, vol, rate, dividend, option_type):
    spec = _spec(moneyness, days, vol, rate, dividend, option_type)
    ours = bs.greeks(spec)
    ql_option = _ql_analytic_european(spec)
    assert ours.delta == pytest.approx(ql_option.delta(), abs=1e-6)
    assert ours.gamma == pytest.approx(ql_option.gamma(), abs=1e-6)
    assert ours.vega == pytest.approx(ql_option.vega(), abs=1e-4)
    assert ours.theta == pytest.approx(ql_option.theta(), abs=1e-4)
    assert ours.rho == pytest.approx(ql_option.rho(), abs=1e-4)


# ---------------------------------------------------------------------------
# CRR binomial vs QuantLib's BinomialVanillaEngine("crr", steps) — same
# recursion, same step count on both sides, so the residual gap is only
# floating-point-scale plus whatever QuantLib's implementation does
# differently at the tree edges. European AND American get checked; the
# American grid is where early-exercise logic actually gets exercised.
# ---------------------------------------------------------------------------

_CRR_STEPS = 300
_CRR_MONEYNESS = [0.8, 1.0, 1.2]
_CRR_DAYS = [91, 365]
_CRR_VOL = [0.15, 0.35]
_CRR_RATE = [0.0, 0.05]
_CRR_DIVIDEND = [0.0, 0.02]
_CRR_TYPE = [OptionType.CALL, OptionType.PUT]

_CRR_GRID = list(itertools.product(_CRR_MONEYNESS, _CRR_DAYS, _CRR_VOL, _CRR_RATE, _CRR_DIVIDEND, _CRR_TYPE))


@pytest.mark.parametrize("moneyness,days,vol,rate,dividend,option_type", _CRR_GRID)
def test_crr_european_price_matches_quantlib(moneyness, days, vol, rate, dividend, option_type):
    spec = _spec(moneyness, days, vol, rate, dividend, option_type)
    ours = binomial.price(spec, steps=_CRR_STEPS, exercise=ExerciseStyle.EUROPEAN)
    ql_option = _ql_binomial(spec, ExerciseStyle.EUROPEAN, _CRR_STEPS)
    assert ours == pytest.approx(ql_option.NPV(), abs=5e-3, rel=5e-4)


_CRR_AMERICAN_RATE = [0.03, 0.08]
_CRR_AMERICAN_DIVIDEND = [0.0, 0.05]
_CRR_AMERICAN_GRID = list(
    itertools.product(_CRR_MONEYNESS, _CRR_DAYS, _CRR_VOL, _CRR_AMERICAN_RATE, _CRR_AMERICAN_DIVIDEND, _CRR_TYPE)
)


@pytest.mark.parametrize("moneyness,days,vol,rate,dividend,option_type", _CRR_AMERICAN_GRID)
def test_crr_american_price_matches_quantlib(moneyness, days, vol, rate, dividend, option_type):
    spec = _spec(moneyness, days, vol, rate, dividend, option_type)
    ours = binomial.price(spec, steps=_CRR_STEPS, exercise=ExerciseStyle.AMERICAN)
    ql_option = _ql_binomial(spec, ExerciseStyle.AMERICAN, _CRR_STEPS)
    assert ours == pytest.approx(ql_option.NPV(), abs=5e-3, rel=5e-4)


# ---------------------------------------------------------------------------
# Monte Carlo — statistical comparisons (both sides carry sampling error, so
# tolerance is a multiple of the combined standard error, not a fixed delta).
# European checks against the closed-form analytic price directly (the
# tightest oracle available); Asian checks against QuantLib's own
# MCDiscreteArithmeticAPEngine, since no closed form exists for the
# arithmetic average — this IS the "Monte Carlo (path-dependent)" case
# SPEC §14 asks for.
# ---------------------------------------------------------------------------

_MC_PATHS = 200_000
_MC_SIGMA_BAND = 6.0

_MC_GRID = [
    (0.8, 365, 0.20, 0.05, 0.0, OptionType.CALL),
    (1.0, 365, 0.20, 0.05, 0.0, OptionType.CALL),
    (1.2, 365, 0.20, 0.05, 0.0, OptionType.PUT),
    (1.0, 182, 0.35, 0.03, 0.02, OptionType.PUT),
    (1.0, 730, 0.15, 0.0, 0.0, OptionType.CALL),
]


@pytest.mark.parametrize("moneyness,days,vol,rate,dividend,option_type", _MC_GRID)
def test_mc_european_price_matches_black_scholes(moneyness, days, vol, rate, dividend, option_type):
    spec = _spec(moneyness, days, vol, rate, dividend, option_type)
    result = mc.european_price(spec, n_paths=_MC_PATHS, seed=2024)
    reference = bs.price(spec)
    assert abs(result.price - reference) < _MC_SIGMA_BAND * result.stderr


_ASIAN_FIXINGS = 50
_ASIAN_GRID = [
    (0.9, 365, 0.20, 0.05, 0.0, OptionType.CALL),
    (1.0, 365, 0.20, 0.05, 0.0, OptionType.CALL),
    (1.1, 365, 0.20, 0.05, 0.0, OptionType.PUT),
    (1.0, 182, 0.30, 0.03, 0.02, OptionType.PUT),
]


def _ql_asian_mc(spec: OptionSpec, n_fixings: int, n_paths: int, seed: int):
    fixing_dates = [
        _CALC_DATE + round((spec.maturity * 365.0) * i / n_fixings) for i in range(1, n_fixings + 1)
    ]
    option = ql.DiscreteAveragingAsianOption(
        ql.Average().Arithmetic, 0.0, 0, fixing_dates, _ql_payoff(spec), ql.EuropeanExercise(_ql_maturity_date(spec))
    )
    option.setPricingEngine(
        ql.MCDiscreteArithmeticAPEngine(_ql_process(spec), "pseudorandom", requiredSamples=n_paths, seed=seed)
    )
    return option


@pytest.mark.parametrize("moneyness,days,vol,rate,dividend,option_type", _ASIAN_GRID)
def test_mc_asian_price_matches_quantlib_mc(moneyness, days, vol, rate, dividend, option_type):
    spec = _spec(moneyness, days, vol, rate, dividend, option_type)
    ours = mc.asian_price(spec, n_fixings=_ASIAN_FIXINGS, n_paths=_MC_PATHS, seed=2024)
    ql_option = _ql_asian_mc(spec, _ASIAN_FIXINGS, _MC_PATHS, seed=2024)
    combined_stderr = (ours.stderr ** 2 + ql_option.errorEstimate() ** 2) ** 0.5
    assert abs(ours.price - ql_option.NPV()) < _MC_SIGMA_BAND * combined_stderr
