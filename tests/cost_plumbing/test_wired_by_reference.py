"""Track AP (D-095, SPEC §6): the calibrated defaults REACH the Engine.

Track V calibrated ``costs.aggregate.DEFAULT_ASSET_PARAMS`` from real data;
Track X rebuilt the fill models. Neither track proved the two are actually
one path: a calibrated field could be read into the Engine through a stale
copy taken at import time, a second hand-maintained constant in ``arena/``,
or an Arena-only override that live execution would never see — and the
Engine's numbers would look identical to a correctly-wired run right up
until the day someone edits ``costs/`` and nothing downstream moves.

The test that matters, per the charter: change a calibrated default in
``costs/`` and assert the Engine's fill for the SAME order changes
accordingly. This file proves it two ways:

1. ``make_production_engine``'s ``params`` argument is honored (the weak
   form — proves the function signature works).
2. Mutating ``costs.aggregate.DEFAULT_ASSET_PARAMS`` *in place*, with no
   ``params`` override at all, changes what an unmodified
   ``make_production_engine(events, strategy)`` call produces (the sharp
   form — proves every layer between ``costs/`` and the Engine holds a
   reference to the same dict object, not a value copied at import time,
   since a copy would not observe the mutation).
"""
from __future__ import annotations

import dataclasses

import pytest

import arena.costs as arena_costs
import arena.engine as arena_engine
import costs.aggregate as costs_aggregate
from arena.engine import make_production_engine
from arena.events import build_event_stream
from arena.orders import Order, Side
from costs.aggregate import DEFAULT_ASSET_PARAMS
from costs.aggregate import cost as costs_cost
from cornucopia.recorder import schemas as S
from tools.synth_market_data import generate_trades

ASSET = "BTC-USD"
assert ASSET in DEFAULT_ASSET_PARAMS


def _events(periods=30, seed=17):
    trades = generate_trades(periods=periods, seed=seed, symbol=ASSET)
    return build_event_stream({S.CHANNEL_TRADES: trades})


def _one_shot_strategy(seen):
    """Submit a single BUY the moment a reference price exists; record it."""

    def strategy(ctx):
        if ASSET in ctx.mid_prices and "done" not in seen:
            seen["done"] = True
            seen["ref_price"] = ctx.mid_prices[ASSET]
            seen["known_ts"] = ctx.known_ts
            return [Order(asset=ASSET, side=Side.BUY, size=1.5, known_ts=ctx.known_ts, urgency=0.6)]
        return []

    return strategy


def _run(params=None):
    seen = {}
    kwargs = {} if params is None else {"params": params}
    engine = make_production_engine(_events(), _one_shot_strategy(seen), **kwargs)
    result = engine.run()
    [row] = result.trade_log.to_dict("records")
    return row, seen


def test_no_stale_copy_at_import_time_in_engine_or_costs_module():
    """The three modules that touch cost params must share ONE dict object.

    If any of them had imported a snapshot (e.g. ``dict(DEFAULT_ASSET_PARAMS)``
    or a locally re-declared table) this identity check fails immediately,
    without needing to run anything — the cheapest possible guard against
    'no stale copy, no second constant' (SPEC §6).
    """
    assert arena_engine.DEFAULT_ASSET_PARAMS is costs_aggregate.DEFAULT_ASSET_PARAMS
    assert arena_costs.DEFAULT_ASSET_PARAMS is costs_aggregate.DEFAULT_ASSET_PARAMS


def test_explicit_params_override_reaches_the_fill():
    """The weak form: passing a doctored table via ``params=`` changes the fill."""
    original = DEFAULT_ASSET_PARAMS[ASSET]
    doctored = dataclasses.replace(original, adv_usd=original.adv_usd / 100.0)
    doctored_params = dict(DEFAULT_ASSET_PARAMS)
    doctored_params[ASSET] = doctored

    baseline_row, _ = _run()
    doctored_row, _ = _run(params=doctored_params)

    assert doctored_row["bps_expected"] != pytest.approx(baseline_row["bps_expected"])
    assert doctored_row["price"] != pytest.approx(baseline_row["price"])


def test_mutating_the_calibrated_default_in_place_changes_the_unmodified_call(monkeypatch):
    """The sharp form (the test that matters): no ``params=`` override anywhere.

    Only ``costs.aggregate.DEFAULT_ASSET_PARAMS`` is edited — exactly what a
    future Track V-style calibration PR does when it replaces a GUESS with a
    MEASURED value. If the Engine's fill for the identical order does not
    move, some layer between here and there is holding a copy, and the
    calibration would have shipped into a table nothing reads.
    """
    baseline_row, baseline_seen = _run()

    original = DEFAULT_ASSET_PARAMS[ASSET]
    doctored = dataclasses.replace(original, sigma_daily=original.sigma_daily * 5.0)
    monkeypatch.setitem(costs_aggregate.DEFAULT_ASSET_PARAMS, ASSET, doctored)

    doctored_row, doctored_seen = _run()

    assert doctored_row["bps_expected"] != pytest.approx(baseline_row["bps_expected"])

    # Not just "different" — exactly what costs.aggregate.cost computes
    # against the mutated table, so the wiring is proven, not just disturbed.
    hour = int(arena_engine._time_of_day(doctored_seen["known_ts"]) * 24)
    notional = 1.5 * doctored_seen["ref_price"]
    expected = costs_cost(ASSET, notional, 0.6, hour, params=costs_aggregate.DEFAULT_ASSET_PARAMS)
    assert doctored_row["bps_expected"] == pytest.approx(expected.bps_expected)
    assert doctored_row["bps_std"] == pytest.approx(expected.bps_std)


def test_aggregate_cost_model_in_the_engine_reads_the_same_object_as_costs_aggregate():
    """A third angle on the same property, via ``AggregateCostModel`` directly
    rather than through the full Engine — pins the wiring at the smallest
    unit that could have introduced a copy."""
    model = arena_costs.AggregateCostModel(price_lookup=lambda asset: 100.0)
    assert model._params is costs_aggregate.DEFAULT_ASSET_PARAMS
