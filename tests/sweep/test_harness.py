"""The N-integrity contract (Track J): a cell can never out-run the counter.

The property under test is structural, not statistical: **no cell executes
before every planned cell is registered as a trial**, so no sweep result can
exist whose cells were not all counted — whatever the cells themselves do
(raise, abort the sweep, or never run at all).
"""
from __future__ import annotations

import pytest

from sweep import (
    STATUS_ABANDONED,
    STATUS_FAILED,
    STATUS_FINISHED,
    ParameterGrid,
    SweepHarness,
)
from tests.sweep.helpers import (
    SCOPE,
    flat_cost_model,
    make_frames,
    make_registry,
    momentum_factory,
    raising_factory_for,
)


def make_harness(grid=None, factory=momentum_factory, registry=None, **overrides):
    registry = registry if registry is not None else make_registry()[0]
    kwargs = dict(
        grid=grid or ParameterGrid.from_axes({"lookback": [3, 6], "size": [0.5, 1.0]}),
        strategy_factory=factory,
        frames=make_frames(),
        cost_model=flat_cost_model,
        registry=registry,
        sweep_id="testsweep",
        **SCOPE,
    )
    kwargs.update(overrides)
    return SweepHarness(**kwargs), registry


# -- ordering: registration strictly precedes execution -----------------------

def test_every_cell_is_registered_before_the_first_cell_executes():
    registry, fake = make_registry()
    sequence = []
    original_create_run = fake.create_run

    def logging_create_run(*args, **kwargs):
        sequence.append("register")
        return original_create_run(*args, **kwargs)

    fake.create_run = logging_create_run

    def factory(params):
        sequence.append("execute")
        return momentum_factory(params)

    harness, _ = make_harness(factory=factory, registry=registry)
    harness.run()

    assert sequence == ["register"] * 4 + ["execute"] * 4


# -- a cell that raises is still a trial (RULES §7) ---------------------------

def test_factory_that_raises_still_increments_the_trial_count():
    grid = ParameterGrid.from_axes({"lookback": [3, 6], "size": [0.5, 1.0]})
    factory = raising_factory_for({"lookback": 6, "size": 1.0})
    harness, registry = make_harness(grid=grid, factory=factory)

    result = harness.run()

    assert registry.trial_count() == 4
    assert registry.trial_count(family="momentum", district="D1") == 4
    statuses = [c.status for c in result.cells]
    assert statuses.count(STATUS_FINISHED) == 3
    (failed,) = [c for c in result.cells if c.status == STATUS_FAILED]
    assert failed.params == {"lookback": 6, "size": 1.0}
    assert "RuntimeError" in failed.error
    assert failed.run_id  # the failed cell has an MLflow run like any other


def test_strategy_that_raises_mid_run_still_increments_the_trial_count():
    def factory(params):
        if params["lookback"] == 6:
            def exploding(ctx):
                raise ZeroDivisionError("boom mid-backtest")
            return exploding
        return momentum_factory(params)

    grid = ParameterGrid.from_axes({"lookback": [3, 6]})
    harness, registry = make_harness(grid=grid, factory=factory)
    result = harness.run()

    assert registry.trial_count() == 2
    assert result.by_status() == {STATUS_FINISHED: 1, STATUS_FAILED: 1, STATUS_ABANDONED: 0}
    (failed,) = [c for c in result.cells if c.status == STATUS_FAILED]
    assert "ZeroDivisionError" in failed.error


# -- aborted sweeps leave the remaining cells counted -------------------------

def test_abort_marks_remaining_cells_abandoned_but_all_are_trials():
    grid = ParameterGrid([{"lookback": 3}, {"lookback": -1}, {"lookback": 6}, {"lookback": 9}])

    def factory(params):
        if params["lookback"] < 0:
            raise ValueError("bad lookback")
        return momentum_factory(params)

    harness, registry = make_harness(grid=grid, factory=factory, on_error="abort")
    result = harness.run()

    assert registry.trial_count() == 4  # every planned cell counted regardless
    assert [c.status for c in result.cells] == [
        STATUS_FINISHED, STATUS_FAILED, STATUS_ABANDONED, STATUS_ABANDONED,
    ]
    for cell in result.cells:
        assert cell.run_id  # abandoned cells still point at their MLflow run


# -- registration failure => nothing executes ---------------------------------

