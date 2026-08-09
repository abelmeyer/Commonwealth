"""H3 cascade reversal: fires on a planted cascade signature, silent otherwise.

The planted condition is all three legs of the signature at once — volume
burst, one-sidedness, displacement. The negative tests plant each leg
alone; a detector that fires on any of them alone is detecting something
other than the registered mechanism.
"""
from __future__ import annotations

import pandas as pd
import pytest

from arena.orders import Side
from tests.tributes.helpers import trade_ctx, ts
from tributes.reversal.liquidation_cascade_reversal import (
    LiquidationCascadeReversalStrategy,
)

ASSET = "BTC-USD"


def _strategy(**overrides):
    kwargs = dict(
        baseline_window=20,
        burst_window=5,
        burst_mult=3.0,
        one_sided_frac=0.8,
        displacement=0.005,
        hold=pd.Timedelta(minutes=30),
        size=1.0,
    )
    kwargs.update(overrides)
    return LiquidationCascadeReversalStrategy(ASSET, **kwargs)


def _feed_baseline(strat, *, n=20, price=100.0, size=1.0, start=0):
    """Calm two-sided baseline: alternating small trades at a flat price."""
    for i in range(n):
        side = "buy" if i % 2 == 0 else "sell"
        out = strat(trade_ctx(ASSET, side=side, price=price, size=size, known_ts=ts(start + i)))
        assert out is None
    return start + n


def _feed_burst(strat, *, side, sizes, prices, start):
    orders = None
    for i, (sz, px) in enumerate(zip(sizes, prices)):
        orders = strat(trade_ctx(ASSET, side=side, price=px, size=sz, known_ts=ts(start + i)))
    return orders


def test_planted_sell_cascade_triggers_a_buy():
    """Forced selling: 5 huge sell prints crashing price 2% -> fade with BUY."""
    strat = _strategy()
    t = _feed_baseline(strat)
    orders = _feed_burst(
        strat,
        side="sell",
        sizes=[10.0] * 5,
        prices=[99.5, 99.0, 98.5, 98.2, 98.0],
        start=t,
    )
    assert orders is not None
    [order] = orders
    assert order.side is Side.BUY


def test_planted_buy_cascade_triggers_a_sell():
    strat = _strategy()
    t = _feed_baseline(strat)
    orders = _feed_burst(
        strat,
        side="buy",
        sizes=[10.0] * 5,
        prices=[100.5, 101.0, 101.5, 101.8, 102.0],
        start=t,
    )
    assert orders is not None
    [order] = orders
    assert order.side is Side.SELL


def test_silent_on_a_calm_market():
    strat = _strategy()
    fired = False
    for i in range(120):
        side = "buy" if i % 2 == 0 else "sell"
        price = 100.0 + 0.05 * (i % 3 - 1)  # tiny two-sided noise
        out = strat(trade_ctx(ASSET, side=side, price=price, size=1.0, known_ts=ts(i)))
        fired = fired or out is not None
    assert not fired


def test_silent_when_volume_bursts_without_one_sidedness():
    """Big volume, both sides, no displacement: churn, not a cascade."""
    strat = _strategy()
    t = _feed_baseline(strat)
    orders = None
    for i in range(5):
        side = "buy" if i % 2 == 0 else "sell"
        orders = strat(trade_ctx(ASSET, side=side, price=100.0, size=10.0, known_ts=ts(t + i)))
    assert orders is None


def test_silent_when_one_sided_flow_does_not_displace_price():
    """One-sided selling absorbed at a flat price: the book took it —
    nobody needs compensating, no reversal to harvest."""
    strat = _strategy()
    t = _feed_baseline(strat)
    orders = _feed_burst(
        strat, side="sell", sizes=[10.0] * 5, prices=[100.0] * 5, start=t
    )
    assert orders is None


def test_silent_when_displacement_comes_on_normal_volume():
    """Price drifts down 2% on ordinary size: repricing, not forced flow."""
    strat = _strategy()
    t = _feed_baseline(strat)
    orders = _feed_burst(
        strat,
        side="sell",
        sizes=[1.0] * 5,
        prices=[99.5, 99.0, 98.5, 98.2, 98.0],
        start=t,
    )
    assert orders is None


def test_flattens_after_the_hold_and_needs_a_fresh_window_to_reenter():
    strat = _strategy(hold=pd.Timedelta(minutes=30))
    t = _feed_baseline(strat)
    entry = _feed_burst(
        strat,
        side="sell",
        sizes=[10.0] * 5,
        prices=[99.5, 99.0, 98.5, 98.2, 98.0],
        start=t,
    )
    assert entry is not None and entry[0].side is Side.BUY

    # Inside the hold: nothing, even on wild prints.
    inside = strat(
        trade_ctx(ASSET, side="sell", price=97.0, size=10.0, known_ts=ts(t + 5) + pd.Timedelta(minutes=10))
    )
    assert inside is None

    # First event past the hold flattens with the opposite side.
    exit_orders = strat(
        trade_ctx(ASSET, side="buy", price=99.0, size=1.0, known_ts=ts(t + 5) + pd.Timedelta(minutes=31))
    )
    assert exit_orders is not None
    [flat] = exit_orders
    assert flat.side is Side.SELL

    # History was cleared at entry: immediately after the exit the detector
    # must be silent until a full fresh window accumulates.
    after = strat(
        trade_ctx(ASSET, side="sell", price=98.0, size=10.0, known_ts=ts(t + 5) + pd.Timedelta(minutes=32))
    )
    assert after is None


def test_ignores_other_assets():
    strat = _strategy()
    for i in range(30):
        out = strat(trade_ctx("ETH-USD", side="sell", price=50.0, size=50.0, known_ts=ts(i)))
        assert out is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"burst_mult": 1.0},
        {"one_sided_frac": 0.5},
        {"displacement": 0.0},
        {"hold": pd.Timedelta(0)},
        {"baseline_window": 0},
        {"burst_window": 0},
    ],
)
def test_constructor_rejects_degenerate_parameters(kwargs):
    with pytest.raises(ValueError):
        _strategy(**kwargs)
