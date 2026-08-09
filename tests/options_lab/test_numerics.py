"""Unit tests for the Options Lab's numerical kernels.

These run everywhere — no QuantLib, no market data. Every case has an answer
known in closed form, so a regression here is unambiguous.
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

import numpy as np

from options_lab._numerics import (
    BracketError,
    illinois,
    nelder_mead,
    newton_bracketed,
)

# (function, derivative, bracket, exact root). All simple roots, so the root
# location itself is well conditioned and can be asserted directly.
_ROOT_CASES = [
    (lambda x: x * x - 2.0, lambda x: 2.0 * x, (0.0, 3.0), math.sqrt(2.0)),
    (lambda x: math.cos(x) - x, lambda x: -math.sin(x) - 1.0, (0.0, 2.0), 0.7390851332151607),
    (lambda x: math.exp(x) - 5.0, math.exp, (-1.0, 5.0), math.log(5.0)),
    # arctan is the textbook Newton-divergence example: from the midpoint of
    # this bracket a bare Newton step lands near -37, decisively outside it.
    # Only the bisection safeguard keeps the iteration alive.
    (math.atan, lambda x: 1.0 / (1.0 + x * x), (-1.0, 12.0), 0.0),
]

# Roots of multiplicity > 1. Here f is flat to machine precision over a wide
# neighbourhood of the root, so NO solver can locate x to better than
# roughly eps**(1/multiplicity) — asserting on x would be asserting against
# arithmetic. The meaningful claim is that the residual is at noise level.
_DEGENERATE_ROOT_CASES = [
    (lambda x: x ** 9, lambda x: 9.0 * x ** 8, (-1.0, 2.0), 1e-2),
    (lambda x: math.exp(x) - 1.0 - x - 0.5 * x * x, lambda x: math.exp(x) - 1.0 - x, (-0.5, 4.0), 1e-4),
]


@pytest.mark.parametrize("f,df,bracket,expected", _ROOT_CASES)
def test_newton_bracketed_finds_the_root(f, df, bracket, expected):
    result = newton_bracketed(lambda x: (f(x), df(x)), *bracket, xtol=1e-14)
    assert result.converged
    assert result.root == pytest.approx(expected, abs=1e-10)


@pytest.mark.parametrize("f,df,bracket,expected", _ROOT_CASES)
def test_illinois_finds_the_root(f, df, bracket, expected):
    result = illinois(f, *bracket, xtol=1e-14)
    assert result.converged
    assert result.root == pytest.approx(expected, abs=1e-10)


@pytest.mark.parametrize("f,df,bracket,x_tolerance", _DEGENERATE_ROOT_CASES)
def test_solvers_drive_the_residual_to_zero_at_a_degenerate_root(f, df, bracket, x_tolerance):
    # A large iteration budget, because at a root of multiplicity m Newton
    # degrades from quadratic to linear convergence with ratio (m-1)/m — for
    # m = 9 that is ~250 iterations to squeeze the step below 1e-14. Nothing
    # in the Options Lab inverts a degenerate root; this is here to pin down
    # what the solvers do when handed one, not to endorse the use.
    for result in (
        newton_bracketed(lambda x: (f(x), df(x)), *bracket, xtol=1e-14, max_iterations=1000),
        illinois(f, *bracket, xtol=1e-14, max_iterations=1000),
    ):
        assert result.converged
        assert abs(result.f_root) < 1e-15
        assert abs(result.root) < x_tolerance


def test_newton_beats_illinois_on_iteration_count_for_a_smooth_root():
    """The reason both exist: an analytic derivative is worth having when there is one."""
    newton = newton_bracketed(lambda x: (x * x - 2.0, 2.0 * x), 0.0, 3.0, xtol=1e-14)
    secant = illinois(lambda x: x * x - 2.0, 0.0, 3.0, xtol=1e-14)
    assert newton.iterations < secant.iterations


@pytest.mark.parametrize("solver", [
    lambda f, lo, hi: newton_bracketed(lambda x: (f(x), 2.0 * x), lo, hi),
    lambda f, lo, hi: illinois(f, lo, hi),
])
def test_solvers_reject_an_interval_with_no_sign_change(solver):
    with pytest.raises(BracketError):
        solver(lambda x: x * x + 1.0, 0.0, 3.0)


@pytest.mark.parametrize("solver", [newton_bracketed, illinois])
def test_solvers_return_an_endpoint_that_is_already_a_root(solver):
    if solver is newton_bracketed:
        result = solver(lambda x: (x - 1.0, 1.0), 1.0, 3.0)
    else:
        result = solver(lambda x: x - 1.0, 1.0, 3.0)
    assert result.converged
    assert result.root == 1.0
    assert result.iterations == 0


def test_illinois_does_not_stall_on_a_one_sided_convex_function():
    """Plain regula falsi never moves the right endpoint here; Illinois does.

    Asserted as a bracket-width termination rather than a root check: the root
    would be found either way, but only a solver whose bracket actually
    collapses reports ``converged`` inside the iteration budget.
    """
    result = illinois(lambda x: math.exp(x) - 1.0 - x - 0.5 * x * x, -0.5, 8.0,
                      xtol=1e-12, max_iterations=60)
    assert result.converged
    assert abs(result.f_root) < 1e-15


def test_nelder_mead_minimises_a_quadratic():
    result = nelder_mead(lambda x: float((x[0] - 3.0) ** 2 + (x[1] + 1.5) ** 2), [0.0, 0.0])
    assert result.converged
    assert result.x == pytest.approx([3.0, -1.5], abs=1e-6)
    assert result.fun == pytest.approx(0.0, abs=1e-12)


def test_nelder_mead_minimises_rosenbrock():
    """The standard hard case for a derivative-free method: a curved narrow valley."""

    def rosenbrock(x: np.ndarray) -> float:
        return float(100.0 * (x[1] - x[0] ** 2) ** 2 + (1.0 - x[0]) ** 2)

    result = nelder_mead(rosenbrock, [-1.2, 1.0], max_iterations=4000)
    assert result.x == pytest.approx([1.0, 1.0], abs=1e-4)


def test_nelder_mead_reports_non_convergence_rather_than_a_wrong_answer():
    result = nelder_mead(lambda x: float(x[0] ** 2), [10.0], max_iterations=3)
    assert not result.converged
    assert result.iterations == 3
