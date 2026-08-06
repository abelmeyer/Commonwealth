"""Taker walk: VWAP, signed slippage vs mid, displayed-size-only fills."""
from __future__ import annotations

import pandas as pd
import pytest

from costs.taker import simulate_taker_fill
from tests.costs.frames import make_book_rows, simple_book_frame, ts

# simple_book at t<10: bids 99@2, 98@5; asks 100@1, 101@2, 102@10; mid 99.5.


class TestBuyWalk:
    def test_single_level_fill(self):
        fill = simulate_taker_fill(simple_book_frame(), side="buy", size=1.0, decision_ts=ts(5))
        assert fill.filled_size == 1.0
        assert fill.vwap == 100.0
        assert fill.mid == 99.5
        # (100 - 99.5) / 99.5 * 1e4 ≈ 50.25 bps, positive = cost
        assert fill.slippage_bps == pytest.approx((100.0 - 99.5) / 99.5 * 1e4)
        assert fill.levels_walked == 1
        assert fill.worst_price == 100.0

    def test_multi_level_vwap(self):
        fill = simulate_taker_fill(simple_book_frame(), side="buy", size=2.0, decision_ts=ts(5))
        # 1 @ 100 + 1 @ 101 -> vwap 100.5
        assert fill.vwap == pytest.approx(100.5)
        assert fill.levels_walked == 2
        assert fill.slippage_bps == pytest.approx((100.5 - 99.5) / 99.5 * 1e4)

    def test_partial_fill_reports_unfilled_remainder(self):
        fill = simulate_taker_fill(simple_book_frame(), side="buy", size=20.0, decision_ts=ts(5))
        assert fill.filled_size == pytest.approx(13.0)  # 1 + 2 + 10 displayed
        assert fill.unfilled_size == pytest.approx(7.0)
        assert fill.worst_price == 102.0


class TestSellWalk:
    def test_sell_slippage_sign_is_cost_positive(self):
        fill = simulate_taker_fill(simple_book_frame(), side="sell", size=2.0, decision_ts=ts(5))
        assert fill.vwap == 99.0
        # sell below mid is a cost: -(99 - 99.5)/99.5 > 0
        assert fill.slippage_bps == pytest.approx((99.5 - 99.0) / 99.5 * 1e4)
        assert fill.slippage_bps > 0

    def test_deeper_sell_walks_levels(self):
        fill = simulate_taker_fill(simple_book_frame(), side="sell", size=4.0, decision_ts=ts(5))
        # 2 @ 99 + 2 @ 98 -> vwap 98.5
        assert fill.vwap == pytest.approx(98.5)


class TestTwoTimestampRule:
    def test_walk_uses_book_knowable_at_decision(self):
        # At ts(10) the ask@100 removal is knowable: buy walks from 101.
        fill = simulate_taker_fill(simple_book_frame(), side="buy", size=1.0, decision_ts=ts(10))
        assert fill.vwap == 101.0
        # 10ms earlier the removal had happened (event_ts) but was not knowable.
        before = simulate_taker_fill(
            simple_book_frame(), side="buy", size=1.0,
            decision_ts=ts(10) - pd.Timedelta(milliseconds=10),
        )
        assert before.vwap == 100.0


class TestEdges:
    def test_empty_book_no_fill(self):
        fill = simulate_taker_fill(
            simple_book_frame(), side="buy", size=1.0,
            decision_ts=ts(0) - pd.Timedelta(seconds=1),
        )
        assert fill.filled_size == 0.0
        assert fill.vwap is None
        assert fill.slippage_bps is None

    def test_one_sided_book_fills_but_no_slippage(self):
        df = make_book_rows([(0, "ask", 100.0, 5.0, True)])
        fill = simulate_taker_fill(df, side="buy", size=1.0, decision_ts=ts(1))
        assert fill.filled_size == 1.0
        assert fill.mid is None
        assert fill.slippage_bps is None

    @pytest.mark.parametrize("side,size", [("hold", 1.0), ("buy", 0.0), ("buy", -1.0)])
    def test_bad_args_rejected(self, side, size):
        with pytest.raises(ValueError):
            simulate_taker_fill(simple_book_frame(), side=side, size=size, decision_ts=ts(1))
