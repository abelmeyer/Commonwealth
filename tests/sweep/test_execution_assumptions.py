"""Every sweep cell's fill assumption is chosen and stated (D-122 defect 2).

The defect: ``SweepHarness`` built its ``Engine`` with no ``fill_model``, so
every cell of every sweep silently took ``ImmediateFillModel`` — every order
filled, in full, at submission, with no queue and no latency. The optimistic
bound, taken by default and invisible in the output. The gauntlet-assembly
track found this from one direction and the T-0002 rehearsal found the same
class of defect from the other (D-122).

The default is deliberately unchanged: silently re-pricing every sweep
result that already exists would be a worse error than the omission. What
changed is that the assumption is now nameable, choosable, and per-cell
isolated.
"""
from __future__ import annotations

import pytest

from arena.fills import ImmediateFillModel, QueueFillModel, TouchFillModel
from arena.gaps import POLICY_FLATTEN, POLICY_IGNORE
from sweep import STATUS_FINISHED, ParameterGrid, SweepHarness
from tests.sweep.helpers import (
    SCOPE,
    flat_cost_model,
    make_frames,
    make_registry,
    momentum_factory,
)


def make_harness(**overrides):
    registry = overrides.pop("registry", None) or make_registry()[0]
    kwargs = dict(
        grid=ParameterGrid.from_axes({"lookback": [3, 6]}),
        strategy_factory=momentum_factory,
        frames=make_frames(),
        cost_model=flat_cost_model,
        registry=registry,
        sweep_id="testsweep",
        **SCOPE,
    )
    kwargs.update(overrides)
    return SweepHarness(**kwargs)


def _finished(result):
    return [c for c in result.cells if c.status == STATUS_FINISHED]


def test_the_default_fill_assumption_is_named_rather_than_absent():
    harness = make_harness()
    assert harness.fill_model_name == ImmediateFillModel.name
    result = harness.run()
    cells = _finished(result)
    assert cells
    assert {c.run_result.fill_model for c in cells} == {ImmediateFillModel.name}


@pytest.mark.parametrize("factory", [QueueFillModel, TouchFillModel])
def test_a_fill_model_factory_reaches_every_cell(factory):
    harness = make_harness(fill_model_factory=factory)
    assert harness.fill_model_name == factory.name
    cells = _finished(harness.run())
    assert len(cells) == 2
    assert {c.run_result.fill_model for c in cells} == {factory.name}


def test_each_cell_gets_its_own_fill_model_instance():
    """A shared instance would carry cell k's working orders into cell k+1.

    Fill models hold resting-order state; handing the same object to every
    cell would let one cell's unfilled quotes be filled off the next cell's
    events — a cross-contamination that no per-cell statistic could detect
    afterwards. Hence a factory rather than an instance in the API.
    """
    built = []

    def factory():
        model = QueueFillModel()
        built.append(model)
        return model

    harness = make_harness(fill_model_factory=factory)
    harness.run()
    # One built by fill_model_name, then one per cell — and all distinct.
    assert len(built) == len(set(id(m) for m in built))
    assert len(built) >= 2


def test_the_gap_policy_reaches_every_cell_and_defaults_to_flattening():
    """Recorder blackouts are handled per cell, not left to leak (defect 1)."""
    harness = make_harness()
    assert harness.gap_policy == POLICY_FLATTEN
    for cell in _finished(harness.run()):
        assert cell.run_result.gap_report.policy == POLICY_FLATTEN

    ignoring = make_harness(gap_policy=POLICY_IGNORE)
    for cell in _finished(ignoring.run()):
        assert cell.run_result.gap_report.policy == POLICY_IGNORE


def test_every_cell_reports_its_gap_accounting():
    """Even on clean synthetic data, "no blackouts" is asserted, not implied."""
    for cell in _finished(make_harness().run()):
        report = cell.run_result.gap_report
        assert report.n_gaps == 0
        assert report.blind_pnl_excluded_usd == 0.0
        assert report.summary() == "recorder gaps: none"
