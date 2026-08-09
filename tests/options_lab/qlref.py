"""QuantLib reference scaffolding shared by the Options Lab validation grids.

QuantLib is a DEV-ONLY dependency (requirements-optionslab.txt), never
imported by ``options_lab/`` itself. Importing this module therefore requires
QuantLib to be installed; every test module that uses it runs
``pytest.importorskip("QuantLib")`` first, so a machine without it (CI's
``tests`` job included, D-088) skips rather than errors.

Maturities are always whole day counts against ``Actual365Fixed`` so that our
``spec.maturity`` — a plain year fraction — and QuantLib's date-arithmetic
year fraction are numerically IDENTICAL, not merely close. Any mismatch there
would be a day-count artefact rather than a pricer discrepancy, and would
force tolerances loose enough to hide real bugs.
"""
from __future__ import annotations

import QuantLib as ql

from options_lab.types import ExerciseStyle, OptionSpec, OptionType

CALC_DATE = ql.Date(15, 6, 2024)
DAY_COUNT = ql.Actual365Fixed()


def maturity_days(days: int) -> float:
    """Year fraction for a whole number of days, matching Actual365Fixed exactly."""
    return days / 365.0


def spec_from_days(
    *,
    spot: float,
    strike: float,
    days: int,
    vol: float,
    rate: float,
    option_type: OptionType,
    dividend_yield: float = 0.0,
) -> OptionSpec:
    return OptionSpec(
        spot=spot,
        strike=strike,
        maturity=maturity_days(days),
        rate=rate,
        vol=vol,
        option_type=option_type,
        dividend_yield=dividend_yield,
    )


def process(spec: OptionSpec):
    """Black-Scholes-Merton process matching ``spec``, with flat term structures."""
    ql.Settings.instance().evaluationDate = CALC_DATE
    spot = ql.QuoteHandle(ql.SimpleQuote(spec.spot))
    r_ts = ql.YieldTermStructureHandle(ql.FlatForward(CALC_DATE, spec.rate, DAY_COUNT))
    q_ts = ql.YieldTermStructureHandle(
        ql.FlatForward(CALC_DATE, spec.dividend_yield, DAY_COUNT)
    )
    vol_ts = ql.BlackVolTermStructureHandle(
        ql.BlackConstantVol(CALC_DATE, ql.NullCalendar(), spec.vol, DAY_COUNT)
    )
    return ql.BlackScholesMertonProcess(spot, q_ts, r_ts, vol_ts)


def payoff(spec: OptionSpec):
    ql_type = ql.Option.Call if spec.option_type is OptionType.CALL else ql.Option.Put
    return ql.PlainVanillaPayoff(ql_type, spec.strike)


def maturity_date(spec: OptionSpec) -> ql.Date:
    return CALC_DATE + round(spec.maturity * 365.0)


def exercise(spec: OptionSpec, style: ExerciseStyle):
    if style is ExerciseStyle.EUROPEAN:
        return ql.EuropeanExercise(maturity_date(spec))
    return ql.AmericanExercise(CALC_DATE, maturity_date(spec))


def analytic_european(spec: OptionSpec) -> ql.VanillaOption:
    option = ql.VanillaOption(payoff(spec), exercise(spec, ExerciseStyle.EUROPEAN))
    option.setPricingEngine(ql.AnalyticEuropeanEngine(process(spec)))
    return option


def binomial_option(spec: OptionSpec, style: ExerciseStyle, steps: int) -> ql.VanillaOption:
    option = ql.VanillaOption(payoff(spec), exercise(spec, style))
    option.setPricingEngine(ql.BinomialVanillaEngine(process(spec), "crr", steps))
    return option


def fd_american(spec: OptionSpec) -> ql.VanillaOption:
    """American priced with the finite-difference engine.

    Needed because ``VanillaOption.impliedVolatility`` ignores whatever engine
    is attached and builds its own — ``AnalyticEuropeanEngine`` for European
    exercise, ``FdBlackScholesVanillaEngine`` for American. So the price
    function QuantLib inverts for an American option is the FD one, and any
    comparison against our tree has to account for the FD-versus-tree
    discretisation gap explicitly rather than pretend it is zero.
    """
    option = ql.VanillaOption(payoff(spec), exercise(spec, ExerciseStyle.AMERICAN))
    option.setPricingEngine(ql.FdBlackScholesVanillaEngine(process(spec)))
    return option


# QuantLib's Brent stops when the bracket is narrower than ``accuracy`` in
# VOLATILITY units, so this is directly comparable to our own solver tolerance
# and enters the derived tolerances as an additive term. 1e-10 is tight enough
# that it is never the binding term; the evaluation budget is generous because
# bisecting a 5-wide bracket down to 1e-10 takes ~36 halvings before Brent's
# interpolation takes over.
IMPLIED_VOL_ACCURACY = 1e-10
IMPLIED_VOL_MAX_EVALUATIONS = 500
IMPLIED_VOL_MIN = 1e-4
IMPLIED_VOL_MAX = 5.0


def implied_vol(option: ql.VanillaOption, spec: OptionSpec, target_price: float) -> float:
    """QuantLib's own inversion of ``target_price``, to ``IMPLIED_VOL_ACCURACY`` in vol."""
    return option.impliedVolatility(
        target_price,
        process(spec),
        IMPLIED_VOL_ACCURACY,
        IMPLIED_VOL_MAX_EVALUATIONS,
        IMPLIED_VOL_MIN,
        IMPLIED_VOL_MAX,
    )
