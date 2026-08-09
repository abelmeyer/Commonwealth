"""The seam between a parameter sweep and the Gamemakers' input.

Two things are being protected here. The first is the counter: neither runner
may hand back a result for a cell the trial registry did not see, whatever
happened to that cell. The second is the honesty of the selection — the
configuration under judgment is the naive in-sample winner, deliberately,
because that is what a researcher actually does and precisely what SPEC §8
step 4 exists to price. A "robust" selection here would launder the selection
bias the gauntlet is trying to measure.

The last test runs the real Arena path end to end: synthetic frames through
``sweep.SweepHarness``, ``arena.Engine`` and the whole funnel. It asserts that
the wiring holds and that trials are counted — not that the toy strategy
produces any particular statistic, which would be a test of the fixture
rather than of the code.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from funnel.errors import UncountedTrialsError
from funnel.rehearsal import clean_frames, honest_sweep
from funnel.stages import StageName, StageOutcome
from funnel.sweeps import (
    ArenaSweepRunner,
    MatrixSweepRunner,
    SweepOutcome,
    build_label_times,
    select_best_in_sample,
    select_on_train_refit,
)
from sweep.grid import ParameterGrid
from tests.funnel.fakes import build_rig, make_registry
from tests.sweep.helpers import flat_cost_model, momentum_factory


# --- label intervals ---------------------------------------------------------


def test_label_intervals_span_the_declared_horizon():
    index = pd.date_range("2026-01-01", periods=6, freq="h", tz="UTC")
    labels = build_label_times(index, 2)
    assert labels.iloc[0] == index[2]
    assert labels.iloc[3] == index[5]


def test_the_last_labels_are_clipped_to_the_end_of_the_data():
    """A label cannot extend past the data, and inventing one would fabricate
    future information at exactly the point the purge protects."""
    index = pd.date_range("2026-01-01", periods=4, freq="h", tz="UTC")
    labels = build_label_times(index, 3)
    assert labels.iloc[-1] == index[-1]
    assert (labels <= index[-1]).all()


def test_a_zero_horizon_is_refused():
    index = pd.date_range("2026-01-01", periods=4, freq="h", tz="UTC")
    with pytest.raises(ValueError, match="horizon_bars"):
        build_label_times(index, 0)


# --- selection ---------------------------------------------------------------


def test_the_selected_configuration_is_the_in_sample_winner():
    assert select_best_in_sample(np.array([0.1, 0.9, 0.4])) == 1


def test_a_degenerate_column_is_never_selected():
    assert select_best_in_sample(np.array([-np.inf, 0.1, -np.inf])) == 1


def test_selecting_from_nothing_raises_rather_than_picking_zero():
    with pytest.raises(ValueError, match="no configuration"):
        select_best_in_sample(np.array([-np.inf, np.nan]))


def test_the_per_fold_refit_re_selects_on_the_training_rows_only():
    """The selection IS the model, so the walk-forward has to redo it."""
    rng = np.random.default_rng(0)
    matrix = rng.normal(0.0, 0.01, size=(20, 2))
    matrix[:10, 0] += 0.05  # column 0 is the clear winner on the first half
    matrix[10:, 1] += 0.05  # column 1 is the clear winner on the second half
    refit = select_on_train_refit(matrix)

    trained_on_first_half = refit(np.arange(10), np.arange(10, 20))
    # Chose column 0 on the training rows, then scored it out of sample — where
    # it is the loser. That gap is exactly what step 2 exists to expose.
    assert list(trained_on_first_half) == list(matrix[10:, 0])


def test_the_refit_makes_no_selection_when_the_fold_cannot_distinguish_one():
    """Reusing a globally-chosen column here would leak the full sample into
    the fold the purge exists to keep clean."""
    matrix = np.zeros((10, 2))
    matrix[:, 1] = 1.0  # both columns constant: no defined training Sharpe
    blend = select_on_train_refit(matrix)(np.arange(5), np.arange(5, 10))
    assert list(blend) == [0.5] * 5


# --- the counter guard -------------------------------------------------------


def test_an_outcome_with_fewer_trials_than_cells_is_refused():
    with pytest.raises(UncountedTrialsError, match="counter did not see"):
        SweepOutcome(
            sweep_output=None,
            trials=(),
            planned_cells=3,
            n_trades=1,
            data_start="2026-01-01",
            data_end="2026-01-02",
        )


def test_the_matrix_runner_registers_every_column_before_returning():
    registry, mlflow = make_registry()
    sweep = honest_sweep()
    outcome = sweep.runner(registry=registry, tribute_id="T-1001").run()

    assert len(outcome.trials) == outcome.planned_cells == 5
    assert registry.trial_count(family="carry", district="D1") == 5
    assert {r.data.tags["kind"] for r in mlflow.runs} == {"sweep_cell"}
    assert [r.data.params["sweep_cell_index"] for r in mlflow.runs] == [0, 1, 2, 3, 4]


def test_a_grid_runs_exactly_once():
    registry, _ = make_registry()
    runner = honest_sweep().runner(registry=registry, tribute_id="T-1002")
    runner.run()
    with pytest.raises(RuntimeError, match="already run"):
        runner.run()


def test_a_misaligned_param_grid_is_refused():
    registry, _ = make_registry()
    with pytest.raises(ValueError, match="must be aligned"):
        MatrixSweepRunner(
            returns_matrix=honest_sweep().returns_matrix,
            param_grid=[{"lookback": 1.0}],
            registry=registry,
            tribute_id="T-1003",
            family="carry",
            district="D1",
            git_sha="x",
            n_trades=1,
        )


def test_an_embargo_below_the_label_horizon_is_refused_up_front():
    """SPEC §8 step 2's floor, caught here rather than deep in the splitter."""
    registry, _ = make_registry()
    with pytest.raises(ValueError, match="below the label horizon"):
        MatrixSweepRunner(
            returns_matrix=honest_sweep().returns_matrix,
            param_grid=[{"lookback": float(x)} for x in (10, 15, 20, 25, 30)],
            registry=registry,
            tribute_id="T-1004",
            family="carry",
            district="D1",
            git_sha="x",
            n_trades=1,
            label_horizon_bars=8,
            embargo_bars=2,
        )


