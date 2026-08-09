"""Risk parity: the allocator's baseline across victor pods (SPEC §11, deliverable 1).

SPEC §11: "risk-parity baseline across victor pods". Risk parity is the right
*baseline* precisely because it uses no expected-return forecast at all — it
only needs a covariance. Every other stage of the pipeline (live-performance
scaling, regime tilts, the drawdown ladder) is a deviation *from* this
baseline, which is what makes the SPEC §11 dynamic-vs-static counterfactual
meaningful: static equal-risk is this function's output with nothing else
applied.

**Definition.** With covariance Σ and long-only weights w summing to 1, the
risk contribution of pod i is

    RC_i(w) = w_i · (Σw)_i / sqrt(wᵀΣw)

and these sum to the portfolio volatility. Equal risk contribution (ERC) is the
w for which every RC_i is equal; more generally, given a risk budget b (summing
to 1), we want RC_i ∝ b_i.

**Solver.** The budgeted ERC problem has a standard convex reformulation
(Spinu 2013; Maillard, Roncalli & Teïletche 2010): minimise

    f(y) = ½ yᵀΣy − Σ_i b_i log(y_i)   over y > 0,  then set w = y / Σy

which is strictly convex for positive-definite Σ, so the solution is unique.
Cyclical coordinate descent solves each coordinate in closed form: holding
y_{j≠i} fixed, ∂f/∂y_i = 0 gives the quadratic

    σ_ii y_i² + y_i·(Σ_{j≠i} σ_ij y_j) − b_i = 0

whose positive root is taken. No cvxpy dependency: the baseline must run in CI
where cvxpy is absent (D-031, D-088), and a closed-form coordinate update is
both faster and easier to pin against the closed-form test cases than a call
into a general-purpose solver.
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np

from allocator.errors import ConvergenceError, PolicyError

DEFAULT_TOLERANCE = 1e-13
DEFAULT_MAX_ITERATIONS = 20_000


def validate_covariance(cov: "Sequence[Sequence[float]]") -> np.ndarray:
    """Reject the matrices that make an optimizer produce confident nonsense."""
    sigma = np.asarray(cov, dtype=float)
    if sigma.ndim != 2 or sigma.shape[0] != sigma.shape[1]:
        raise PolicyError(f"covariance must be square, got shape {sigma.shape}")
    if sigma.shape[0] == 0:
        raise PolicyError("covariance must describe at least one pod")
    if not np.all(np.isfinite(sigma)):
        raise PolicyError("covariance contains non-finite entries")
    if not np.allclose(sigma, sigma.T, rtol=0.0, atol=1e-12):
        raise PolicyError("covariance must be symmetric")
    diag = np.diag(sigma)
    if np.any(diag <= 0.0):
        raise PolicyError(
            "every pod must have strictly positive variance; a zero-variance pod would "
            "take an unbounded risk-parity weight"
        )
    # Positive semi-definiteness, checked explicitly rather than discovered as a
    # convergence failure downstream. A matrix with a negative eigenvalue claims
    # some portfolio has negative variance, and an optimizer handed one will
    # happily lever into that direction — it looks like free risk reduction. The
    # eigendecomposition is O(n³) in the number of *pods*, so single-digit sized:
    # a clear refusal is worth far more than the microseconds it costs.
    smallest = float(np.linalg.eigvalsh(sigma)[0])
    tolerance = 1e-10 * max(1.0, float(np.max(np.abs(diag))))
    if smallest < -tolerance:
        raise PolicyError(
            f"covariance is not positive semi-definite (smallest eigenvalue {smallest:.6g}); "
            "it does not describe any real set of returns. If this came from an estimator, "
            "enable Ledoit-Wolf shrinkage (SPEC §11 makes it mandatory)."
        )
    return sigma


def _validated_budgets(n: int, budgets: "Optional[Sequence[float]]") -> np.ndarray:
    if budgets is None:
        return np.full(n, 1.0 / n, dtype=float)
    b = np.asarray(budgets, dtype=float)
    if b.shape != (n,):
        raise PolicyError(f"risk budgets must have shape ({n},), got {b.shape}")
    if not np.all(np.isfinite(b)):
        raise PolicyError("risk budgets contain non-finite entries")
    if np.any(b <= 0.0):
        raise PolicyError(
            "every risk budget must be strictly positive; a zero budget is a benching "
            "decision and belongs in the drawdown ladder, not in the covariance solver"
        )
    return b / b.sum()


def risk_contributions(cov: "Sequence[Sequence[float]]", weights: "Sequence[float]") -> np.ndarray:
    """Absolute risk contributions RC_i. These sum to the portfolio volatility."""
    sigma = validate_covariance(cov)
    w = np.asarray(weights, dtype=float)
    if w.shape != (sigma.shape[0],):
        raise PolicyError(f"weights must have shape ({sigma.shape[0]},), got {w.shape}")
    variance = float(w @ sigma @ w)
    if variance <= 0.0:
        raise PolicyError("portfolio variance is non-positive; risk contributions undefined")
    return np.asarray(w * (sigma @ w) / math.sqrt(variance), dtype=float)


def relative_risk_contributions(
    cov: "Sequence[Sequence[float]]", weights: "Sequence[float]"
) -> np.ndarray:
    """Risk contributions as fractions of total risk. At the ERC solution with
    budgets ``b``, this equals ``b``."""
    rc = risk_contributions(cov, weights)
    return rc / rc.sum()


def risk_parity_weights(
    cov: "Sequence[Sequence[float]]",
    budgets: "Optional[Sequence[float]]" = None,
    tolerance: float = DEFAULT_TOLERANCE,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
) -> np.ndarray:
    """Long-only budgeted risk-parity weights, summing to 1.

    ``budgets=None`` gives equal risk contribution — the SPEC §11 baseline.

    Takes a covariance matrix, not a return panel: risk parity is defined
    without reference to expected returns, and keeping μ out of the signature
    makes that structural rather than a matter of documentation.
    """
    sigma = validate_covariance(cov)
    n = sigma.shape[0]
    b = _validated_budgets(n, budgets)

    if n == 1:
        return np.ones(1, dtype=float)

    if tolerance <= 0.0:
        raise PolicyError(f"tolerance must be positive, got {tolerance}")
    if max_iterations < 1:
        raise PolicyError(f"max_iterations must be at least 1, got {max_iterations}")

    # Inverse-volatility start: the exact answer whenever Σ is diagonal, so the
    # uncorrelated cases converge on the first sweep instead of drifting toward
    # the fixed point through floating-point noise.
    y = np.sqrt(b) / np.sqrt(np.diag(sigma))

    for _ in range(max_iterations):
        previous = y.copy()
        for i in range(n):
            cross = float(sigma[i] @ y - sigma[i, i] * y[i])
            y[i] = (-cross + math.sqrt(cross * cross + 4.0 * sigma[i, i] * b[i])) / (
                2.0 * sigma[i, i]
            )
        shift = float(np.max(np.abs(y - previous)))
        scale = max(1.0, float(np.max(np.abs(y))))
        if shift <= tolerance * scale:
            break
    else:
        raise ConvergenceError(
            f"risk parity did not converge in {max_iterations} iterations "
            f"(last step {shift:.3e}); the covariance is likely near-singular — "
            "check that Ledoit-Wolf shrinkage is enabled"
        )

    total = float(y.sum())
    if not math.isfinite(total) or total <= 0.0:
        raise ConvergenceError("risk parity produced a degenerate solution")
    return np.asarray(y / total, dtype=float)


def inverse_volatility_weights(cov: "Sequence[Sequence[float]]") -> np.ndarray:
    """Weights ∝ 1/σ_i, ignoring all correlations.

    Exact ERC when Σ is diagonal, and — a fact worth a named function because
    it makes an exact test possible for a *correlated* matrix — also exact for
    any two-pod problem regardless of the correlation between them.
    """
    sigma = validate_covariance(cov)
    inv_vol = 1.0 / np.sqrt(np.diag(sigma))
    return np.asarray(inv_vol / inv_vol.sum(), dtype=float)
