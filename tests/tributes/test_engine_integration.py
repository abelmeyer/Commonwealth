"""Every slate strategy is a genuine Arena ``Strategy`` callable end to end.

Synthetic streams only (``tools.synth_market_data``) — a clean run through
``arena.engine.Engine`` with a normal-looking ``RunResult``, proving the
implementations honor the Strategy protocol they claim, not just the
hand-built contexts in their unit tests.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.engine import Engine
from arena.events import build_event_stream
from cornucopia.recorder import schemas as S
from tests.arena.fakes import zero_cost_model
from tools.synth_market_data import generate_funding, generate_trades

from tributes import (
    CrossVenueLeadLagStrategy,
    FundingCarryStrategy,
    LiquidationCascadeReversalStrategy,
    OrderFlowImbalanceStrategy,
)

ASSET = "BTC-USD"


def _run(strategy, frames):
    events = build_event_stream(frames)
    return Engine(events, strategy, zero_cost_model).run()


def test_ofi_strategy_runs_cleanly_through_the_engine():
    trades = generate_trades(periods=400, seed=7, symbol=ASSET)
    result = _run(OrderFlowImbalanceStrategy(ASSET, window=10, threshold=0.5), {S.CHANNEL_TRADES: trades})
    assert len(result.equity_curve) == 400


def test_cascade_reversal_strategy_runs_cleanly_through_the_engine():
    trades = generate_trades(periods=400, seed=11, symbol=ASSET)
    strat = LiquidationCascadeReversalStrategy(
        ASSET, baseline_window=30, burst_window=5, hold=pd.Timedelta(seconds=10)
    )
    result = _run(strat, {S.CHANNEL_TRADES: trades})
    assert len(result.equity_curve) == 400


def test_funding_carry_strategy_runs_cleanly_through_the_engine():
    frames = pd.concat(
        [
            generate_funding(periods=30, seed=3, symbol="BTC-USD-PERP"),
            generate_funding(periods=30, seed=5, symbol="ETH-USD-PERP"),
        ],
        ignore_index=True,
    )
    result = _run(FundingCarryStrategy(min_dispersion=1e-6), {S.CHANNEL_FUNDING: frames})
    assert len(result.equity_curve) == 60


def test_lead_lag_strategy_runs_cleanly_through_the_engine():
    frames = pd.concat(
        [
            generate_trades(periods=200, seed=13, symbol=ASSET, venue="DEEP-VENUE"),
            generate_trades(periods=200, seed=17, symbol=ASSET, venue="THIN-VENUE"),
        ],
        ignore_index=True,
    )
    strat = CrossVenueLeadLagStrategy(
        ASSET, leader_venue="DEEP-VENUE", follower_venue="THIN-VENUE", gap_threshold=0.0001
    )
    result = _run(strat, {S.CHANNEL_TRADES: frames})
    assert len(result.equity_curve) == 400


@pytest.mark.parametrize(
    "factory",
    [
        lambda: OrderFlowImbalanceStrategy(ASSET, window=10),
        lambda: LiquidationCascadeReversalStrategy(ASSET),
        lambda: FundingCarryStrategy(),
        lambda: CrossVenueLeadLagStrategy(ASSET, leader_venue="A", follower_venue="B"),
    ],
)
def test_strategies_are_deterministic_per_stream(factory):
    """Same synthetic stream, fresh strategy instance -> identical fills."""
    trades = generate_trades(periods=300, seed=23, symbol=ASSET, venue="A")
    frames = {S.CHANNEL_TRADES: trades}
    first = _run(factory(), frames)
    second = _run(factory(), frames)
    # order_id is a process-global counter (arena.orders), so it is the one
    # column legitimately different between two identical runs.
    pd.testing.assert_frame_equal(
        first.trade_log.drop(columns=["order_id"]),
        second.trade_log.drop(columns=["order_id"]),
    )
    pd.testing.assert_frame_equal(first.equity_curve, second.equity_curve)
