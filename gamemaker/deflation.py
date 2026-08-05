"""Deflated Sharpe Ratio (Bailey & López de Prado; SPEC §8 Gamemaker 3).

The DSR answers: given that N strategies were tried, what is the probability
that this one's observed Sharpe ratio beats the best Sharpe pure chance would
have produced across those N trials?

Formulas exactly as pre-registered in SPEC §8:

    SR* = sqrt(V[SR_n]) * ((1-γ)·Φ⁻¹(1-1/N) + γ·Φ⁻¹(1-1/(N·e)))
    DSR = Φ( (SR - SR*)·sqrt(T-1) / sqrt(1 - γ₃·SR + ((γ₄-1)/4)·SR²) )

with γ the Euler–Mascheroni constant, γ₃/γ₄ the observed skewness and raw
(non-excess, Gaussian=3) kurtosis of the returns, T the number of return
observations, and N the trial count. All Sharpe ratios here are PER-PERIOD
(not annualized) and must share the frequency of the returns series.

N is NEVER computed here. ``deflated_sharpe_from_registry`` reads it from
the MLflow trial counter via ``cornucopia.trials.TrialRegistry.trial_count``
(D-003: the bar rises with every trial; D-010: math implemented, not
imported). Φ and Φ⁻¹ come from stdlib ``statistics.NormalDist`` — no scipy
dependency.

Verdict bands (SPEC §8 / RULES §2): DSR >= 0.95 strong; 0.80–0.95
conditional (more data → Cryochamber); < 0.80 fail.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from statistics import NormalDist
from typing import TYPE_CHECKING, Optional, Sequence, Union

import numpy as np

if TYPE_CHECKING:  # import for annotations only; runtime stays duck-typed
    from cornucopia.trials import TrialRegistry

EULER_GAMMA = 0.5772156649015329
STRONG_BAR = 0.95
PASS_BAR = 0.80

_NORM = NormalDist()

log = logging.getLogger("gamemaker.deflation")

Returns = Union[Sequence[float], np.ndarray, "pd.Series"]  # noqa: F821 - doc alias


def _as_returns_array(returns: Returns) -> np.ndarray:
    arr = np.asarray(returns, dtype=float).ravel()
    if arr.size < 2:
        raise ValueError(f"need at least 2 return observations, got {arr.size}")
    if not np.isfinite(arr).all():
        raise ValueError("returns contain NaN/inf")
    return arr


def sharpe_ratio(returns: Returns) -> float:
    """Per-period Sharpe ratio: mean / sample std (ddof=1). Not annualized."""
    arr = _as_returns_array(returns)
    std = arr.std(ddof=1)
    if std == 0:
        raise ValueError("returns have zero variance — Sharpe ratio undefined")
    return float(arr.mean() / std)


def _moments(arr: np.ndarray) -> tuple[float, float]:
    """(skewness γ₃, raw kurtosis γ₄) via population central moments."""
    centered = arr - arr.mean()
    m2 = float(np.mean(centered**2))
    if m2 == 0:
        raise ValueError("returns have zero variance — moments undefined")
    skew = float(np.mean(centered**3) / m2**1.5)
    kurt = float(np.mean(centered**4) / m2**2)
    return skew, kurt


def expected_max_sharpe(n_trials: int, sr_variance: float) -> float:
    """SR*: the expected maximum Sharpe of n_trials skill-less strategies.

    SPEC §8: sqrt(V[SR_n]) * ((1-γ)·Φ⁻¹(1-1/N) + γ·Φ⁻¹(1-1/(N·e))), where
    V[SR_n] is the variance of the estimated Sharpe ratios across the N
    trials in scope. With a single trial there is no selection effect and
    the threshold is 0 (the formula's Φ⁻¹(0) = -inf does not apply).
    """
    if int(n_trials) != n_trials or n_trials < 1:
        raise ValueError(f"n_trials must be an integer >= 1, got {n_trials!r}")
    if sr_variance < 0:
        raise ValueError(f"sr_variance must be >= 0, got {sr_variance!r}")
    if n_trials == 1 or sr_variance == 0:
        # No deflation applied — correct when the trial genuinely stood alone,
        # but say so out loud (D-057). In practice a real judgment follows a
        # sweep that logged many cells, so N=1 at judgment time is far more
        # likely to mean the counter never saw them than to mean an honestly
        # unselected strategy. Undeflated is the EASIER bar, so a silent zero
        # here is the one degradation that could wave a fake edge through.
        log.warning(
            "SR* = 0 (no deflation): n_trials=%d, sr_variance=%g. If a sweep "
            "produced this tribute, its cells did not reach the trial counter "
            "— verify registration before trusting this DSR.",
            n_trials, sr_variance,
        )
        return 0.0
    n = float(n_trials)
    return math.sqrt(sr_variance) * (
        (1 - EULER_GAMMA) * _NORM.inv_cdf(1 - 1 / n)
        + EULER_GAMMA * _NORM.inv_cdf(1 - 1 / (n * math.e))
    )


def probabilistic_sharpe_ratio(returns: Returns, benchmark_sr: float) -> float:
    """PSR: P[true SR > benchmark_sr], with skew/kurtosis-adjusted SR error.

    Φ( (SR - SR_benchmark)·sqrt(T-1) / sqrt(1 - γ₃·SR + ((γ₄-1)/4)·SR²) ).
    The DSR is this with benchmark_sr = SR*.
    """
    arr = _as_returns_array(returns)
    sr = sharpe_ratio(arr)
    skew, kurt = _moments(arr)
    radicand = 1 - skew * sr + (kurt - 1) / 4 * sr**2
    if radicand <= 0:
        raise ValueError(
            f"non-positive variance term {radicand:.6g} for SR={sr:.4g}, "
            f"skew={skew:.4g}, kurtosis={kurt:.4g} — higher moments too "
            "pathological for the PSR normal approximation"
        )
    z = (sr - benchmark_sr) * math.sqrt(arr.size - 1) / math.sqrt(radicand)
    return _NORM.cdf(z)


@dataclass(frozen=True)
class DsrResult:
    """One tribute's DSR judgment, with every input pinned for the record."""

    dsr: float
    sharpe: float
    sr_star: float
    n_trials: int
    n_obs: int
    skew: float
    kurtosis: float
    sr_variance: float
    verdict: str  # "strong" | "conditional" | "fail" (SPEC §8 bands)


def _verdict(dsr: float) -> str:
    if dsr >= STRONG_BAR:
        return "strong"
    if dsr >= PASS_BAR:
        return "conditional"
    return "fail"


def deflated_sharpe_ratio(returns: Returns, n_trials: int, sr_variance: float) -> DsrResult:
    """DSR of a returns series given the trial count and cross-trial SR variance.

    ``n_trials`` must come from the trial counter (see
    ``deflated_sharpe_from_registry``); ``sr_variance`` is the variance of
    the estimated per-period Sharpe ratios across those trials.
    """
    arr = _as_returns_array(returns)
    sr_star = expected_max_sharpe(n_trials, sr_variance)
    skew, kurt = _moments(arr)
    dsr = probabilistic_sharpe_ratio(arr, sr_star)
    return DsrResult(
        dsr=dsr,
        sharpe=sharpe_ratio(arr),
        sr_star=sr_star,
        n_trials=int(n_trials),
        n_obs=int(arr.size),
        skew=skew,
        kurtosis=kurt,
        sr_variance=float(sr_variance),
        verdict=_verdict(dsr),
    )


def deflated_sharpe_from_registry(
    returns: Returns,
    registry: "TrialRegistry",
    *,
    sr_variance: float,
    family: Optional[str] = None,
    district: Optional[str] = None,
) -> DsrResult:
    """DSR with N read live from the MLflow trial counter (RULES §2).

    ``registry`` is a ``cornucopia.trials.TrialRegistry``; N is its
    ``trial_count`` for the tribute's family × district scope (both None →
    the global counter). Counting semantics live entirely in cornucopia —
    this function only consumes the number.
    """
    n_trials = registry.trial_count(family=family, district=district)
    if n_trials < 1:
        raise ValueError(
            f"trial counter returned {n_trials} for family={family!r}, "
            f"district={district!r} — the tribute under judgment must itself "
            "be a registered trial (D-003)"
        )
    return deflated_sharpe_ratio(returns, n_trials=n_trials, sr_variance=sr_variance)
