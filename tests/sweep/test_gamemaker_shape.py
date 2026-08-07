"""End-to-end: a sweep's output feeds the Gamemakers with zero glue.

Real ``costs.aggregate.cost`` (bridged via ``sweep.adapter``), real
``arena.Engine``, synthetic frames, fake MLflow client. The assertions are
that DSR, PBO and the plateau check consume ``SweepResult`` directly —
matrix shapes, alignment, and the sr_variance/N handoff all line up.
"""
from __future__ import annotations

import pytest

from costs.aggregate import AssetCostParams
from gamemaker.deflation import deflated_sharpe_ratio, sharpe_ratio
from gamemaker.pbo import probability_of_backtest_overfitting
from gamemaker.plateau import plateau_check
from sweep import ParameterGrid, SweepHarness, arena_cost_model
from tests.sweep.helpers import SCOPE, SYMBOL, make_frames, make_registry, momentum_factory

SYNTH_PARAMS = {
    SYMBOL: AssetCostParams(
        venue="SYNTH",
        spread_bps_median=4.0,
        spread_bps_std=2.0,
        sigma_daily=0.04,
        adv_usd=50_000_000.0,
        maker_fee_bps=16.0,
        taker_fee_bps=26.0,
    ),
}
NOTIONAL_PER_UNIT = {SYMBOL: 50_000.0}


@pytest.fixture(scope="module")
def sweep_result_and_registry():
    registry, _ = make_registry()
    harness = SweepHarness(
        grid=ParameterGrid.from_axes({"lookback": [3, 6, 12], "size": [0.5, 1.0]}),
        strategy_factory=momentum_factory,
        frames=make_frames(periods=200, seed=23),
        cost_model=arena_cost_model(SYNTH_PARAMS, NOTIONAL_PER_UNIT),
        registry=registry,
        sweep_id="e2e",
        **SCOPE,
    )
    return harness.run(), registry


def test_all_cells_finish_and_trade_under_the_real_cost_model(sweep_result_and_registry):
    result, registry = sweep_result_and_registry
    assert len(result.finished()) == 6
    assert registry.trial_count(family="momentum", district="D1") == 6
    for cell in result.cells:
        trade_log = cell.run_result.trade_log
        assert not trade_log.empty
        # the real cost stack prices every fill at a strictly positive cost
        assert (trade_log["bps_expected"] > 0).all()
        assert (trade_log["bps_std"] > 0).all()


def test_returns_matrix_is_t_by_n_on_the_shared_clock(sweep_result_and_registry):
    result, _ = sweep_result_and_registry
    matrix = result.returns_matrix()
    n_events = len(result.cells[0].run_result.equity_curve)
    assert matrix.shape == (n_events - 1, 6)
    assert list(matrix.columns) == [0, 1, 2, 3, 4, 5]
    # rows are the shared known_ts clock of the one event stream all cells ran
    for cell in result.finished():
        assert cell.returns.index.equals(matrix.index)


def test_pbo_consumes_the_matrix_directly(sweep_result_and_registry):
    result, _ = sweep_result_and_registry
    pbo = probability_of_backtest_overfitting(result.returns_matrix(), n_partitions=4)
    assert 0.0 <= pbo.pbo <= 1.0
    assert pbo.n_configs == 6


def test_dsr_consumes_returns_n_and_sr_variance_directly(sweep_result_and_registry):
    result, registry = sweep_result_and_registry
    sharpes = result.sharpes()
    assert len(sharpes) >= 2
    best = int(sharpes.idxmax())

    dsr = deflated_sharpe_ratio(
        result.returns_for(best),
        n_trials=registry.trial_count(family="momentum", district="D1"),
        sr_variance=result.sharpe_variance(),
    )
    assert dsr.n_trials == 6
    assert dsr.sr_star > 0  # 6 trials with real Sharpe dispersion deflate the bar upward
    assert 0.0 <= dsr.dsr <= 1.0
    assert dsr.verdict in ("strong", "conditional", "fail")


def test_cell_sharpes_match_the_gamemaker_definition(sweep_result_and_registry):
    result, _ = sweep_result_and_registry
    for cell in result.finished():
        if cell.sharpe is not None:
            assert cell.sharpe == pytest.approx(sharpe_ratio(cell.returns))


def test_plateau_check_consumes_the_sharpe_surface(sweep_result_and_registry):
    result, _ = sweep_result_and_registry
    sharpes = result.sharpes()
    assert len(sharpes) >= 3
    outcome = plateau_check(sharpes.to_numpy())
    assert outcome.n_cells == len(sharpes)
    assert isinstance(outcome.passed, bool)


def test_failed_cells_are_excluded_from_the_matrix_but_kept_in_the_record():
    registry, _ = make_registry()

    def factory(params):
        if params["lookback"] == 6:
            raise RuntimeError("this cell errors")
        return momentum_factory(params)

    harness = SweepHarness(
        grid=ParameterGrid.from_axes({"lookback": [3, 6, 12]}),
        strategy_factory=factory,
        frames=make_frames(periods=150, seed=5),
        cost_model=arena_cost_model(SYNTH_PARAMS, NOTIONAL_PER_UNIT),
        registry=registry,
        sweep_id="e2e-fail",
        **SCOPE,
    )
    result = harness.run()

    matrix = result.returns_matrix()
    assert list(matrix.columns) == [0, 2]  # cell 1 failed, columns keep grid indices
    assert len(result.cells) == 3  # ...but the record holds every planned cell
    assert registry.trial_count() == 3  # ...and so does the counter
    with pytest.raises(ValueError, match="no returns"):
        result.returns_for(1)


def test_no_trade_cell_yields_none_sharpe_not_a_crash():
    registry, _ = make_registry()

    def factory(params):
        if params["cell"] == "idle":
            return lambda ctx: []  # never trades: zero-variance returns
        return momentum_factory({"lookback": 4})

    harness = SweepHarness(
        grid=ParameterGrid([{"cell": "idle"}, {"cell": "active"}]),
        strategy_factory=factory,
        frames=make_frames(periods=150, seed=5),
        cost_model=arena_cost_model(SYNTH_PARAMS, NOTIONAL_PER_UNIT),
        registry=registry,
        sweep_id="e2e-idle",
        **SCOPE,
    )
    result = harness.run()

    idle, active = result.cells
    assert idle.status == active.status == "finished"
    assert idle.sharpe is None  # flat equity: Sharpe undefined, recorded as such
    assert active.sharpe is not None
    assert list(result.sharpes().index) == [1]
    with pytest.raises(ValueError, match=">= 2"):
        result.sharpe_variance()
