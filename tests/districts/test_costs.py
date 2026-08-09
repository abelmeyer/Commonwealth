"""D2CostModel: SPEC §6 signature, Alpaca-paper zero-commission default."""
from __future__ import annotations

import pytest

from costs.aggregate import AssetCostParams
from districts.d2.costs import ALPACA, DEFAULT_D2_PARAMS, D2CostModel


def test_matches_spec_6_return_shape():
    model = D2CostModel()
    bps_expected, bps_std = model("AAPL", size=10_000.0, urgency=0.5, tod=0.6)
    assert isinstance(bps_expected, float)
    assert isinstance(bps_std, float)
    assert bps_std >= 0


def test_zero_commission_default():
    assert DEFAULT_D2_PARAMS.venue == ALPACA
    maker_bps, taker_bps = DEFAULT_D2_PARAMS.fees()
    assert maker_bps == 0.0
    assert taker_bps == 0.0


def test_unconfigured_symbol_falls_back_to_default_not_a_key_error():
    model = D2CostModel()
    # No per-symbol override configured for this ticker; must not KeyError.
    model("SOME-UNLISTED-TICKER", size=1_000.0, urgency=1.0, tod=0.0)


def test_per_symbol_override_is_used():
    override = AssetCostParams(
        venue=ALPACA, spread_bps_median=100.0, spread_bps_std=0.0,
        sigma_daily=0.0, adv_usd=1_000_000.0, maker_fee_bps=0.0, taker_fee_bps=0.0,
    )
    model = D2CostModel(overrides={"WIDE": override})
    wide_bps, _ = model("WIDE", size=1.0, urgency=1.0, tod=0.5)
    default_bps, _ = model("NARROW", size=1.0, urgency=1.0, tod=0.5)
    assert wide_bps > default_bps


def test_urgency_zero_and_one_are_valid_bounds():
    model = D2CostModel()
    model("AAPL", size=1_000.0, urgency=0.0, tod=0.5)
    model("AAPL", size=1_000.0, urgency=1.0, tod=0.5)


@pytest.mark.parametrize("bad_tod", [-0.01, 1.0, 1.5])
def test_tod_out_of_range_rejected(bad_tod):
    model = D2CostModel()
    with pytest.raises(ValueError):
        model("AAPL", size=1_000.0, urgency=0.5, tod=bad_tod)