def test_registration_failure_executes_no_cell_at_all():
    """If the counter cannot record a cell, no cell may run: results without
    counted trials must be impossible. (The cells registered before the
    failure stand — N only ever over-completes.)"""
    registry, fake = make_registry()
    original_create_run = fake.create_run
    calls = {"n": 0}

    def failing_create_run(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise ConnectionError("mlflow down")
        return original_create_run(*args, **kwargs)

    fake.create_run = failing_create_run
    executed = []

    def factory(params):
        executed.append(params)
        return momentum_factory(params)

    harness, _ = make_harness(factory=factory, registry=registry)
    with pytest.raises(ConnectionError):
        harness.run()

    assert executed == []  # not a single strategy was built, let alone run
    assert len(fake.runs) == 2  # the pre-failure registrations stand


# -- grid hygiene at the harness level ----------------------------------------

def test_run_fires_exactly_once():
    harness, _ = make_harness()
    harness.run()
    with pytest.raises(RuntimeError, match="already run"):
        harness.run()


def test_harness_exposes_no_cell_adding_api():
    mutators = ("add", "append", "extend", "insert")
    offenders = [
        name for name in dir(SweepHarness)
        if any(m in name.lower() for m in mutators)
    ]
    assert offenders == []


def test_harness_requires_a_parameter_grid():
    with pytest.raises(TypeError, match="ParameterGrid"):
        make_harness(grid=[{"lookback": 3}])


def test_grid_mutation_after_construction_does_not_reach_the_run():
    """The harness snapshots the grid; even hostile mutation of harness
    internals aside, the ParameterGrid itself hands out copies only."""
    grid = ParameterGrid([{"lookback": 3}, {"lookback": 6}])
    harness, registry = make_harness(grid=grid)
    cell = grid[0]
    cell["lookback"] = 999  # mutating the copy, the only thing reachable
    result = harness.run()
    assert registry.trial_count() == 2
    assert [c.params["lookback"] for c in result.cells] == [3, 6]


# -- registration payload -----------------------------------------------------

def test_every_registration_is_a_sweep_cell_with_the_plan_stamped_on_it():
    harness, registry = make_harness()
    harness.run()
    fake = registry._client  # the injected FakeMlflowClient
    assert len(fake.runs) == 4
    for index, run in enumerate(fake.runs):
        assert run.data.tags["kind"] == "sweep_cell"
        assert run.data.tags["tribute_id"] == SCOPE["tribute_id"]
        assert run.data.tags["family"] == SCOPE["family"]
        assert run.data.tags["district"] == SCOPE["district"]
        assert run.data.tags["git_sha"] == SCOPE["git_sha"]
        assert run.data.params["sweep_id"] == "testsweep"
        assert run.data.params["sweep_cell_index"] == index
        assert run.data.params["sweep_planned_cells"] == 4
        assert "lookback" in run.data.params and "size" in run.data.params


def test_data_range_tags_derive_from_the_frames():
    harness, registry = make_harness()
    harness.run()
    fake = registry._client
    for run in fake.runs:
        assert run.data.tags["data_start"] == "2026-01-01"
        assert run.data.tags["data_end"] == "2026-01-01"


def test_explicit_data_range_overrides_derivation():
    harness, registry = make_harness(data_start="2025-12-01", data_end="2026-02-01")
    harness.run()
    fake = registry._client
    assert fake.runs[0].data.tags["data_start"] == "2025-12-01"
    assert fake.runs[0].data.tags["data_end"] == "2026-02-01"


# -- per-cell isolation -------------------------------------------------------

def test_each_cell_gets_a_fresh_engine_and_portfolio():
    """Two cells with identical behaviour (distinct only in an ignored param)
    must produce identical equity curves — shared state would compound."""
    grid = ParameterGrid([{"lookback": 4, "noop": 1}, {"lookback": 4, "noop": 2}])
    harness, _ = make_harness(grid=grid)
    result = harness.run()
    first, second = result.cells
    assert first.status == second.status == STATUS_FINISHED
    assert first.run_result.equity_curve["equity"].tolist() == \
        second.run_result.equity_curve["equity"].tolist()
    assert not first.run_result.trade_log.empty  # the cells genuinely traded


def test_empty_event_stream_is_refused_at_construction():
    with pytest.raises(ValueError, match="empty event stream"):
        make_harness(frames={})
