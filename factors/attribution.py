"""Factor attribution for judged tributes (SPEC §11, Track BA).

"Every tribute gets factor attribution; 'alpha' that is repackaged beta is
reported as such." This module is the function that makes that sentence
executable: given a tribute's already-computed return series (Arena output
— this module does not compute returns from prices, it consumes them) and a
factor-return panel (:mod:`factors.model`'s cross-sectional output, or any
other K-factor return series a caller supplies), it regresses the tribute
onto the factors via ordinary least squares and reports how much of the
return is explained by known, priced exposures versus genuinely
unexplained (idiosyncratic alpha).

The regression is deliberately plain OLS with an intercept — the
identifiability question this module answers is "how much of this return
moves with known factors", which is a fitting problem, not a risk-forecast
problem (that is :mod:`factors.covariance`'s job). Keeping it separate means
a caller can attribute returns even when a shrunk factor covariance is not
available yet (e.g. too short a factor-return history to shrink but long
enough to regress against).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .errors import InsufficientDataError

DEFAULT_REPACKAGED_BETA_R_SQUARED_THRESHOLD = 0.5


@dataclass(frozen=True)
class AttributionResult:
    """One tribute's factor attribution.

    ``loadings`` and ``factor_contribution`` are indexed by factor name.
    The bookkeeping identity ``total_return == alpha * n_periods +
    factor_contribution.sum() + residual_contribution`` holds up to floating
    point — every dollar of return is accounted for as alpha, a named
    factor, or idiosyncratic residual, none invented and none dropped.
    """

    alpha: float
    loadings: pd.Series
    r_squared: float
    factor_contribution: pd.Series
    residual_contribution: float
    total_return: float
    n_periods: int
    is_repackaged_beta: bool


def attribute_returns(
    target_returns: pd.Series,
    factor_returns: pd.DataFrame,
    *,
    repackaged_beta_r_squared_threshold: float = DEFAULT_REPACKAGED_BETA_R_SQUARED_THRESHOLD,
) -> AttributionResult:
    """Regress ``target_returns`` on ``factor_returns``; report the decomposition.

    ``target_returns`` is any return series — a judged tribute's realized
    per-period returns are the intended use, but nothing here is
    tribute-specific. ``factor_returns`` is ``(T periods, K factors)``.
    Aligned on the intersection of both indices (inner join; a period
    missing from either side is excluded, never imputed). Needs at least
    ``K + 2`` aligned periods (``K + 1`` parameters — the intercept plus one
    loading per factor — leaving at least one residual degree of freedom).

    ``is_repackaged_beta`` is a plain, documented heuristic: ``True`` when
    ``r_squared >= repackaged_beta_r_squared_threshold``, i.e. the named
    factors explain most of the return's variance regardless of how large
    ``alpha`` looks in isolation. It is not a significance test — it is the
    trigger SPEC §11 asks for to make sure a return dominated by known beta
    is never reported as if it were pure skill.

    A target with **no resolvable variance** — flat because the tribute was
    hedged, benched, or simply never filled — has no variance for the factors
    to explain, so ``r_squared`` is ``nan`` and ``is_repackaged_beta`` is
    ``False``. R² is a *share of variance*; on a series with none, the ratio
    is 0/0 and any number it produces is an artefact of floating point, not a
    fit. The degeneracy test is scale-relative (see the floor derived in the
    body) rather than an exact ``ss_tot == 0.0``, because for most constants
    the sum of squared deviations comes out ~1e-30 rather than exactly zero,
    and the exact test therefore missed almost every real case: a flat return
    was convicted of disguised beta at a reported R² of 1.00. Note that "no
    evidence" here still reports ``is_repackaged_beta=False``; whether a
    NaN R² should instead read as *unknown* rather than *not repackaged* is a
    separate open finding (``tests/redteam_ii`` F3), and is deliberately not
    settled here.
    """
    aligned = target_returns.to_frame("target").join(factor_returns, how="inner").dropna()
    k = factor_returns.shape[1]
    if len(aligned) < k + 2:
        raise InsufficientDataError(
            f"attribute_returns needs at least {k + 2} aligned periods "
            f"({k} factors + intercept + 1 residual degree of freedom), got {len(aligned)}"
        )

    factor_names = list(factor_returns.columns)
    y = aligned["target"].to_numpy(dtype=float)
    f = aligned[factor_names].to_numpy(dtype=float)
    x = np.column_stack([np.ones(len(aligned)), f])

    coefficients, _, _, _ = np.linalg.lstsq(x, y, rcond=None)
    alpha = float(coefficients[0])
    loadings = pd.Series(coefficients[1:], index=factor_names)

    fitted = x @ coefficients
    residuals = y - fitted

    n_periods = len(aligned)

    ss_res = float(np.sum(residuals ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))

    # Degeneracy floor, derived from the target's own scale rather than picked
    # as a round number. A series that never moved has ss_tot == 0 in exact
    # arithmetic but not in floating point: the sample mean is fl(Σy/n), whose
    # error against the true mean is bounded by n·ε·max|y| for the worst
    # summation order (ε = 2⁻⁵² = the double-precision unit roundoff, and numpy's
    # pairwise summation does far better than that bound — deliberately keeping
    # the loose one, since being generous here only ever refuses to compute an
    # R², never invents one). Every deviation y_i − ȳ is then at most that same
    # n·ε·max|y|, so a constant series can produce at most
    #     ss_tot ≤ n · (n · ε · max|y|)² = n³ · ε² · max|y|².
    # At or below that, ss_tot is representation dust and 1 − ss_res/ss_tot is a
    # ratio of two noise terms — the value that reported R² = 1.00 on a flat
    # return with fitted loadings of 1e-15. Above it, the movement is resolvable
    # at double precision and the ratio means something.
    #
    # Scaling with max|y| rather than with the returns' dispersion is the point:
    # the dust comes from *representing* the level, so a flat series at 1.1
    # carries ~1e-16 of it while a flat series at 0.0 carries none.
    scale = float(np.max(np.abs(y)))
    ss_tot_floor = n_periods ** 3 * float(np.finfo(float).eps) ** 2 * scale ** 2
    r_squared = float("nan") if ss_tot <= ss_tot_floor else 1.0 - ss_res / ss_tot

    factor_contribution = pd.Series(
        {name: float(loadings[name] * aligned[name].sum()) for name in factor_names},
    )
    residual_contribution = float(residuals.sum())
    total_return = float(y.sum())

    is_repackaged = (
        not np.isnan(r_squared) and r_squared >= repackaged_beta_r_squared_threshold
    )

    return AttributionResult(
        alpha=alpha,
        loadings=loadings,
        r_squared=r_squared,
        factor_contribution=factor_contribution,
        residual_contribution=residual_contribution,
        total_return=total_return,
        n_periods=n_periods,
        is_repackaged_beta=is_repackaged,
    )
