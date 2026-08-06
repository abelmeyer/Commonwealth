"""The SPEC §6 aggregate: composition known-answers, blending, guards."""
from __future__ import annotations

import dataclasses
import math

import pytest

from costs.aggregate import (
    DEFAULT_ASSET_PARAMS,
    IMPACT_REL_UNCERTAINTY,
    AssetCostParams,
    CostEstimate,
    cost,
)
from costs.impact import impact_bps

# A params table with round numbers so every expectation is paper-computable.
P = AssetCostParams(
    venue="kraken",
    spread_bps_median=4.0,  # half-spread 2.0
    spread_bps_std=2.0,
    sigma_daily=0.02,
    adv_usd=1_000_000.0,
    fee_volume_30d_usd=0.0,  # entry tier: maker 25 / taker 40 bps
)
PARAMS = {"TEST-USD": P}


def expected_impact(size: float) -> float:
    return impact_bps(sigma_daily=0.02, order_notional=size, adv_notional=1_000_000.0)


class TestComposition:
    def test_pure_taker_leg(self):
        size = 10_000.0  # impact: 0.02 * sqrt(0.01) * 1e4 = 20 bps
        est = cost("TEST-USD", size, 1.0, 12, params=PARAMS)
        assert est.bps_expected == pytest.approx(40.0 + 2.0 + 20.0)

    def test_pure_maker_leg_half_spread_cancels_under_default_adverse(self):
        # Default adverse GUESS = half-spread, so maker leg = fee + impact.
        size = 10_000.0
        est = cost("TEST-USD", size, 0.0, 12, params=PARAMS)
        assert est.bps_expected == pytest.approx(25.0 + 20.0)

    def test_urgency_blends_linearly(self):
        size = 10_000.0
        lo = cost("TEST-USD", size, 0.0, 12, params=PARAMS).bps_expected
        hi = cost("TEST-USD", size, 1.0, 12, params=PARAMS).bps_expected
        mid = cost("TEST-USD", size, 0.5, 12, params=PARAMS).bps_expected
        assert mid == pytest.approx((lo + hi) / 2)

    def test_measured_adverse_overrides_heuristic(self):
        p = dataclasses.replace(P, maker_adverse_bps=7.0)
        est = cost("TEST-USD", 10_000.0, 0.0, 12, params={"TEST-USD": p})
        assert est.bps_expected == pytest.approx(25.0 - 2.0 + 7.0 + 20.0)

    def test_std_composition(self):
        size = 10_000.0
        est = cost("TEST-USD", size, 1.0, 12, params=PARAMS)
        want = math.sqrt(1.0**2 + (IMPACT_REL_UNCERTAINTY * expected_impact(size)) ** 2)
        assert est.bps_std == pytest.approx(want)

    def test_cost_increases_with_size(self):
        small = cost("TEST-USD", 1_000.0, 1.0, 12, params=PARAMS).bps_expected
        large = cost("TEST-USD", 100_000.0, 1.0, 12, params=PARAMS).bps_expected
        assert large > small

    def test_tod_multiplier_scales_spread_terms(self):
        mult = tuple(2.0 if h == 3 else 1.0 for h in range(24))
        p = dataclasses.replace(P, tod_spread_mult=mult)
        base = cost("TEST-USD", 10_000.0, 1.0, 12, params={"TEST-USD": p})
        thin = cost("TEST-USD", 10_000.0, 1.0, 3, params={"TEST-USD": p})
        assert thin.bps_expected == pytest.approx(base.bps_expected + 2.0)  # half-spread doubles
        assert thin.bps_std > base.bps_std


class TestReturnShape:
    def test_spec6_signature_two_tuple(self):
        est = cost("TEST-USD", 1_000.0, 0.5, 0, params=PARAMS)
        assert isinstance(est, CostEstimate)
        bps_expected, bps_std = est  # unpacks as the SPEC §6 pair
        assert bps_expected == est.bps_expected and bps_std == est.bps_std

    def test_default_table_covers_d1_universe(self):
        for asset in ("BTC-USD", "ETH-USD", "SOL-USD"):
            est = cost(asset, 1_500.0, 0.5, 12)
            assert est.bps_expected > 0 and est.bps_std > 0
            assert DEFAULT_ASSET_PARAMS[asset].venue == "kraken"


class TestGuards:
    def test_unknown_asset(self):
        with pytest.raises(KeyError, match="unknown asset"):
            cost("DOGE-USD", 1.0, 0.5, 12, params=PARAMS)

    @pytest.mark.parametrize(
        "size,urgency,tod",
        [(0.0, 0.5, 12), (-1.0, 0.5, 12), (1.0, -0.1, 12), (1.0, 1.1, 12), (1.0, 0.5, 24), (1.0, 0.5, -1)],
    )
    def test_bad_domain_rejected(self, size, urgency, tod):
        with pytest.raises(ValueError):
            cost("TEST-USD", size, urgency, tod, params=PARAMS)

    def test_params_need_24_tod_entries(self):
        with pytest.raises(ValueError, match="24"):
            dataclasses.replace(P, tod_spread_mult=(1.0,) * 23)

    def test_unknown_venue_needs_explicit_fees(self):
        p = dataclasses.replace(P, venue="synth")
        with pytest.raises(ValueError, match="fee schedule"):
            cost("TEST-USD", 1.0, 0.5, 12, params={"TEST-USD": p})
        ok = dataclasses.replace(P, venue="synth", maker_fee_bps=0.0, taker_fee_bps=5.0)
        est = cost("TEST-USD", 10_000.0, 1.0, 12, params={"TEST-USD": ok})
        assert est.bps_expected == pytest.approx(5.0 + 2.0 + 20.0)
