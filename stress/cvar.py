"""CVaR on a generated scenario set — the interface the allocator consumes.

SPEC §11 (D-029): the Phase 7 allocator is **scenario-based mean-CVaR**. It does
not want a covariance matrix; it wants a matrix of scenario returns, one row per
scenario and one column per asset, and a CVaR it can put in an objective. That
matrix is the entire contract between this package and the allocator, and it is
:func:`scenario_matrix`.

Definitions, fixed here so nothing downstream has to guess:

* ``alpha`` is a **confidence level** (0.95 = "the worst 5% of scenarios").
* Losses are ``L = −R``: a portfolio return of −0.30 is a loss of 0.30.
* ``VaR_α(L)`` is the α-quantile of the loss distribution by the *inverted CDF*
  (``min{x : F(x) ≥ α}``) — a real attainable loss, not an interpolation
  between two scenarios.
* ``CVaR_α(L) = VaR_α + E[(L − VaR_α)^+] / (1 − α)`` — the Rockafellar–Uryasev
  form. On a continuous distribution this equals ``E[L | L ≥ VaR_α]``; on a
  discrete scenario set with ties it is the coherent one and the naive
  tail-average is not. It is also the form that is convex in the portfolio
  weights, which is why the allocator's LP is built on it.

Both are reported **positive-for-a-loss**: a bigger number is worse. A CVaR can
legitimately come out negative if even the worst tail of scenarios makes money.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from stress.paths import StressPaths


def scenario_matrix(
    paths: StressPaths,
    horizon_steps: Optional[int] = None,
    net_of_funding: bool = False,
) -> np.ndarray:
    """``(n_scenarios, n_assets)`` simple returns over the horizon.

    One row per generated path — each path *is* one scenario of the joint
    distribution across assets, which is what makes the cross-asset structure
    (correlation, the market-wide jump) survive into the allocator's problem
    instead of being averaged away.

    ``net_of_funding=True`` charges each asset's funding leg to a long position
    (see :meth:`stress.paths.StressPaths.net_log_returns`); express shorts with
    negative weights, not by re-generating.
    """
    return paths.terminal_simple_returns(
        horizon_steps=horizon_steps, net_of_funding=net_of_funding
    )


def portfolio_returns(matrix: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Per-scenario portfolio simple return, ``matrix @ weights``.

    Weights are signed notional fractions; they are **not** normalized here. A
    long-only book sums to 1, a market-neutral book sums to 0, and silently
    rescaling either would misstate the loss the allocator is trying to bound.
    """
    matrix = np.asarray(matrix, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if matrix.ndim != 2:
        raise ValueError("scenario matrix must be 2-D (n_scenarios, n_assets)")
    if weights.shape != (matrix.shape[1],):
        raise ValueError(
            "weights must have one entry per asset ({}), got shape {}".format(
                matrix.shape[1], weights.shape
            )
        )
    if not np.all(np.isfinite(weights)):
        raise ValueError("weights must be finite")
    return matrix @ weights


def _validate_alpha(alpha: float) -> float:
    alpha = float(alpha)
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha is a confidence level in (0, 1), got {!r}".format(alpha))
    return alpha


def _losses(returns: np.ndarray) -> np.ndarray:
    losses = -np.asarray(returns, dtype=float).ravel()
    if losses.size == 0:
        raise ValueError("need at least one scenario")
    if not np.all(np.isfinite(losses)):
        raise ValueError("scenario returns must all be finite")
    return losses


def _inverted_cdf_quantile(losses: np.ndarray, alpha: float) -> float:
    """``min{x : F(x) ≥ α}`` — the k-th smallest loss, k = ⌈αn⌉.

    Written out rather than delegated to ``np.quantile(method=...)``: the
    argument only exists from NumPy 1.22, this is four lines, and the
    convention is the one thing about VaR that must not be ambiguous. The
    1e-9 nudge is floating point, not judgement — ``0.9 * 10`` evaluates to
    9.000000000000002, which would otherwise round the index up a whole
    scenario.
    """
    n = losses.size
    index = int(np.ceil(alpha * n - 1e-9)) - 1
    index = min(max(index, 0), n - 1)
    return float(np.partition(losses, index)[index])


def value_at_risk(returns: np.ndarray, alpha: float = 0.95) -> float:
    """VaR at confidence ``alpha``, positive-for-a-loss."""
    return _inverted_cdf_quantile(_losses(returns), _validate_alpha(alpha))


def conditional_value_at_risk(returns: np.ndarray, alpha: float = 0.95) -> float:
    """CVaR (expected shortfall) at confidence ``alpha``, positive-for-a-loss.

    Rockafellar–Uryasev: ``VaR + E[(L − VaR)^+]/(1 − α)``. With ``n`` scenarios
    the smallest resolvable tail is ``1/n``, so an ``alpha`` finer than that
    (0.99 on 50 scenarios) is reporting the single worst draw and calling it an
    expectation — that raises, rather than returning a confident number.
    """
    alpha = _validate_alpha(alpha)
    losses = _losses(returns)
    n = losses.size
    # The 1e-9 slack is floating point, not judgement: (1-0.9)*10 evaluates to
    # 0.9999999999999998, and refusing a tail that contains exactly one
    # scenario would be an arithmetic accident rather than a rule.
    if (1.0 - alpha) * n < 1.0 - 1e-9:
        raise ValueError(
            "alpha={:.4g} leaves fewer than one scenario in the tail of {} "
            "scenarios; generate more paths or lower alpha".format(alpha, n)
        )
    var = _inverted_cdf_quantile(losses, alpha)
    excess = np.clip(losses - var, 0.0, None).mean()
    return float(var + excess / (1.0 - alpha))


def portfolio_cvar(
    matrix: np.ndarray, weights: np.ndarray, alpha: float = 0.95
) -> float:
    """CVaR of the book ``weights`` under the scenario ``matrix``."""
    return conditional_value_at_risk(portfolio_returns(matrix, weights), alpha=alpha)


def cvar_from_paths(
    paths: StressPaths,
    weights: np.ndarray,
    alpha: float = 0.95,
    horizon_steps: Optional[int] = None,
    net_of_funding: bool = False,
) -> float:
    """One call from a generated scenario set to a book's CVaR."""
    matrix = scenario_matrix(
        paths, horizon_steps=horizon_steps, net_of_funding=net_of_funding
    )
    return portfolio_cvar(matrix, weights, alpha=alpha)
