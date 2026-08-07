"""Production wiring: costs.aggregate.cost -> arena.Engine (SPEC §6, Track G/H boundary).

Track H's ``costs.aggregate.cost`` is the authoritative SPEC §6
implementation of ``cost(asset, size, urgency, tod) -> (bps_expected,
bps_std)``; Track G's ``Engine`` accepts any callable matching that shape
via the injected ``CostModel`` protocol. But the two disagree, silently, on
what ``size`` and ``tod`` mean:

* ``Order.size`` is asset units; ``costs.aggregate.cost`` wants USD notional.
* ``Engine``'s ``tod`` is a fraction of the day in [0, 1);
  ``costs.aggregate.cost`` wants the UTC hour as an int 0-23.

``arena.costs.AggregateCostModel`` (wired via ``arena.engine.
make_production_engine``) is the one documented, tested path that bridges
both, using a ``MidPriceTracker`` instance shared with the Engine so the
price the cost model was quoted against and the price the fill executed at
can never be two independent reads. This file proves the wiring against a
hand-computed fill, not just that it runs without raising.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.recorder import schemas as S

from arena.costs import AggregateCostModel
from arena.engine import Engine, _time_of_day, make_production_engine
from arena.events import build_event_stream
from arena.orders import Order, Side
from arena.pricing import MidPriceTracker
from costs.aggregate import DEFAULT_ASSET_PARAMS
from costs.aggregate import cost as costs_cost
from tools.synth_market_data import generate_trades

# One of costs.aggregate.DEFAULT_ASSET_PARAMS' own keys, so the real
# production parameter table applies with no test-only override.
ASSET = "BTC-USD"
assert ASSET in DEFAULT_ASSET_PARAMS


def _events(periods=30, seed=17):
    trades = generate_trades(periods=periods, seed=seed, symbol=ASSET)
    return build_event_stream({S.CHANNEL_TRADES: trades})


def test_wired_engine_fill_matches_hand_computed_cost():
    events = _events()
    seen = {}

    def strategy(ctx):
        if ASSET in ctx.mid_prices and "done" not in seen:
            seen["done"] = True
            seen["ref_price"] = ctx.mid_prices[ASSET]
            seen["known_ts"] = ctx.known_ts
            return [
                Order(asset=ASSET, side=Side.BUY, size=2.0, known_ts=ctx.known_ts, urgency=0.7)
            ]
        return []

    engine = make_production_engine(events, strategy)
    result = engine.run()

    [row] = result.trade_log.to_dict("records")

    # Hand-compute the fill the same way AggregateCostModel must have:
    # size (asset units) * ref_price -> USD notional, tod fraction -> UTC hour.
    ref_price = seen["ref_price"]
    hour = int(_time_of_day(seen["known_ts"]) * 24)
    expected = costs_cost(ASSET, 2.0 * ref_price, 0.7, hour)
    expected_fill_price = ref_price * (1 + Side.BUY.sign * expected.bps_expected / 1e4)

    assert row["bps_expected"] == pytest.approx(expected.bps_expected)
    assert row["bps_std"] == pytest.approx(expected.bps_std)
    assert row["price"] == pytest.approx(expected_fill_price)
    assert row["ref_price"] == pytest.approx(ref_price)


def test_wired_sell_pays_the_maker_taker_blend_not_a_flat_bps():
    """Sanity that the real cost stack, not a fixed-bps fake, is actually in
    the loop: bps_expected must vary with urgency (SPEC §6's urgency-weighted
    maker/taker blend), which a FixedCostModel fake could never produce."""
    events = _events()
    seen_bps = {}

    def make_strategy(urgency):
        fired = {"done": False}

        def strategy(ctx):
            if ASSET in ctx.mid_prices and not fired["done"]:
                fired["done"] = True
                return [
                    Order(
                        asset=ASSET, side=Side.SELL, size=1.0,
                        known_ts=ctx.known_ts, urgency=urgency,
                    )
                ]
            return []

        return strategy

    passive = make_production_engine(_events(), make_strategy(0.0)).run()
    aggressive = make_production_engine(_events(), make_strategy(1.0)).run()

    seen_bps["passive"] = passive.trade_log.iloc[0]["bps_expected"]
    seen_bps["aggressive"] = aggressive.trade_log.iloc[0]["bps_expected"]
    assert seen_bps["passive"] != seen_bps["aggressive"]


def test_engine_and_cost_model_share_one_price_tracker_not_two():
    """make_production_engine's whole point: the tracker AggregateCostModel
    reads from must be the SAME object the Engine prices fills against."""
    events = _events()
    tracker = MidPriceTracker()
    cost_model = AggregateCostModel(price_lookup=tracker.price)
    engine = Engine(events, strategy=lambda ctx: [], cost_model=cost_model, price_tracker=tracker)
    assert engine._prices is tracker


def test_aggregate_cost_model_raises_without_a_reference_price_yet():
    cost_model = AggregateCostModel(price_lookup=lambda asset: None)
    with pytest.raises(ValueError, match="no reference price"):
        cost_model(ASSET, 1.0, 1.0, 0.5)