# --- the real Arena path -----------------------------------------------------


def arena_runner_factory(registry, tribute_id):
    return ArenaSweepRunner(
        grid=ParameterGrid.from_axes({"lookback": [4, 6, 8], "size": [0.5]}),
        strategy_factory=momentum_factory,
        frames=clean_frames(periods=200, seed=3),
        cost_model=flat_cost_model,
        registry=registry,
        tribute_id=tribute_id,
        family="carry",
        district="D1",
        git_sha="deadbee",
        label_horizon_bars=4,
        regime_labels=None,
        sweep_id="wiring",
    )


def test_the_real_arena_path_runs_the_whole_funnel(tmp_path):
    """End to end: synthetic frames -> SweepHarness -> arena.Engine -> §8 2-6.

    Asserts the wiring and the bookkeeping. It deliberately does NOT assert a
    disposition: the toy momentum strategy on a random walk has no edge, and
    pinning whichever gate happens to catch that would be a test of the
    fixture, not of the funnel.
    """
    record = build_rig(
        tmp_path, runner_factory=arena_runner_factory, tribute_id="T-1005"
    ).run()

    assert record.stage(StageName.DATA_INTEGRITY).outcome is StageOutcome.PASSED
    assert record.stage(StageName.SWEEP).outcome is StageOutcome.PASSED
    assert record.n_trials_registered == 3
    assert record.trial_count_after - record.trial_count_before == 3

    sweep = record.artifact("sweep.summary").payload
    assert sweep["detail"]["source"].startswith("arena")
    assert sweep["n_trades"] > 0, "the toy strategy never traded — the wiring is dead"
    assert "lookback" in sweep["selected_params"]

    verdict = record.artifact("gamemaker.verdict").payload
    assert verdict["n_trials"] == 3
    assert verdict["holdout"].startswith("not run")
    assert record.can_graduate is False
