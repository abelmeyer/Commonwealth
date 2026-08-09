"""H2 OFI: fires with planted one-sided aggressive flow, silent when balanced."""
from __future__ import annotations

import pytest

from arena.orders import Side
from tests.tributes.helpers import trade_ctx, ts
from tributes.microstructure.order_flow_imbalance import OrderFlowImbalanceStrategy

ASSET = "BTC-USD"


def _feed(strat, sides, *, price=100.0, size=1.0, start=0):
    orders = None
    for i, side in enumerate(sides):
        orders = strat(trade_ctx(ASSET, side=side, price=price, size=size, known_ts=ts(start + i)))
    return orders


def test_planted_buy_burst_signals_buy():
    """The mechanism's condition: net aggressive flow is one-sidedly buying.
    OFI positive beyond threshold -> BUY (the registered sign: OFI positively
    predicts short-horizon returns, so trade with the flow)."""
    strat = OrderFlowImbalanceStrategy(ASSET, window=10, threshold=0.6, size=1.5)
    orders = _feed(strat, ["buy"] * 10)
    assert orders is not None
    [order] = orders
    assert order.side is Side.BUY
    assert order.size == 1.5


def test_planted_sell_burst_signals_sell():
    strat = OrderFlowImbalanceStrategy(ASSET, window=10, threshold=0.6)
    orders = _feed(strat, ["sell"] * 10)
    assert orders is not None
    [order] = orders
    assert order.side is Side.SELL


def test_silent_on_balanced_flow():
    """Alternating buys and sells: gross volume without net flow. The
    mechanism's driver is absent, so the strategy must never trade."""
    strat = OrderFlowImbalanceStrategy(ASSET, window=10, threshold=0.6)
    orders = None
    fired = False
    for i in range(40):
        side = "buy" if i % 2 == 0 else "sell"
        orders = strat(trade_ctx(ASSET, side=side, price=100.0, size=1.0, known_ts=ts(i)))
        fired = fired or orders is not None
    assert not fired


def test_silent_before_the_window_fills():
    strat = OrderFlowImbalanceStrategy(ASSET, window=10, threshold=0.6)
    assert _feed(strat, ["buy"] * 9) is None


def test_silent_when_imbalance_is_inside_the_band():
    # 7 buys / 3 sells of equal size -> OFI = 0.4 < 0.6 threshold.
    strat = OrderFlowImbalanceStrategy(ASSET, window=10, threshold=0.6)
    assert _feed(strat, ["buy"] * 7 + ["sell"] * 3) is None


def test_imbalance_is_volume_weighted_not_count_weighted():
    """One large sell against many small buys: counts say buy, volume says
    sell. Net aggressive FLOW is volume, so the signal must be SELL."""
    strat = OrderFlowImbalanceStrategy(ASSET, window=10, threshold=0.6)
    for i in range(9):
        assert strat(trade_ctx(ASSET, side="buy", price=100.0, size=0.01, known_ts=ts(i))) is None
    orders = strat(trade_ctx(ASSET, side="sell", price=100.0, size=10.0, known_ts=ts(9)))
    assert orders is not None
    [order] = orders
    assert order.side is Side.SELL


def test_ignores_other_assets_and_does_not_resignal_same_view():
    strat = OrderFlowImbalanceStrategy(ASSET, window=5, threshold=0.6)
    assert strat(trade_ctx("ETH-USD", side="buy", price=10.0, size=5.0)) is None
    orders = _feed(strat, ["buy"] * 5)
    assert orders is not None
    # Flow still one-sided: same view, no churn.
    assert strat(trade_ctx(ASSET, side="buy", price=100.0, size=1.0, known_ts=ts(6))) is None


@pytest.mark.parametrize("kwargs", [{"window": 0}, {"threshold": 0.0}, {"threshold": 1.5}])
def test_constructor_rejects_degenerate_parameters(kwargs):
    with pytest.raises(ValueError):
        OrderFlowImbalanceStrategy(ASSET, **kwargs)
