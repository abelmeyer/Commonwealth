"""Ledoit-Wolf covariance shrinkage for the district factor models (SPEC §11).

SPEC §11: "Covariance: factor cov + idio var, **Ledoit-Wolf shrinkage
mandatory**." A factor covariance matrix here is small (a handful of style
factors) but estimated from a short, noisy time series of factor returns —
exactly the regime where the raw sample covariance overstates confidence in
correlations that are really just noise, which a mean-variance-style
consumer downstream (the pod optimizer, SPEC §11) would happily exploit.

This is Ledoit & Wolf (2004), *A well-conditioned estimator for large-
dimensional covariance matrices*: shrink the sample covariance toward a
scaled identity, with the shrinkage intensity chosen to minimise expected
squared Frobenius error. ``allocator.covariance`` implements the same paper
one level up (pod-level covariance) — the two are independent
implementations by design: this package owns nothing outside ``factors/``
per its charter, and the allocator's version is deliberately gated to a
live-evidence-only input type (``LiveScenarioSet``) that has no business
being reused for factor-return history, which may be backtest history.
Agreement between the two on the same numeric input is a cross-check, not a
dependency.
"""
from __future__ import annotations

from typing import Tuple

import numpy as np
import pandas as pd

from .errors import InsufficientDataError


def sample_covariance(panel: np.ndarray, ddof: int = 1) -> np.ndarray:
    """Unshrunk sample covariance of a ``(T observations, K series)`` panel.

    Exposed for the shrinkage diagnostics and for tests; production callers
    use :func:`ledoit_wolf_shrinkage`.
    """
    panel = np.asarray(panel, dtype=float)
    if panel.ndim != 2:
        raise InsufficientDataError(f"panel must be 2-D (T, K), got shape {panel.shape}")
    n = panel.shape[0]
    if ddof >= n:
        raise InsufficientDataError(
            f"ddof={ddof} with only {n} observations leaves no degrees of freedom"
        )
    k = panel.shape[1]
    return np.cov(panel, rowvar=False, ddof=ddof).reshape(k, k)


def ledoit_wolf_shrinkage(panel: np.ndarray) -> "Tuple[np.ndarray, float]":
    """Ledoit-Wolf shrinkage toward a scaled identity.

    ``panel`` is ``(T, K)``: T time observations of K series (factor
    returns, or any other returns panel). Returns ``(sigma, shrinkage)``
    where ``shrinkage`` in ``[0, 1]`` is the weight on the identity target —
    0 keeps the sample covariance untouched, 1 discards every estimated
    correlation as noise.

    Follows the 2004 paper's maximum-likelihood normalisation (divide by
    ``n``, not ``n-1``) throughout, because the optimal-intensity derivation
    is stated in those terms; mixing conventions would put the intensity on
    the wrong scale. When K=1 the target is exactly the sample variance
    (``d² = 0`` by construction — nothing to shrink toward), so this is the
    closed-form single-factor case ``tests/factors/test_covariance.py``
    pins: shrinkage is exactly 0.0 and the output is exactly the sample
    variance, for any input.

    The estimator preserves the trace exactly — total variance is
    redistributed across the diagonal, never created or destroyed.
    """
    panel = np.asarray(panel, dtype=float)
    if panel.ndim != 2:
        raise InsufficientDataError(f"panel must be 2-D (T, K), got shape {panel.shape}")
    n, k = panel.shape
    if n < 2:
        raise InsufficientDataError(f"ledoit_wolf_shrinkage needs at least 2 observations, got {n}")

    demeaned = panel - panel.mean(axis=0, keepdims=True)
    sample = demeaned.T @ demeaned / n

    mu = float(np.trace(sample) / k)
    target = mu * np.eye(k)

    # d² = ||S - mu*I||²_F / k — how far the sample sits from the target.
    d2 = float(np.sum((sample - target) ** 2) / k)

    # b̄² = (1/n²k) Σ_t ||x_t x_tᵀ - S||²_F — the estimation error in S itself.
    b_bar2 = 0.0
    for t in range(n):
        x = demeaned[t : t + 1, :]
        b_bar2 += float(np.sum((x.T @ x - sample) ** 2))
    b_bar2 /= (n ** 2) * k

    if d2 <= 0.0:
        # The sample covariance already *is* the target (k=1 always lands
        # here, since mu is defined as the sample's own trace/k). Nothing to
        # shrink toward; shrinkage is defined as 0 and the two matrices coincide.
        return sample, 0.0

    b2 = min(b_bar2, d2)
    shrinkage = b2 / d2
    sigma = shrinkage * target + (1.0 - shrinkage) * sample
    sigma = 0.5 * (sigma + sigma.T)
    return sigma, float(shrinkage)


def factor_covariance(
    factor_returns: pd.DataFrame, *, shrink: bool = True,
) -> "Tuple[pd.DataFrame, float]":
    """Labelled wrapper: ``factor_returns`` is ``(T periods, K factors)``.

    Returns ``(sigma, shrinkage)`` with ``sigma`` a ``K x K`` ``DataFrame``
    indexed and columned by the factor names, so callers never have to
    remember a column order. ``shrink=False`` returns the raw sample
    covariance with ``shrinkage=0.0`` — for diagnostics only; SPEC §11 makes
    shrinkage mandatory in production use.
    """
    panel = factor_returns.to_numpy(dtype=float)
    if shrink:
        sigma, shrinkage = ledoit_wolf_shrinkage(panel)
    else:
        sigma, shrinkage = sample_covariance(panel), 0.0
    labelled = pd.DataFrame(sigma, index=factor_returns.columns, columns=factor_returns.columns)
    return labelled, shrinkage


def idiosyncratic_variance(residuals: pd.DataFrame) -> pd.Series:
    """Per-asset variance of cross-sectional regression residuals — the
    diagonal ``D`` in the Barra decomposition ``Sigma = B Sigma_f Bᵀ + D``.

    ``residuals`` is ``(T periods, N assets)``. NaN for any asset with fewer
    than two non-NaN residual observations, never a fabricated small
    number — an under-observed asset's idiosyncratic risk is unknown, not
    negligible.
    """
    counts = residuals.count(axis=0)
    variances = residuals.var(axis=0, ddof=1)
    return variances.where(counts >= 2, other=float("nan"))


def factor_model_covariance(
    exposures: pd.DataFrame, factor_sigma: pd.DataFrame, idio_var: pd.Series,
) -> pd.DataFrame:
    """Asset-level covariance implied by the factor model: ``B Sigma_f Bᵀ + D``.

    ``exposures`` is ``(N assets, K factors)`` (e.g. the most recent
    cross-section from :func:`factors.exposures.cross_sectional_exposures`),
    ``factor_sigma`` is the ``K x K`` (shrunk) factor covariance from
    :func:`factor_covariance`, and ``idio_var`` is the per-asset
    idiosyncratic variance from :func:`idiosyncratic_variance`. Assets
    without a finite idiosyncratic variance are dropped rather than
    silently treated as zero-risk.
    """
    common_assets = [a for a in exposures.index if a in idio_var.index and pd.notna(idio_var[a])]
    if len(common_assets) < 1:
        raise InsufficientDataError(
            "factor_model_covariance needs at least one asset with a finite idiosyncratic variance"
        )
    b = exposures.loc[common_assets, factor_sigma.columns].to_numpy(dtype=float)
    sigma_f = factor_sigma.to_numpy(dtype=float)
    d = np.diag(idio_var.loc[common_assets].to_numpy(dtype=float))
    sigma_asset = b @ sigma_f @ b.T + d
    return pd.DataFrame(sigma_asset, index=common_assets, columns=common_assets)
