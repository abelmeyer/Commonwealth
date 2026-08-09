"""The vol-regime chain: a continuous-time Markov chain, sampled on the grid.

Regimes are specified the way a human thinks about them — *"calm lasts about
four months, stress about two weeks"* — as **mean holding times**, not as
per-step transition probabilities. Per-step probabilities depend on the step
size, so writing them into a scenario would make the scenario silently mean
something different at hourly resolution than at daily resolution. Mean
durations are step-size invariant; the transition matrix is derived.

The derivation is exact, not a small-``dt`` approximation. Given the generator
``Q`` (``Q[k][j]`` = rate of k→j, rows summing to zero), the transition matrix
over a step of length ``dt`` is the matrix exponential ``expm(Q·dt)``, computed
here by **uniformization**::

    Γ = max_k |Q[k][k]|,  R = I + Q/Γ  (row-stochastic)
    expm(Q·dt) = Σ_{n≥0} e^{-Γdt} (Γdt)^n / n! · R^n

i.e. a Poisson mixture of powers of a stochastic matrix. The series has all
non-negative terms, converges geometrically for the small ``Γ·dt`` any sane
scenario produces, and needs no SciPy. Truncation is at machine precision:
the loop stops once the un-summed Poisson mass falls below 1e-15, which is the
floor a running subtraction from 1.0 can resolve at all, so ``P`` is exact to
rounding.

Everything here is deterministic given its inputs; the only randomness is the
uniform draws passed into :func:`simulate_chain`.
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np

# The remaining Poisson mass is tracked by subtracting each term from 1.0, so
# cancellation puts a hard floor near machine epsilon: asking for less than
# ~1e-16 would loop forever on a converged series. 1e-15 is above that floor and
# bounds the truncation error of every matrix entry.
_POISSON_TAIL_TOLERANCE = 1e-15
_MAX_UNIFORMIZATION_TERMS = 10_000


def generator_matrix(
    mean_duration_years: Sequence[float],
    routing: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Build the CTMC generator from mean holding times and exit routing.

    ``routing[k][j]`` is the probability that a chain leaving regime ``k``
    lands in ``j`` (diagonal zero, rows summing to one). It defaults to uniform
    over the other regimes, which for the two-regime case is the only
    possibility and needs no scenario parameter at all.

    A single regime yields the 1×1 zero generator: the chain never leaves.
    """
    durations = np.asarray(mean_duration_years, dtype=float)
    if durations.ndim != 1 or durations.size == 0:
        raise ValueError("mean_duration_years must be a non-empty 1-D sequence")
    k = durations.size
    if k > 1 and not np.all(durations > 0):
        raise ValueError("every mean duration must be > 0, got {}".format(durations))

    if routing is None:
        if k == 1:
            routing_arr = np.zeros((1, 1), dtype=float)
        else:
            routing_arr = np.full((k, k), 1.0 / (k - 1), dtype=float)
            np.fill_diagonal(routing_arr, 0.0)
    else:
        routing_arr = np.asarray(routing, dtype=float)
        if routing_arr.shape != (k, k):
            raise ValueError(
                "routing must be {0}x{0} to match mean_duration_years".format(k)
            )
        if np.any(np.diag(routing_arr) != 0.0):
            raise ValueError("routing diagonal must be zero (a regime cannot exit to itself)")
        if np.any(routing_arr < 0.0):
            raise ValueError("routing probabilities must be non-negative")
        if k > 1 and not np.allclose(routing_arr.sum(axis=1), 1.0):
            raise ValueError("each routing row must sum to 1")

    if k == 1:
        return np.zeros((1, 1), dtype=float)

    rates = 1.0 / durations
    generator = routing_arr * rates[:, None]
    np.fill_diagonal(generator, 0.0)
    np.fill_diagonal(generator, -generator.sum(axis=1))
    return generator


