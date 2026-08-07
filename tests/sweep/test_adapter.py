"""The costs->arena bridge: unit conversion and tod conversion, nothing else."""
from __future__ import annotations

import pytest

from costs.aggregate import AssetCostParams, cost as aggregate_cost
from sweep.adapter import arena_cost_model

ASSET = "SYNTH-COIN"
PX = 25_000.0
PARAMS = {
    ASSET: AssetCostParams(
        venue="SYNTH",
        spread_bps_median=4.0,
        spread_bps_std=2.0,
        sigma_daily=0.05,
        adv_usd=40_000_000.0,
        maker_fee_bps=16.0,
        taker_fee_bps=26.0,
    ),
}


def test_adapter_matches_a_direct_costs_call():
    model = arena_cost_model(PARAMS, {ASSET: PX})
    got = model(ASSET, 2.0, 0.7, 0.5)  # 2 units at $25k, half past noon UTC
    want = aggregate_cost(ASSET, 2.0 * PX, 0.7, 12, params=PARAMS)
    assert got == (want.bps_expected, want.bps_std)
    assert got[0] > 0 and got[1] > 0


@pytest.mark.parametrize(
    "tod,hour",
    [(0.0, 0), (0.5, 12), (23.0 / 24.0, 23), (0.999999, 23), (1.0 / 24.0, 1)],
)
def test_fractional_tod_maps_to_the_hour(tod, hour):
    model = arena_cost_model(PARAMS, {ASSET: PX})
    want = aggregate_cost(ASSET, PX, 1.0, hour, params=PARAMS)
    assert model(ASSET, 1.0, 1.0, tod) == (want.bps_expected, want.bps_std)


@pytest.mark.parametrize("tod", [-0.01, 1.0, 24.0])
def test_out_of_range_tod_is_refused(tod):
    model = arena_cost_model(PARAMS, {ASSET: PX})
    with pytest.raises(ValueError, match="tod"):
        model(ASSET, 1.0, 1.0, tod)


def test_missing_or_bad_reference_price_is_refused_at_construction():
    with pytest.raises(ValueError, match="missing"):
        arena_cost_model(PARAMS, {})
    with pytest.raises(ValueError, match="> 0"):
        arena_cost_model(PARAMS, {ASSET: 0.0})


def test_unknown_asset_surfaces_the_costs_error():
    model = arena_cost_model(PARAMS, {ASSET: PX, "OTHER": 1.0})
    with pytest.raises(KeyError):
        model("OTHER", 1.0, 1.0, 0.5)


def test_impact_scales_with_notional_not_units():
    """4x the units -> 2x the impact term (sqrt law) — proof the adapter is
    feeding USD notional, not raw units, into the real model."""
    model = arena_cost_model(PARAMS, {ASSET: PX})
    base = model(ASSET, 1.0, 1.0, 0.0)[0]
    big = model(ASSET, 4.0, 1.0, 0.0)[0]
    p = PARAMS[ASSET]
    fee_and_spread = 26.0 + p.spread_bps_median / 2.0
    impact_base = base - fee_and_spread
    impact_big = big - fee_and_spread
    assert impact_big == pytest.approx(2.0 * impact_base)
