"""The turnover penalty is the Arena cost model, sampled — never a made-up bps.

Track BB: "turnover priced by costs.aggregate, not a made-up bps". Three
claims, each tested against ``costs.aggregate.cost`` directly (the oracle this
module must agree with, written by a different track):

1. **Exact at the knots.** At every sampled trade size the piecewise-linear
   penalty equals the cost model to the digit.
2. **Conservative between knots.** The chords of a convex function lie above
   it, so the program can only ever over-charge turnover, never flatter it.
3. **No bps back door.** There is no parameter, anywhere on the penalty or the
   pod optimizer, through which a number could stand in for the cost model.

These tests need the ``costs`` package (pure arithmetic, but its package
__init__ pulls pandas), so they skip in an environment without it and run in
CI, where the costs suite already runs.
"""
from __future__ import annotations

import inspect
import math

import pytest

pytest.importorskip("costs", reason="costs (requirements-core.txt) prices the penalty")

from costs.aggregate import DEFAULT_ASSET_PARAMS, AssetCostParams, cost  # noqa: E402

from allocator import (  # noqa: E402
    AllocatorError,
    PolicyError,
    TurnoverPenalty,
    turnover_penalty_from_cost_model,
)

NAV = 1_000_000.0
ASSETS = ("BTC-USD", "ETH-USD", "SOL-USD")


def penalty(**overrides):
    kwargs = dict(assets=ASSETS, nav_usd=NAV)
    kwargs.update(overrides)
    return turnover_penalty_from_cost_model(**kwargs)


# --------------------------------------------------------------------------
# 1. Exact at the knots — against costs.aggregate directly
# --------------------------------------------------------------------------


@pytest.mark.parametrize("asset", ASSETS)
def test_penalty_equals_the_cost_model_at_every_knot(asset):
    model = penalty()
    for fraction, stored in model.knots(asset):
        if fraction == 0.0:
            assert stored == 0.0
            assert model.evaluate(asset, 0.0) == 0.0
            continue
        oracle = fraction * cost(asset, fraction * NAV, 1.0, 12).bps_expected / 1e4
        assert stored == pytest.approx(oracle, rel=1e-12)
        assert model.evaluate(asset, fraction) == pytest.approx(oracle, rel=1e-9)


def test_the_penalty_reflects_urgency_and_hour():
    """The sampled curve must honour the aggregate's own arguments: a pure-taker
    penalty prices above a pure-maker one under the current fee schedule."""
    taker = penalty(urgency=1.0)
    maker = penalty(urgency=0.0)
    for asset in ASSETS:
        assert taker.evaluate(asset, 0.25) > maker.evaluate(asset, 0.25)
        oracle = 0.25 * cost(asset, 0.25 * NAV, 0.0, 12).bps_expected / 1e4
        # 0.25 is not a knot; the chord may only round UP from the oracle.
        assert maker.evaluate(asset, 0.25) >= oracle - 1e-15


# --------------------------------------------------------------------------
# 2. Conservative between knots
# --------------------------------------------------------------------------


@pytest.mark.parametrize("asset", ASSETS)
def test_between_knots_the_penalty_never_undercharges_the_cost_model(asset):
    model = penalty()
    knot_fractions = [f for f, _ in model.knots(asset)]
    for left, right in zip(knot_fractions, knot_fractions[1:]):
        for t in (0.25, 0.5, 0.75):
            x = left + t * (right - left)
            if x == 0.0:
                continue
            oracle = x * cost(asset, x * NAV, 1.0, 12).bps_expected / 1e4
            charged = model.evaluate(asset, x)
            assert charged >= oracle - 1e-15, (
                f"{asset} at {x}: charged {charged} under-cuts the cost model {oracle}; "
                "the penalty must only ever err against trading"
            )


def test_the_penalty_is_monotone_in_trade_size():
    model = penalty()
    grid = [0.0, 0.001, 0.01, 0.05, 0.2, 0.5, 1.0, 2.0]
    for asset in ASSETS:
        values = [model.evaluate(asset, x) for x in grid]
        assert values == sorted(values)
        assert values[0] == 0.0
        assert values[-1] > 0.0


def test_a_bigger_book_pays_more_bps_for_the_same_fraction():
    """Impact is nonlinear in absolute size: 10% of a $100M book must cost more
    (as a fraction of NAV) than 10% of a $100k book. If this fails, the NAV
    argument has stopped reaching the cost model."""
    small = penalty(nav_usd=100_000.0)
    large = penalty(nav_usd=100_000_000.0)
    for asset in ASSETS:
        assert large.evaluate(asset, 0.1) > small.evaluate(asset, 0.1)


# --------------------------------------------------------------------------
# 3. No bps back door
# --------------------------------------------------------------------------