def transition_matrix(generator: np.ndarray, dt: float) -> np.ndarray:
    """``expm(generator·dt)`` by uniformization. Rows are exact probabilities."""
    generator = np.asarray(generator, dtype=float)
    if generator.ndim != 2 or generator.shape[0] != generator.shape[1]:
        raise ValueError("generator must be square")
    if dt <= 0:
        raise ValueError("dt must be > 0, got {!r}".format(dt))
    k = generator.shape[0]
    gamma = float(np.max(-np.diag(generator)))
    if gamma <= 0.0:
        return np.eye(k)

    stochastic = np.eye(k) + generator / gamma
    rate = gamma * dt
    # Poisson(rate) weights, accumulated until the remaining tail is negligible.
    result = np.zeros((k, k), dtype=float)
    power = np.eye(k)
    weight = math.exp(-rate)
    remaining = 1.0
    for n in range(_MAX_UNIFORMIZATION_TERMS):
        result += weight * power
        remaining -= weight
        if remaining < _POISSON_TAIL_TOLERANCE:
            break
        power = power @ stochastic
        weight *= rate / (n + 1)
    else:  # pragma: no cover - only reachable for absurd Γ·dt
        raise ValueError(
            "uniformization did not converge for gamma*dt={:.3g}; the step is "
            "far larger than the regime holding times".format(rate)
        )

    # Rounding can leave ~1e-17 negatives; clip and renormalize so the result is
    # a bona fide stochastic matrix (searchsorted sampling depends on it).
    np.clip(result, 0.0, None, out=result)
    result /= result.sum(axis=1, keepdims=True)
    return result


def stationary_distribution(transition: np.ndarray) -> np.ndarray:
    """The unique π with ``πP = π`` and ``Σπ = 1``.

    Solved as a linear system (the ``P - I`` null space with the normalization
    substituted for the last equation) rather than by eigendecomposition, so
    the result is real and non-negative by construction rather than by
    post-processing a complex eigenvector.
    """
    transition = np.asarray(transition, dtype=float)
    k = transition.shape[0]
    if k == 1:
        return np.ones(1)
    system = (transition - np.eye(k)).T
    system[-1, :] = 1.0
    rhs = np.zeros(k)
    rhs[-1] = 1.0
    pi = np.linalg.solve(system, rhs)
    if np.any(pi < -1e-12):
        raise ValueError("transition matrix has no non-negative stationary distribution")
    np.clip(pi, 0.0, None, out=pi)
    return pi / pi.sum()


def simulate_chain(
    transition: np.ndarray,
    initial_distribution: np.ndarray,
    n_paths: int,
    n_steps: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Sample ``n_paths`` independent regime sequences of length ``n_steps``.

    Draws a single ``(n_paths, n_steps)`` block of uniforms up front — a fixed
    shape independent of every other scenario parameter — then walks the chain
    step by step, vectorized across paths. Column 0 draws the initial state
    from ``initial_distribution``; column t ≥ 1 transitions from column t-1.

    Returns an ``int64`` array of regime indices.
    """
    transition = np.asarray(transition, dtype=float)
    initial = np.asarray(initial_distribution, dtype=float)
    if n_paths <= 0 or n_steps <= 0:
        raise ValueError("n_paths and n_steps must both be >= 1")
    uniforms = rng.random((n_paths, n_steps))
    states = np.empty((n_paths, n_steps), dtype=np.int64)

    initial_cdf = np.cumsum(initial)
    states[:, 0] = np.searchsorted(initial_cdf, uniforms[:, 0], side="right")
    np.clip(states[:, 0], 0, initial.size - 1, out=states[:, 0])

    row_cdf = np.cumsum(transition, axis=1)
    n_regimes = transition.shape[0]
    for t in range(1, n_steps):
        thresholds = row_cdf[states[:, t - 1]]  # (n_paths, n_regimes)
        states[:, t] = (uniforms[:, t, None] >= thresholds).sum(axis=1)
    np.clip(states, 0, n_regimes - 1, out=states)
    return states
