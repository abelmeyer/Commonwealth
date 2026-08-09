"""Covariance estimation for the pod-level allocator (SPEC §11).

SPEC §11 makes **Ledoit-Wolf shrinkage mandatory** for the district factor
models. The same reasoning binds one level up, at the pod allocator, and binds
harder: the allocator estimates a covariance across a *handful* of victor pods
from a *short* live track, which is the regime where the sample covariance is
worst behaved. An unshrunk sample covariance over 6 pods and 80 live days is
near-singular, and a risk-parity or mean-variance optimizer fed a near-singular
matrix will happily concentrate capital into whatever direction the noise says
is riskless. Shrinkage is the difference between "we do not know the
correlation" and "the correlation is zero".

The estimator is Ledoit & Wolf (2004), *A well-conditioned estimator for
large-dimensional covariance matrices*: shrink the sample covariance toward a
scaled identity, with the shrinkage intensity chosen to minimise expected
squared Frobenius error. Implemented here rather than imported so the whole
package stays on numpy — the pure tests must run in CI on ``requirements-dev``
alone (D-031, D-088).
"""
from __future__ import annotations

from typing import Tuple

import numpy as np

from allocator.errors import InsufficientLiveTrackError, PolicyError
from allocator.performance import LiveScenarioSet


def _validated_panel(scenarios: LiveScenarioSet) -> np.ndarray:
    if type(scenarios) is not LiveScenarioSet:
        raise PolicyError(
            "covariance is estimated from a LiveScenarioSet built by "
            f"allocator.scenarios_from_live(...); got {type(scenarios).__name__}"
        )
    panel = np.asarray(scenarios.matrix(), dtype=float)
    if panel.shape[0] < 2:
        raise InsufficientLiveTrackError(
            f"covariance needs at least 2 joint observations, got {panel.shape[0]}"
        )
    return panel


def sample_covariance(scenarios: LiveScenarioSet, ddof: int = 1) -> np.ndarray:
    """Unshrunk sample covariance of the live panel. Exposed for the shrinkage
    diagnostics and for tests; the allocator itself uses :func:`ledoit_wolf_covariance`."""
    panel = _validated_panel(scenarios)
    if ddof >= panel.shape[0]:
        raise InsufficientLiveTrackError(
            f"ddof={ddof} with only {panel.shape[0]} observations leaves no degrees of freedom"
        )
    return np.cov(panel, rowvar=False, ddof=ddof).reshape(panel.shape[1], panel.shape[1])


def ledoit_wolf_covariance(scenarios: LiveScenarioSet) -> "Tuple[np.ndarray, float]":
    """Ledoit-Wolf shrinkage toward a scaled identity.

    Returns ``(sigma, shrinkage)`` where ``shrinkage`` ∈ [0, 1] is the weight
    placed on the identity target: 0 keeps the sample covariance untouched,
    1 discards every estimated correlation as noise.

    Following the 2004 paper, the sample covariance here uses the maximum-
    likelihood normalisation (divide by ``n``, not ``n-1``) because the
    optimal-intensity derivation is stated in those terms; mixing conventions
    would put the intensity on the wrong scale.

    The estimator preserves the trace exactly — total variance is redistributed
    across the diagonal, never created or destroyed — which is the invariant
    ``tests/allocator/test_covariance.py`` pins.
    """
    panel = _validated_panel(scenarios)
    n, p = panel.shape

    demeaned = panel - panel.mean(axis=0, keepdims=True)
    sample = demeaned.T @ demeaned / n

    mu = float(np.trace(sample) / p)
    target = mu * np.eye(p)

    # d² = ||S - mu*I||²_F / p  — how far the sample sits from the target.
    d2 = float(np.sum((sample - target) ** 2) / p)

    # b̄² = (1/n²p) Σ_k ||x_k x_kᵀ - S||²_F — the estimation error in S itself.
    b_bar2 = 0.0
    for k in range(n):
        x = demeaned[k : k + 1, :]
        b_bar2 += float(np.sum((x.T @ x - sample) ** 2))
    b_bar2 /= (n ** 2) * p

    if d2 <= 0.0:
        # The sample covariance already *is* the target (every pod identically
        # scaled and uncorrelated). Nothing to shrink toward; shrinkage is
        # undefined and irrelevant — the two matrices coincide.
        return sample, 0.0

    b2 = min(b_bar2, d2)
    shrinkage = b2 / d2
    sigma = shrinkage * target + (1.0 - shrinkage) * sample
    sigma = 0.5 * (sigma + sigma.T)
    return sigma, float(shrinkage)


def pod_covariance(scenarios: LiveScenarioSet, shrink: bool = True) -> np.ndarray:
    """The covariance the allocator uses. Shrinkage on by default (SPEC §11).

    ``shrink=False`` exists for the shrinkage-vs-sample diagnostic and for
    tests that need a matrix with known entries; it is not a supported
    production configuration, and :class:`~allocator.policy.AllocationPolicy`
    defaults to shrinkage on.
    """
    if shrink:
        sigma, _ = ledoit_wolf_covariance(scenarios)
        return sigma
    return sample_covariance(scenarios)


def annualise_covariance(sigma: np.ndarray, periods_per_year: int) -> np.ndarray:
    """Scale a per-period covariance to annual units.

    Only for reporting. Risk parity is scale-invariant (multiplying Σ by any
    positive constant leaves the weights unchanged), so the allocator never
    needs this — but a diagnostic that prints per-period vols next to an
    annualised Sharpe invites exactly the units bug this function avoids.
    """
    if periods_per_year <= 0:
        raise PolicyError(f"periods_per_year must be positive, got {periods_per_year}")
    return np.asarray(sigma, dtype=float) * float(periods_per_year)


def correlation_from_covariance(sigma: np.ndarray) -> np.ndarray:
    """Correlation matrix implied by ``sigma`` (diagnostics)."""
    sigma = np.asarray(sigma, dtype=float)
    sd = np.sqrt(np.diag(sigma))
    if np.any(sd <= 0.0):
        raise PolicyError("covariance has a non-positive variance on the diagonal")
    return sigma / np.outer(sd, sd)
