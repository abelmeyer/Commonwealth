"""Numerical kernels the Options Lab needs, implemented rather than imported.

``options_lab/`` depends on numpy alone (requirements-optionslab.txt). scipy
appears in no requirements file in this repo, and pulling a large native wheel
onto the install path for two textbook algorithms is the kind of dependency
creep D-031 exists to prevent. Both routines here are standard, small, and
unit-tested against problems with known answers in
``tests/options_lab/test_numerics.py`` — they are not novel numerics.

- ``newton_bracketed``: Newton's method that can never leave its bracket
  (Numerical Recipes' ``rtsafe``). Used for European implied vol, where an
  analytic vega is available.
- ``illinois``: derivative-free bracketed root finder. Used for American
  implied vol, where each function evaluation is a binomial tree and no
  analytic derivative exists.
- ``nelder_mead``: derivative-free simplex minimiser. Used for the two
  outer parameters of the SVI slice fit.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np


class BracketError(ValueError):
    """The supplied interval does not bracket a sign change of ``f``."""


@dataclass(frozen=True)
class RootResult:
    root: float
    f_root: float
    iterations: int
    converged: bool


@dataclass(frozen=True)
class OptimResult:
    x: np.ndarray
    fun: float
    iterations: int
    converged: bool


def newton_bracketed(
    f_and_deriv: Callable[[float], tuple[float, float]],
    lo: float,
    hi: float,
    *,
    guess: float | None = None,
    xtol: float = 1e-12,
    max_iterations: int = 100,
) -> RootResult:
    """Safeguarded Newton: quadratic when Newton behaves, bisection when it does not.

    A bare Newton iteration on an option price can step far outside any sane
    vol range — vega collapses towards zero for deep out-of-the-money strikes,
    and ``f/f'`` then explodes. This is the standard fix (Press et al.,
    *Numerical Recipes*, ``rtsafe``): maintain a bracket ``[lo, hi]`` known to
    contain the root, take the Newton step only when it lands inside the
    bracket AND is at least halving the step size, and bisect otherwise. The
    bracket is never lost, so convergence is guaranteed at worst at the
    bisection rate while the typical iteration is still quadratic.

    ``f_and_deriv(x)`` returns ``(f(x), f'(x))``. Terminates when the step
    falls below ``xtol`` (an absolute tolerance in x, not in f).
    """
    if hi <= lo:
        raise ValueError(f"need lo < hi, got lo={lo}, hi={hi}")
    f_lo, _ = f_and_deriv(lo)
    f_hi, _ = f_and_deriv(hi)
    if f_lo == 0.0:
        return RootResult(root=lo, f_root=0.0, iterations=0, converged=True)
    if f_hi == 0.0:
        return RootResult(root=hi, f_root=0.0, iterations=0, converged=True)
    if f_lo * f_hi > 0.0:
        raise BracketError(
            f"f({lo}) = {f_lo!r} and f({hi}) = {f_hi!r} have the same sign — no bracketed root"
        )

    # Orient so f(x_low) < 0 < f(x_high); the sign test below then reads directly.
    x_low, x_high = (lo, hi) if f_lo < 0.0 else (hi, lo)

    x = guess if guess is not None and lo < guess < hi else 0.5 * (lo + hi)
    step_prev = abs(hi - lo)
    step = step_prev
    fx, dfx = f_and_deriv(x)

    for iteration in range(1, max_iterations + 1):
        newton_lands_outside = ((x - x_high) * dfx - fx) * ((x - x_low) * dfx - fx) > 0.0
        newton_too_slow = abs(2.0 * fx) > abs(step_prev * dfx)
        if dfx == 0.0 or newton_lands_outside or newton_too_slow:
            step_prev = step
            step = 0.5 * (x_high - x_low)
            x_next = x_low + step
            if x_next == x_low:  # bracket collapsed to adjacent floats
                return RootResult(root=x_next, f_root=fx, iterations=iteration, converged=True)
        else:
            step_prev = step
            step = fx / dfx
            x_next = x - step
            if x_next == x:
                return RootResult(root=x_next, f_root=fx, iterations=iteration, converged=True)
        x = x_next
        fx, dfx = f_and_deriv(x)
        if fx < 0.0:
            x_low = x
        else:
            x_high = x
        if abs(step) < xtol:
            return RootResult(root=x, f_root=fx, iterations=iteration, converged=True)

    return RootResult(root=x, f_root=fx, iterations=max_iterations, converged=False)


def illinois(
    f: Callable[[float], float],
    lo: float,
    hi: float,
    *,
    xtol: float = 1e-12,
    max_iterations: int = 100,
) -> RootResult:
    """Regula falsi with the Illinois modification — bracketed, superlinear, no derivative.

    Plain regula falsi keeps the bracket but stalls badly when the function is
    convex over the interval: one endpoint is retained forever and the bracket
    width never goes to zero, so an ``|hi - lo| < xtol`` termination never
    fires. The Illinois modification (Dowell & Jarratt 1971) halves the
    retained endpoint's function value each time it is kept, which forces the
    stale side to move and restores superlinear convergence (order ~1.44)
    while still never losing the bracket.
    """
    if hi <= lo:
        raise ValueError(f"need lo < hi, got lo={lo}, hi={hi}")
    a, b = lo, hi
    f_a, f_b = f(a), f(b)
    if f_a == 0.0:
        return RootResult(root=a, f_root=0.0, iterations=0, converged=True)
    if f_b == 0.0:
        return RootResult(root=b, f_root=0.0, iterations=0, converged=True)
    if f_a * f_b > 0.0:
        raise BracketError(
            f"f({lo}) = {f_a!r} and f({hi}) = {f_b!r} have the same sign — no bracketed root"
        )

    c, f_c = b, f_b
    for iteration in range(1, max_iterations + 1):
        c = b - f_b * (b - a) / (f_b - f_a)
        f_c = f(c)
        if f_c == 0.0:
            return RootResult(root=c, f_root=0.0, iterations=iteration, converged=True)
        if f_c * f_b < 0.0:
            a, f_a = b, f_b
        else:
            f_a *= 0.5  # the Illinois step
        b, f_b = c, f_c
        if abs(b - a) < xtol:
            return RootResult(root=c, f_root=f_c, iterations=iteration, converged=True)

    return RootResult(root=c, f_root=f_c, iterations=max_iterations, converged=False)


def nelder_mead(
    fn: Callable[[np.ndarray], float],
    x0: Sequence[float],
    *,
    step: float = 0.1,
    max_iterations: int = 1000,
    xtol: float = 1e-10,
    ftol: float = 1e-14,
) -> OptimResult:
    """Nelder-Mead downhill simplex minimisation (Nelder & Mead 1965).

    Used only for the two-dimensional outer search of the SVI slice fit, where
    the objective is the residual of an inner *linear* least squares and is
    therefore cheap but has no useful analytic gradient. Standard reflection /
    expansion / contraction / shrink coefficients (1, 2, 1/2, 1/2).

    Terminates when the simplex is smaller than ``xtol`` in every coordinate
    AND its function values span less than ``ftol`` — both, because either one
    alone is satisfiable by a degenerate simplex.
    """
    x0 = np.asarray(x0, dtype=float)
    n = x0.size
    if n == 0:
        raise ValueError("x0 must have at least one element")

    simplex = np.tile(x0, (n + 1, 1))
    for i in range(n):
        offset = step * max(abs(x0[i]), 1.0)
        simplex[i + 1, i] += offset
    values = np.array([fn(point) for point in simplex])

    converged = False
    iteration = 0
    for iteration in range(1, max_iterations + 1):
        order = np.argsort(values)
        simplex, values = simplex[order], values[order]

        spread_x = float(np.max(np.abs(simplex[1:] - simplex[0])))
        spread_f = float(values[-1] - values[0])
        if spread_x < xtol and spread_f < ftol:
            converged = True
            break

        centroid = simplex[:-1].mean(axis=0)
        worst = simplex[-1]

        reflected = centroid + (centroid - worst)
        f_reflected = fn(reflected)
        if f_reflected < values[0]:
            expanded = centroid + 2.0 * (centroid - worst)
            f_expanded = fn(expanded)
            if f_expanded < f_reflected:
                simplex[-1], values[-1] = expanded, f_expanded
            else:
                simplex[-1], values[-1] = reflected, f_reflected
            continue
        if f_reflected < values[-2]:
            simplex[-1], values[-1] = reflected, f_reflected
            continue

        # Contract, on whichever side of the centroid currently looks better.
        if f_reflected < values[-1]:
            contracted = centroid + 0.5 * (reflected - centroid)
        else:
            contracted = centroid + 0.5 * (worst - centroid)
        f_contracted = fn(contracted)
        if f_contracted < min(f_reflected, values[-1]):
            simplex[-1], values[-1] = contracted, f_contracted
            continue

        simplex[1:] = simplex[0] + 0.5 * (simplex[1:] - simplex[0])
        values[1:] = [fn(point) for point in simplex[1:]]

    best = int(np.argmin(values))
    return OptimResult(
        x=simplex[best].copy(),
        fun=float(values[best]),
        iterations=iteration,
        converged=converged,
    )