def test_no_parameter_anywhere_accepts_a_bps_number():
    """The structural claim of the charter, introspected rather than promised."""
    from allocator import pod_optimizer_weights

    for func in (turnover_penalty_from_cost_model, pod_optimizer_weights):
        for name in inspect.signature(func).parameters:
            assert "bps" not in name.lower() and "cost_per" not in name.lower(), (
                f"{func.__name__}({name}=...) looks like a hand-typed cost parameter; "
                "the turnover penalty is priced by costs.aggregate only (SPEC §11)"
            )


def test_direct_construction_is_refused():
    with pytest.raises(AllocatorError, match="cannot be constructed directly"):
        TurnoverPenalty(object(), {}, {}, {}, NAV, 1.0, 12, 2.0)


def test_a_duck_typed_params_table_is_refused():
    """Params must be the cost model's own AssetCostParams — identity, not
    shape — so the only route to different numbers is the cost model's own
    provenance-disciplined type."""

    class LookalikeParams:
        venue = "kraken"
        spread_bps_median = 0.0001
        spread_bps_std = 0.0001
        sigma_daily = 0.0001
        adv_usd = 1e12
        maker_adverse_bps = None
        tod_spread_mult = tuple(1.0 for _ in range(24))
        fee_volume_30d_usd = 0.0
        maker_fee_bps = 0.0
        taker_fee_bps = 0.0

        def fees(self):
            return (0.0, 0.0)

    with pytest.raises(PolicyError, match="AssetCostParams"):
        penalty(params={"BTC-USD": LookalikeParams()}, assets=("BTC-USD",))


def test_the_real_params_type_is_accepted():
    custom = {
        "TEST-USD": AssetCostParams(
            venue="kraken",
            spread_bps_median=2.0,
            spread_bps_std=1.0,
            sigma_daily=0.03,
            adv_usd=50_000_000.0,
        )
    }
    model = penalty(params=custom, assets=("TEST-USD",))
    oracle = 0.5 * cost("TEST-USD", 0.5 * NAV, 1.0, 12, params=custom).bps_expected / 1e4
    assert model.evaluate("TEST-USD", 0.5) == pytest.approx(oracle, rel=1e-9)


# --------------------------------------------------------------------------
# Guards
# --------------------------------------------------------------------------


def test_beyond_the_sampled_span_is_refused_not_extrapolated():
    model = penalty(max_trade_fraction=0.5)
    with pytest.raises(PolicyError, match="UNDER-estimate"):
        model.evaluate("BTC-USD", 0.6)


def test_an_unknown_asset_is_refused():
    model = penalty()
    with pytest.raises(PolicyError, match="no turnover cost curve"):
        model.evaluate("DOGE-USD", 0.1)


def test_an_asset_missing_from_the_params_table_is_refused():
    with pytest.raises(PolicyError, match="no entry in the cost-model parameter table"):
        penalty(assets=("BTC-USD", "DOGE-USD"))


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"nav_usd": 0.0}, "nav_usd"),
        ({"nav_usd": float("nan")}, "nav_usd"),
        ({"urgency": 1.5}, "urgency"),
        ({"tod": 24}, "tod"),
        ({"tod": 1.5}, "tod"),
        ({"max_trade_fraction": 0.0}, "max_trade_fraction"),
        ({"n_knots": 1}, "n_knots"),
        ({"assets": ()}, "at least one asset"),
        ({"assets": ("BTC-USD", "BTC-USD")}, "unique"),
    ],
)
def test_invalid_inputs_are_refused(kwargs, match):
    with pytest.raises(PolicyError, match=match):
        penalty(**kwargs)


def test_the_convexity_guard_bites_on_a_non_convex_cost_model(monkeypatch):
    """The factory's convexity check must be able to fail (the guard-bites
    doctrine). The real aggregate is convex in size, so a broken one is
    planted: bps falling fast enough that total dollar cost DECREASES with
    size, which no piecewise-linear max-of-chords can represent."""
    import costs.aggregate as aggregate_module

    real_cost = aggregate_module.cost

    def concave_cost(asset, size, urgency, tod, *, params=DEFAULT_ASSET_PARAMS):
        del asset, urgency, tod, params
        return type(real_cost("BTC-USD", 1.0, 1.0, 12))(
            bps_expected=1e6 / (1.0 + size), bps_std=0.0
        )

    monkeypatch.setattr(aggregate_module, "cost", concave_cost)
    with pytest.raises(PolicyError, match="not convex"):
        penalty(assets=("BTC-USD",))


def test_the_penalty_is_immutable():
    model = penalty()
    with pytest.raises(AttributeError):
        model.nav_usd = 2.0


def test_cost_model_value_matches_a_direct_aggregate_call():
    model = penalty()
    x = 0.1234
    oracle = x * cost("ETH-USD", x * NAV, 1.0, 12).bps_expected / 1e4
    assert model.cost_model_value("ETH-USD", x) == pytest.approx(oracle, rel=1e-12)
    assert model.cost_model_value("ETH-USD", 0.0) == 0.0


def test_describe_names_the_inputs():
    text = penalty().describe()
    assert "costs.aggregate" in text
    for asset in ASSETS:
        assert asset in text
