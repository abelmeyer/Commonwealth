"""Probability of Backtest Overfitting via CSCV (AFML ch.11; SPEC §8 Gamemaker 4).

CSCV (combinatorially symmetric cross-validation, Bailey, Borwein, López de
Prado & Zhu) asks: when we pick the best-looking configuration in sample,
how often does it underperform the median configuration out of sample?

Procedure, per the paper:

1. Take the T×N matrix of per-period returns for the N configurations of one
   strategy sweep. Split its rows, in time order, into S equal blocks.
2. For each of the C(S, S/2) ways to choose S/2 blocks as the in-sample set:
   concatenate them, rank configurations by in-sample Sharpe, take the best
   n*; then rank n* by Sharpe on the complementary out-of-sample blocks.
3. The relative rank ω = rank/(N+1) ∈ (0,1) becomes a logit
   λ = ln(ω/(1-ω)). PBO is the fraction of combinations with λ <= 0 — the
   in-sample winner landing at or below the out-of-sample median.

Bands (SPEC §8): PBO < 0.20 pass; 0.20–0.50 conditional; > 0.50 fail — and
PBO > 0.5 is a Graveyard offense (SPEC §9).

Implementation notes (each flagged in the PR for a DECISIONS entry):
* Rows beyond the largest multiple of S are dropped from the END of the
  matrix (most recent rows) and reported in ``n_dropped_rows`` — never
  silently.
* Ties in the out-of-sample ranking get average ranks; the in-sample argmax
  breaks ties by first index. λ = 0 (exactly median) counts as overfit.
* A configuration with zero return variance in a sample gets Sharpe -inf
  there: a degenerate constant series can never be "best".

Implemented from the paper, not imported (D-010). Sharpe ratios are computed
from per-block sums and sums-of-squares so the C(S, S/2) loop is O(N) per
combination, not O(T·N).
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Union

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PboResult:
    """CSCV outcome: the headline PBO plus the full logit distribution."""

    pbo: float
    logits: np.ndarray  # λ per combination, length C(S, S/2)
    relative_ranks: np.ndarray  # ω per combination
    n_configs: int
    n_partitions: int
    n_combinations: int
    n_dropped_rows: int


def _sharpe_from_sums(s1: np.ndarray, s2: np.ndarray, n: int) -> np.ndarray:
    """Vector of Sharpe ratios from per-config sum and sum-of-squares."""
    mean = s1 / n
    var = np.maximum(s2 - n * mean**2, 0.0) / (n - 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sr = np.where(var > 0, mean / np.sqrt(var), -np.inf)
    return sr


def probability_of_backtest_overfitting(
    returns_matrix: Union[np.ndarray, pd.DataFrame],
    n_partitions: int = 16,
) -> PboResult:
    """PBO of a strategy sweep from its T×N per-period returns matrix.

    Rows are time (all configurations aligned on the same clock), columns are
    the N configurations of the sweep. ``n_partitions`` is CSCV's S: even,
    >= 2, with at least 2 rows per block. Default S=16 gives C(16,8)=12870
    combinations, as in the paper.
    """
    matrix = np.asarray(returns_matrix, dtype=float)
    if matrix.ndim != 2:
        raise ValueError(f"returns_matrix must be 2-D (T×N), got shape {matrix.shape}")
    t_rows, n_configs = matrix.shape
    if n_configs < 2:
        raise ValueError(f"need at least 2 configurations to rank, got {n_configs}")
    if int(n_partitions) != n_partitions or n_partitions < 2 or n_partitions % 2:
        raise ValueError(f"n_partitions must be an even integer >= 2, got {n_partitions!r}")
    if not np.isfinite(matrix).all():
        raise ValueError("returns_matrix contains NaN/inf")

    block_len = t_rows // n_partitions
    if block_len < 2:
        raise ValueError(
            f"{t_rows} rows over {n_partitions} partitions leaves {block_len} rows "
            "per block; need >= 2 for a variance"
        )
    n_dropped = t_rows - block_len * n_partitions
    trimmed = matrix[: block_len * n_partitions]

    # Per-block sufficient statistics: shape (S, N) each.
    blocks = trimmed.reshape(n_partitions, block_len, n_configs)
    block_sum = blocks.sum(axis=1)
    block_sumsq = (blocks**2).sum(axis=1)
    total_sum = block_sum.sum(axis=0)
    total_sumsq = block_sumsq.sum(axis=0)
    half = n_partitions // 2
    n_half = block_len * half

    logits = []
    ranks = []
    for combo in itertools.combinations(range(n_partitions), half):
        idx = list(combo)
        is_s1 = block_sum[idx].sum(axis=0)
        is_s2 = block_sumsq[idx].sum(axis=0)
        sr_is = _sharpe_from_sums(is_s1, is_s2, n_half)
        if not np.isfinite(sr_is).any():
            raise ValueError("every configuration is constant in-sample — PBO undefined")
        best = int(np.argmax(sr_is))
        sr_oos = _sharpe_from_sums(total_sum - is_s1, total_sumsq - is_s2, n_half)
        # Ascending average rank of the in-sample winner out of sample.
        rank = (
            np.sum(sr_oos < sr_oos[best]) + (np.sum(sr_oos == sr_oos[best]) + 1) / 2
        )
        omega = rank / (n_configs + 1)
        ranks.append(omega)
        logits.append(math.log(omega / (1 - omega)))

    logits_arr = np.asarray(logits)
    return PboResult(
        pbo=float(np.mean(logits_arr <= 0)),
        logits=logits_arr,
        relative_ranks=np.asarray(ranks),
        n_configs=n_configs,
        n_partitions=int(n_partitions),
        n_combinations=len(logits),
        n_dropped_rows=n_dropped,
    )
