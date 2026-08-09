"""Implied-volatility solver for European and American options (SPEC §14).

Inverts the pricers in this package: given a traded price, find the
volatility that reproduces it. European inversion uses the closed-form
Black-Scholes price with its analytic vega under a safeguarded Newton
iteration; American inversion uses the CRR binomial tree under a
derivative-free bracketed solver, because a tree has no analytic vega and a
bumped-tree derivative would cost a second tree per iteration for no gain in
robustness.

Both engines are monotone increasing in volatility, which is what makes the
whole thing tractable: the root is unique and a bracket can be established up
front by pricing at the two ends of the search range. Everything downstream —
convergence guarantees, the error bounds in the QuantLib validation grid —
rests on that monotonicity.

**Conditioning.** Implied vol is only as well determined as ``vega`` makes it:
perturbing the input price by ``dC`` moves the answer by ``dC / vega``. For a
deep out-of-the-money short-dated option vega is a rounding error, and no
solver — ours, QuantLib's, or an exact one — can recover a meaningful
volatility from a price quoted to finite precision. ``vol_conditioning`` makes
that number explicit rather than leaving callers to discover it in production.
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass

from . import binomial, black_scholes
from ._numerics import RootResult, illinois, newton_bracketed
from .types import ExerciseStyle, OptionSpec, OptionType

# The search range. 0.01% is below any traded volatility and 500% is above any
# volatility a price can meaningfully pin down; both ends exist to bracket the
# root, not to express a view about markets.
DEFAULT_VOL_BOUNDS = (1e-4, 5.0)

# Termination is on the *volatility* step, not on the price residual, so the
# tolerance is directly comparable to the answer being returned. 1e-10 is far
# below the conditioning floor (see ``vol_conditioning``) for every strike a
# caller has any business inverting, so in practice the price precision, not
# this constant, is what limits accuracy.
DEFAULT_VOL_TOL = 1e-10

# Tree size for American inversion. The solver takes ~10-20 iterations, so this
# is ~10-20 trees per quote; 200 steps keeps a single inversion in the low tens
# of milliseconds while holding the discretisation error near 1e-3 of premium.
# Callers pricing off the answer should pass the same ``steps`` they price with,
# so the discretisation error cancels out of the round trip entirely.
DEFAULT_TREE_STEPS = 200

_MAX_ITERATIONS = 100


class ImpliedVolError(ValueError):
    """The target price admits no implied volatility inside the search range."""


@dataclass(frozen=True)
class ContractTerms:
    """Everything about an option except its volatility.

    ``OptionSpec`` cannot serve here: it requires ``vol > 0``, which is the one
    field an inversion does not have. Passing a spec with a placeholder vol
    would work but invites exactly the bug where the placeholder is read
    instead of the solution.
    """

    spot: float
    strike: float
    maturity: float
    rate: float
    option_type: OptionType
    dividend_yield: float = 0.0
    exercise: ExerciseStyle = ExerciseStyle.EUROPEAN

    @classmethod
    def from_spec(
        cls, spec: OptionSpec, exercise: ExerciseStyle = ExerciseStyle.EUROPEAN
    ) -> "ContractTerms":
        return cls(
            spot=spec.spot,
            strike=spec.strike,
            maturity=spec.maturity,
            rate=spec.rate,
            option_type=spec.option_type,
            dividend_yield=spec.dividend_yield,
            exercise=exercise,
        )

    def with_vol(self, vol: float) -> OptionSpec:
        return OptionSpec(
            spot=self.spot,
            strike=self.strike,
            maturity=self.maturity,
            rate=self.rate,
            vol=vol,
            option_type=self.option_type,
            dividend_yield=self.dividend_yield,
        )

    @property
    def scale(self) -> float:
        """The price scale of the contract — every term in a price formula is O(scale)."""
        return max(self.spot, self.strike)


@dataclass(frozen=True)
class ImpliedVolResult:
    vol: float
    price_residual: float
    iterations: int
    converged: bool
    method: str


def price_at_vol(terms: ContractTerms, vol: float, *, steps: int = DEFAULT_TREE_STEPS) -> float:
    """Price ``terms`` at ``vol`` with the engine its exercise style requires."""
    spec = terms.with_vol(vol)
    if terms.exercise is ExerciseStyle.EUROPEAN:
        return black_scholes.price(spec)
    return binomial.price(spec, steps=steps, exercise=ExerciseStyle.AMERICAN)


def vol_conditioning(terms: ContractTerms, vol: float) -> float:
    """Volatility error per unit of price error at ``vol`` — i.e. ``1 / vega``.

    Multiply by the absolute uncertainty in the input price to get the
    irreducible uncertainty in the implied volatility. Uses the Black-Scholes
    vega even for American terms: American vega differs by tens of percent at
    most, and this is a conditioning estimate, not a hedge ratio.
    """
    vega = black_scholes.greeks(terms.with_vol(vol)).vega
    if vega <= 0.0:
        return math.inf
    return 1.0 / vega


def price_noise_floor(terms: ContractTerms) -> float:
    """Absolute price uncertainty that double precision alone imposes on this contract.

    Every term in an option price formula is ``O(max(spot, strike))``, and the
    price is a difference of two such terms, so its representation error is a
    few units in the last place of that scale. Callers combine this with
    ``vol_conditioning`` to get the implied-vol accuracy floor:
    ``price_noise_floor(terms) * vol_conditioning(terms, vol)``. The factor 8
    covers the handful of roundings between ``log(S/K)`` and the final
    subtraction; it is an order-of-magnitude bound, not a measured constant.
    """
    return 8.0 * sys.float_info.epsilon * terms.scale


def implied_vol(
    target_price: float,
    terms: ContractTerms,
    *,
    vol_bounds: tuple[float, float] = DEFAULT_VOL_BOUNDS,
    tol: float = DEFAULT_VOL_TOL,
    steps: int = DEFAULT_TREE_STEPS,
) -> float:
    """Volatility that reprices ``terms`` to ``target_price``. Raises on no solution."""
    return solve_implied_vol(
        target_price, terms, vol_bounds=vol_bounds, tol=tol, steps=steps
    ).vol


def solve_implied_vol(
    target_price: float,
    terms: ContractTerms,
    *,
    vol_bounds: tuple[float, float] = DEFAULT_VOL_BOUNDS,
    tol: float = DEFAULT_VOL_TOL,
    steps: int = DEFAULT_TREE_STEPS,
) -> ImpliedVolResult:
    """``implied_vol`` with the solver diagnostics attached.

    Raises ``ImpliedVolError`` when ``target_price`` lies outside the interval
    spanned by the pricer over ``vol_bounds`` — which, at the lower bound, is
    the no-arbitrage floor (discounted intrinsic for a European, immediate
    exercise value for an American) and at the upper bound is the price of a
    contract so volatile it is worth essentially the whole underlying. A price
    inside that interval always has exactly one root, because both engines are
    strictly increasing in volatility.

    A price within ``price_noise_floor(terms)`` of either bound is returned as
    that bound, with ``method`` set to ``"clamped-lower-bound"`` /
    ``"clamped-upper-bound"``.
    Callers should treat the lower case as "no volatility information": a deep
    in-the-money American option trading at its exercise value has the same
    price for every volatility up to some threshold, and the number handed
    back is the bottom of that interval, not a measurement.
    """
    if not math.isfinite(target_price):
        raise ImpliedVolError(f"target_price must be finite, got {target_price!r}")
    lo, hi = vol_bounds
    if not 0.0 < lo < hi:
        raise ValueError(f"vol_bounds must satisfy 0 < lo < hi, got {vol_bounds!r}")
    if terms.exercise is ExerciseStyle.AMERICAN:
        lo = max(lo, _american_vol_floor(terms, steps))
        if lo >= hi:
            raise ValueError(
                f"the CRR tree needs vol > {lo} at {steps} steps for these terms, "
                f"which is above the upper bound {hi}; use more steps or widen vol_bounds"
            )

    price_lo = price_at_vol(terms, lo, steps=steps)
    price_hi = price_at_vol(terms, hi, steps=steps)
    bound_atol = price_noise_floor(terms)

    if target_price < price_lo - bound_atol:
        raise ImpliedVolError(
            f"target price {target_price!r} is below the no-arbitrage floor "
            f"{price_lo!r} (the price at vol={lo}); no volatility can produce it"
        )
    if target_price > price_hi + bound_atol:
        raise ImpliedVolError(
            f"target price {target_price!r} exceeds {price_hi!r}, the price at the top of "
            f"the search range (vol={hi}); widen vol_bounds if this quote is real"
        )
    # Within rounding of an endpoint: the root is the endpoint, and running a
    # solver on a bracket whose ends have the same sign would raise instead.
    if target_price <= price_lo:
        return ImpliedVolResult(
            vol=lo, price_residual=price_lo - target_price, iterations=0,
            converged=True, method="clamped-lower-bound",
        )
    if target_price >= price_hi:
        return ImpliedVolResult(
            vol=hi, price_residual=price_hi - target_price, iterations=0,
            converged=True, method="clamped-upper-bound",
        )

    if terms.exercise is ExerciseStyle.EUROPEAN:
        result = _solve_european(target_price, terms, lo, hi, tol)
        method = "newton-bracketed"
    else:
        result = _solve_american(target_price, terms, lo, hi, tol, steps)
        method = "illinois"

    if not result.converged:
        raise ImpliedVolError(
            f"implied vol did not converge in {result.iterations} iterations "
            f"(last vol {result.root!r}, price residual {result.f_root!r})"
        )
    return ImpliedVolResult(
        vol=result.root,
        price_residual=result.f_root,
        iterations=result.iterations,
        converged=True,
        method=method,
    )


def _solve_european(
    target_price: float, terms: ContractTerms, lo: float, hi: float, tol: float
) -> RootResult:
    def f_and_deriv(vol: float) -> tuple[float, float]:
        spec = terms.with_vol(vol)
        return black_scholes.price(spec) - target_price, black_scholes.greeks(spec).vega

    return newton_bracketed(
        f_and_deriv, lo, hi, guess=_initial_guess(target_price, terms, lo, hi),
        xtol=tol, max_iterations=_MAX_ITERATIONS,
    )


def _solve_american(
    target_price: float, terms: ContractTerms, lo: float, hi: float, tol: float, steps: int
) -> RootResult:
    def f(vol: float) -> float:
        return binomial.price(
            terms.with_vol(vol), steps=steps, exercise=ExerciseStyle.AMERICAN
        ) - target_price

    return illinois(f, lo, hi, xtol=tol, max_iterations=_MAX_ITERATIONS)


def _american_vol_floor(terms: ContractTerms, steps: int) -> float:
    """Smallest volatility at which the CRR tree for ``terms`` is still well posed.

    CRR sets ``u = exp(sigma*sqrt(dt))`` and ``d = 1/u``, so the risk-neutral
    probability ``p = (exp((r-q)*dt) - d) / (u - d)`` leaves ``(0, 1)`` — and
    ``binomial`` rightly refuses to price — once the drift over one step
    outruns the up/down move, i.e. once ``sigma <= |r-q| * sqrt(dt)``. That is
    a property of the discretisation, not of the option, so the search range is
    lifted to twice that threshold rather than letting the solver walk into a
    ValueError while bracketing. For any realistic ``steps`` this floor is a
    fraction of a vol point, far below the lowest price a market ever quotes.
    """
    dt = terms.maturity / steps
    return 2.0 * abs(terms.rate - terms.dividend_yield) * math.sqrt(dt)


def _initial_guess(target_price: float, terms: ContractTerms, lo: float, hi: float) -> float:
    """Starting volatility for the Newton iteration, clipped to the bracket.

    Two cheap estimates, taking whichever is larger:

    - Brenner-Subrahmanyam (1988): an at-the-money option is worth about
      ``0.4 * F * sigma * sqrt(T)`` undiscounted, so ``sigma ~ sqrt(2*pi/T) *
      C / F``. Sharp at the money, useless far from it, where it collapses
      towards zero.
    - The moneyness scale ``sqrt(2*|k|/T)``, ``k = log(F/K)``: the volatility
      at which the strike sits roughly one standard deviation from the forward.
      That is the scale on which an away-from-the-money option has any value at
      all, and it is what stops the first estimate from starting the iteration
      at the bottom of the bracket for a wing strike.

    A bad guess is not fatal — the iteration is bracketed, so it costs
    bisection steps rather than divergence — but it is worth a few lines to
    avoid paying them on every wing quote.
    """
    forward = terms.spot * math.exp((terms.rate - terms.dividend_yield) * terms.maturity)
    undiscounted = target_price * math.exp(terms.rate * terms.maturity)
    at_the_money = math.sqrt(2.0 * math.pi / terms.maturity) * undiscounted / forward
    moneyness_scale = math.sqrt(2.0 * abs(math.log(forward / terms.strike)) / terms.maturity)
    return min(max(max(at_the_money, moneyness_scale), lo), hi)


__all__ = [
    "ContractTerms",
    "DEFAULT_TREE_STEPS",
    "DEFAULT_VOL_BOUNDS",
    "DEFAULT_VOL_TOL",
    "ImpliedVolError",
    "ImpliedVolResult",
    "implied_vol",
    "price_at_vol",
    "price_noise_floor",
    "solve_implied_vol",
    "vol_conditioning",
]
