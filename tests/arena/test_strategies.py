"""Reference strategies: momentum and mean-reversion (SPEC §6)."""
from __future__ import annotations

import pandas as pd
import pytest

from arena.engine import Engine
from arena.events import build_event_stream
from arena.orders import Side
from cornucopia.recorder import schemas as S
from tests.arena.fakes import zero_cost_model
from tools.synth_market_data import generate_trades

from arena.strategies import MeanReversionStrategy, MomentumStrategy

ASSET = "BTC-USDT-PERP"
TS = pd.Timestamp("2026-01-01T00:00:00Z")


def _ctx(mid_price, known_ts=TS):
    from arena.engine import EventContext
    from arena.events import MarketEvent
    from arena.portfolio import Portfolio

    event = MarketEvent(
        channel=S.CHANNEL_TRADES, known_ts=known_ts, event_ts=known_ts,
        venue="SYNTH", symbol=ASSET, fields={},
    )
    return EventContext(event=event, known_ts=known_ts, mid_prices={ASSET: mid_price}, portfolio=Portfolio(1_000_000.0))


def test_momentum_returns_none_before_window_fills():
    strat = MomentumStrategy(ASSET, window=5)
    for price in [100.0, 101.0, 102.0]:
        assert strat(_ctx(price)) is None


def test_momentum_buys_on_positive_trailing_return():
    strat = MomentumStrategy(ASSET, window=3, size=2.0)
    prices = [100.0, 100.0, 100.0, 105.0]  # rising over the window -> BUY
    orders = None
    for price in prices:
        orders = strat(_ctx(price))
    assert orders is not None
    [order] = orders
    assert order.side is Side.BUY
    assert order.size == 2.0


def test_momentum_sells_on_negative_trailing_return():
    strat = MomentumStrategy(ASSET, window=3, size=2.0)
    prices = [100.0, 100.0, 100.0, 95.0]  # falling over the window -> SELL
    orders = None
    for price in prices:
        orders = strat(_ctx(price))
    assert orders is not None
    [order] = orders
    assert order.side is Side.SELL


def test_momentum_does_not_resignal_while_direction_holds():
    strat = MomentumStrategy(ASSET, window=2, size=1.0)
    prices = [100.0, 101.0, 102.0]  # first flip to BUY here
    for price in prices:
        first = strat(_ctx(price))
    assert first is not None
    # still trending up next tick — same side, must not re-signal
    second = strat(_ctx(103.0))
    assert second is None


def test_mean_reversion_returns_none_before_window_fills():
    strat = MeanReversionStrategy(ASSET, window=5, z_threshold=1.0)
    for price in [100.0, 100.0, 100.0]:
        assert strat(_ctx(price)) is None


def test_mean_reversion_buys_when_oversold():
    strat = MeanReversionStrategy(ASSET, window=4, z_threshold=1.0, size=3.0)
    prices = [100.0, 100.0, 100.0, 100.0, 50.0]  # sharp drop -> oversold -> BUY
    orders = None
    for price in prices:
        orders = strat(_ctx(price))
    assert orders is not None
    [order] = orders
    assert order.side is Side.BUY
    assert order.size == 3.0


def test_mean_reversion_sells_when_overbought():
    strat = MeanReversionStrategy(ASSET, window=4, z_threshold=1.0)
    prices = [100.0, 100.0, 100.0, 100.0, 150.0]  # sharp rise -> overbought -> SELL
    orders = None
    for price in prices:
        orders = strat(_ctx(price))
    assert orders is not None
    [order] = orders
    assert order.side is Side.SELL


def test_mean_reversion_holds_inside_the_band():
    strat = MeanReversionStrategy(ASSET, window=4, z_threshold=3.0)
    prices = [100.0, 101.0, 99.0, 100.0, 100.5]  # mild noise, wide band
    orders = None
    for price in prices:
        orders = strat(_ctx(price))
    assert orders is None


@pytest.mark.parametrize("strategy_factory", [
    lambda: MomentumStrategy(ASSET, window=8, size=1.0),
    lambda: MeanReversionStrategy(ASSET, window=15, z_threshold=1.0, size=1.0),
])
def test_strategy_runs_cleanly_through_the_engine(strategy_factory):
    """Both reference strategies are genuine Strategy callables end to end —
    no engine error, and a normal-looking RunResult comes out the other side.
    """
    trades = generate_trades(periods=400, seed=21, symbol=ASSET)
    events = build_event_stream({S.CHANNEL_TRADES: trades})
    result = Engine(events, strategy_factory(), zero_cost_model).run()
    assert len(result.equity_curve) == len(events)
    # a random-walk price series should give either strategy *something* to do
    assert not result.trade_log.empty
