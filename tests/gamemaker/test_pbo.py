"""PBO via CSCV against synthetic sweeps with known answers (SPEC §8.4, AFML ch.11).

The acceptance criteria this file enforces:
* a planted-overfit sweep — every configuration is a regime-local fluke —
  shows PBO > 0.5 (a Graveyard offense, SPEC §9);
* pure noise sits near PBO ≈ 0.5 (in-sample selection predicts nothing);
* one genuinely skilled configuration drives PBO under the 0.20 pass bar;
* a tiny S=2, N=2 case is verified against fully hand-worked ranks/logits;
* tie and degeneracy semantics are pinned (average ranks; λ=0 counts as
  overfit; constant configurations can never be selected).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from gamemaker.pbo import probability_of_backtest_overfitting


def test_planted_overfit_sweep_fails_with_pbo_above_half():
    # 8 configurations, each profitable ONLY in its own block of time and
    # bleeding everywhere else: the in-sample winner is always a fluke whose
    # hot block is in-sample, so out-of-sample it ranks at the bottom.
    n_partitions, block_len, n_configs = 8, 10, 8
    rng = np.random.default_rng(3)
    matrix = np.full((n_partitions * block_len, n_configs), -0.01)
    matrix += rng.normal(0.0, 0.001, size=matrix.shape)
    for i in range(n_configs):
        matrix[i * block_len : (i + 1) * block_len, i] += 0.06
    result = probability_of_backtest_overfitting(matrix, n_partitions=n_partitions)
    assert result.pbo > 0.5  # the SPEC §9 Graveyard line
    assert result.pbo == pytest.approx(1.0)
    assert result.n_combinations == math.comb(8, 4)


def test_pure_noise_sits_near_one_half():
    rng = np.random.default_rng(5)
    matrix = rng.normal(0.0, 0.01, size=(160, 20))
    result = probability_of_backtest_overfitting(matrix, n_partitions=8)
    assert 0.3 < result.pbo < 0.7


def test_genuine_skill_passes_below_the_bar():
    rng = np.random.default_rng(9)
    matrix = rng.normal(0.0, 0.01, size=(160, 20))
    matrix[:, 4] += 0.012  # one configuration with a real edge
    result = probability_of_backtest_overfitting(matrix, n_partitions=8)
    assert result.pbo < 0.20


def test_hand_worked_two_block_case():
    # S=2, N=2, block length 2 -> C(2,1)=2 combinations, workable by hand.
    #   config A: block1 [0.03, 0.01]   (SR 1.414), block2 [-0.02, -0.01] (SR<0)
    #   config B: block1 [0.002, 0.001] (SR 2.121), block2 [0.001, 0.003] (SR 1.414)
    # IS=block1: B wins IS (2.121 > 1.414); OOS=block2 B (1.414) beats A -> rank 2,
    #   ω = 2/3, λ = ln 2.
    # IS=block2: B wins IS (A is negative); OOS=block1 B (2.121) beats A -> rank 2,
    #   ω = 2/3, λ = ln 2. So PBO = 0.
    matrix = np.array(
        [
            [0.03, 0.002],
            [0.01, 0.001],
            [-0.02, 0.001],
            [-0.01, 0.003],
        ]
    )
    result = probability_of_backtest_overfitting(matrix, n_partitions=2)
    assert result.pbo == 0.0
    assert result.relative_ranks == pytest.approx([2 / 3, 2 / 3])
    assert result.logits == pytest.approx([math.log(2), math.log(2)])


def test_hand_worked_case_where_winner_always_flips():
    # config A: great in block1 (SR 1.414), terrible in block2.
    # config B: weak in block1 ([0.001, -0.0005], SR ≈ 0.236), strong in
    #   block2 ([0.002, 0.001], SR ≈ 2.121).
    #   IS=block1 -> A selected; OOS=block2 A loses to B -> ω=1/3, λ=-ln2.
    #   IS=block2 -> B selected; OOS=block1 B loses to A -> ω=1/3, λ=-ln2.
    # Every combination's winner underperforms OOS: PBO = 1.
    matrix = np.array(
        [
            [0.03, 0.001],
            [0.01, -0.0005],
            [-0.02, 0.002],
            [-0.01, 0.001],
        ]
    )
    result = probability_of_backtest_overfitting(matrix, n_partitions=2)
    assert result.pbo == 1.0
    assert result.logits == pytest.approx([-math.log(2), -math.log(2)])


def test_identical_configurations_tie_to_the_median_and_count_as_overfit():
    # All columns identical: the OOS rank is an exact tie -> ω = 0.5, λ = 0,
    # and λ <= 0 counts as overfit by convention. Selection among clones has
    # no OOS edge, so PBO = 1 is the honest degenerate answer.
    rng = np.random.default_rng(1)
    column = rng.normal(0.0, 0.01, size=16)
    matrix = np.tile(column[:, None], (1, 3))
    result = probability_of_backtest_overfitting(matrix, n_partitions=2)
    assert result.pbo == 1.0
    assert result.logits == pytest.approx([0.0, 0.0])
    assert result.relative_ranks == pytest.approx([0.5, 0.5])


def test_dataframe_input_and_row_trimming_are_reported():
    rng = np.random.default_rng(2)
    frame = pd.DataFrame(rng.normal(0.0, 0.01, size=(17, 4)))
    result = probability_of_backtest_overfitting(frame, n_partitions=8)
    assert result.n_dropped_rows == 1  # 17 rows -> 8 blocks of 2, one dropped
    assert result.n_configs == 4
    assert result.n_partitions == 8


def test_constant_column_can_never_be_selected():
    rng = np.random.default_rng(4)
    matrix = rng.normal(0.0, 0.01, size=(32, 3))
    matrix[:, 0] = 0.05  # constant: infinite-looking mean, zero variance
    result = probability_of_backtest_overfitting(matrix, n_partitions=4)
    assert np.isfinite(result.logits).all()


def test_input_validation():
    rng = np.random.default_rng(0)
    good = rng.normal(size=(32, 3))
    with pytest.raises(ValueError, match="even"):
        probability_of_backtest_overfitting(good, n_partitions=7)
    with pytest.raises(ValueError, match="2 configurations"):
        probability_of_backtest_overfitting(good[:, :1], n_partitions=4)
    with pytest.raises(ValueError, match="2-D"):
        probability_of_backtest_overfitting(good[:, 0], n_partitions=4)
    with pytest.raises(ValueError, match="rows"):
        probability_of_backtest_overfitting(good[:8], n_partitions=8)
    bad = good.copy()
    bad[0, 0] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        probability_of_backtest_overfitting(bad, n_partitions=4)
    with pytest.raises(ValueError, match="constant in-sample"):
        probability_of_backtest_overfitting(np.ones((16, 3)), n_partitions=4)
