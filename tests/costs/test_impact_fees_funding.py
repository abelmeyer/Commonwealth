"""Known-answer tests: square-root impact, fee schedules, funding accrual."""
from __future__ import annotations

import pandas as pd
import pytest

from costs.fees import KRAKEN_SPOT_FEE_TIERS, kalshi_trade_fee_usd, kraken_spot_fee_bps
from costs.funding import accrue_funding
from costs.impact import Y_SQRT_IMPACT, impact_bps
from tests.costs.frames import make_funding_rows, ts


class TestImpact:
    def test_known_answer(self):
        # sigma 2%/day, Q/ADV = 1% -> 0.02 * 1.0 * 0.1 = 20 bps at Y=1.
        got = impact_bps(sigma_daily=0.02, order_notional=10_000, adv_notional=1_000_000, y=1.0)
        assert got == pytest.approx(20.0)

    def test_sqrt_scaling(self):
        one = impact_bps(sigma_daily=0.03, order_notional=1_000, adv_notional=1_000_000)
        four = impact_bps(sigma_daily=0.03, order_notional=4_000, adv_notional=1_000_000)
        assert four == pytest.approx(2 * one)  # 4x size -> 2x cost

    def test_default_y_is_conservative_top_of_literature_band(self):
        assert Y_SQRT_IMPACT == 1.0

    def test_zero_size_zero_cost(self):
        assert impact_bps(sigma_daily=0.03, order_notional=0, adv_notional=1e6) == 0.0

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"sigma_daily": -0.01, "order_notional": 1.0, "adv_notional": 1.0},
            {"sigma_daily": 0.01, "order_notional": -1.0, "adv_notional": 1.0},
            {"sigma_daily": 0.01, "order_notional": 1.0, "adv_notional": 0.0},
            {"sigma_daily": 0.01, "order_notional": 1.0, "adv_notional": 1.0, "y": -1.0},
        ],
    )
    def test_bad_args_rejected(self, kwargs):
        with pytest.raises(ValueError):
            impact_bps(**kwargs)


class TestKrakenFees:
    def test_entry_tier_is_rules3_binding_tier(self):
        assert kraken_spot_fee_bps(liquidity="maker") == 25.0
        assert kraken_spot_fee_bps(liquidity="taker") == 40.0

    def test_tier_boundary_inclusive(self):
        assert kraken_spot_fee_bps(liquidity="taker", volume_30d_usd=9_999.99) == 40.0
        assert kraken_spot_fee_bps(liquidity="taker", volume_30d_usd=10_000) == 35.0

    def test_top_tier(self):
        assert kraken_spot_fee_bps(liquidity="maker", volume_30d_usd=50_000_000) == 0.0
        assert kraken_spot_fee_bps(liquidity="taker", volume_30d_usd=50_000_000) == 10.0

    def test_schedule_monotone_non_increasing(self):
        makers = [m for _, m, _ in KRAKEN_SPOT_FEE_TIERS]
        takers = [t for _, _, t in KRAKEN_SPOT_FEE_TIERS]
        assert makers == sorted(makers, reverse=True)
        assert takers == sorted(takers, reverse=True)

    def test_maker_never_above_taker(self):
        for _, m, t in KRAKEN_SPOT_FEE_TIERS:
            assert m <= t

    def test_bad_args_rejected(self):
        with pytest.raises(ValueError):
            kraken_spot_fee_bps(liquidity="mid")
        with pytest.raises(ValueError):
            kraken_spot_fee_bps(liquidity="maker", volume_30d_usd=-1)


class TestKalshiFees:
    def test_published_formula_at_even_odds(self):
        # 0.07 * 100 * 0.5 * 0.5 = 1.75 exactly.
        assert kalshi_trade_fee_usd(contracts=100, yes_price_cents=50) == pytest.approx(1.75)

    def test_rounds_up_to_next_cent(self):
        # 0.07 * 100 * 0.99 * 0.01 = 0.0693 -> $0.07.
        assert kalshi_trade_fee_usd(contracts=100, yes_price_cents=99) == pytest.approx(0.07)

    def test_fee_maximal_at_fifty_cents(self):
        mid = kalshi_trade_fee_usd(contracts=1000, yes_price_cents=50)
        for p in (1, 10, 90, 99):
            assert kalshi_trade_fee_usd(contracts=1000, yes_price_cents=p) <= mid

    def test_bad_args_rejected(self):
        with pytest.raises(ValueError):
            kalshi_trade_fee_usd(contracts=0, yes_price_cents=50)
        with pytest.raises(ValueError):
            kalshi_trade_fee_usd(contracts=1, yes_price_cents=0)
        with pytest.raises(ValueError):
            kalshi_trade_fee_usd(contracts=1, yes_price_cents=100)


class TestFunding:
    def test_long_pays_positive_rates(self):
        # Two 8h events inside the window at +1bp/-0.5bp, one outside.
        df = make_funding_rows([(0, 1e-4), (28_800, -5e-5), (57_600, 1e-2)])
        acc = accrue_funding(
            df, position="long", notional_usd=10_000,
            entry_ts=ts(-1), exit_ts=ts(30_000),
        )
        assert acc.n_events == 2
        assert acc.total_usd == pytest.approx(10_000 * (1e-4 - 5e-5))
        assert acc.bps_of_notional == pytest.approx((1e-4 - 5e-5) * 1e4)

    def test_short_earns_what_long_pays(self):
        df = make_funding_rows([(10, 2e-4)])
        long = accrue_funding(df, position="long", notional_usd=1_000, entry_ts=ts(0), exit_ts=ts(20))
        short = accrue_funding(df, position="short", notional_usd=1_000, entry_ts=ts(0), exit_ts=ts(20))
        assert long.total_usd == pytest.approx(-short.total_usd)
        assert long.total_usd > 0  # positive rate is a cost to longs

    def test_window_is_open_closed(self):
        df = make_funding_rows([(0, 1e-4), (100, 1e-4)])
        # Event exactly at entry excluded; exactly at exit included.
        acc = accrue_funding(df, position="long", notional_usd=1.0, entry_ts=ts(0), exit_ts=ts(100))
        assert acc.n_events == 1

    def test_spot_venue_empty_frame_accrues_zero(self):
        empty = make_funding_rows([(0, 1e-4)]).iloc[0:0]
        acc = accrue_funding(empty, position="long", notional_usd=1e6, entry_ts=ts(0), exit_ts=ts(1))
        assert acc.total_usd == 0.0 and acc.n_events == 0

    def test_bad_window_rejected(self):
        df = make_funding_rows([(0, 1e-4)])
        with pytest.raises(ValueError):
            accrue_funding(df, position="long", notional_usd=1.0, entry_ts=ts(10), exit_ts=ts(0))
        with pytest.raises(ValueError):
            accrue_funding(df, position="flat", notional_usd=1.0, entry_ts=ts(0), exit_ts=ts(1))
