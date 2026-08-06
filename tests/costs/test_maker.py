"""Maker queue-position model: FIFO consumption, trade-through, side filters."""
from __future__ import annotations

import pandas as pd
import pytest

from costs.maker import simulate_maker_fill
from tests.costs.frames import make_book_rows, make_trade_rows, ts


def bid_book(depth: float = 5.0) -> pd.DataFrame:
    """bid 100@depth, ask 101@3 as a snapshot at t=0."""
    return make_book_rows(
        [
            (0, "bid", 100.0, depth, True),
            (0, "ask", 101.0, 3.0, True),
        ]
    )


class TestQueueFIFO:
    def test_fills_only_after_queue_ahead_trades(self):
        # Queue ahead at join: 5. Sell prints at our price: 3 then 4.
        trades = make_trade_rows([(1, "sell", 100.0, 3.0), (2, "sell", 100.0, 4.0)])
        fill = simulate_maker_fill(
            bid_book(5.0), trades, side="buy", limit_price=100.0, size=2.0, join_ts=ts(0.5)
        )
        assert fill.queue_ahead_at_join == 5.0
        # cum at level: 3 (all queue), then 4 -> 2 more eat queue, 2 fill us
        assert fill.filled_size == 2.0
        assert fill.fill_ts == ts(2) and fill.first_fill_ts == ts(2)
        assert not fill.traded_through
        assert fill.volume_at_level == 7.0

    def test_partial_fill_when_volume_runs_out(self):
        trades = make_trade_rows([(1, "sell", 100.0, 6.0)])
        fill = simulate_maker_fill(
            bid_book(5.0), trades, side="buy", limit_price=100.0, size=3.0, join_ts=ts(0.5)
        )
        assert fill.filled_size == 1.0  # 6 - 5 queue
        assert fill.unfilled_size == 2.0
        assert fill.first_fill_ts == ts(1)
        assert fill.fill_ts is None  # never completed

    def test_no_fill_while_queue_remains(self):
        trades = make_trade_rows([(1, "sell", 100.0, 4.9)])
        fill = simulate_maker_fill(
            bid_book(5.0), trades, side="buy", limit_price=100.0, size=1.0, join_ts=ts(0.5)
        )
        assert fill.filled_size == 0.0
        assert fill.first_fill_ts is None

    def test_join_empty_level_queue_zero(self):
        # Resting inside the spread: no displayed size at 100.5 -> queue 0.
        trades = make_trade_rows([(1, "sell", 100.5, 0.7)])
        fill = simulate_maker_fill(
            bid_book(5.0), trades, side="buy", limit_price=100.5, size=1.0, join_ts=ts(0.5)
        )
        assert fill.queue_ahead_at_join == 0.0
        assert fill.filled_size == pytest.approx(0.7)


class TestTradeThrough:
    def test_print_below_bid_fills_remainder(self):
        trades = make_trade_rows([(1, "sell", 99.0, 0.1)])
        fill = simulate_maker_fill(
            bid_book(5.0), trades, side="buy", limit_price=100.0, size=2.0, join_ts=ts(0.5)
        )
        assert fill.traded_through
        assert fill.filled_size == 2.0
        assert fill.fill_ts == ts(1)

    def test_ask_side_symmetry(self):
        book = make_book_rows([(0, "bid", 99.0, 1.0, True), (0, "ask", 100.0, 2.0, True)])
        trades = make_trade_rows([(1, "buy", 100.0, 2.5), (2, "buy", 101.0, 9.0)])
        fill = simulate_maker_fill(
            book, trades, side="sell", limit_price=100.0, size=1.0, join_ts=ts(0.5)
        )
        # t=1: 2.5 buys at 100 -> queue 2 eaten, 0.5 fills us; t=2 through above.
        assert fill.first_fill_ts == ts(1)
        assert fill.traded_through
        assert fill.filled_size == 1.0


class TestAttributionFilters:
    def test_wrong_aggressor_side_ignored(self):
        # Buy-aggressor prints at 100 hit the ask side; our resting bid at 100
        # is untouched even though price matches.
        trades = make_trade_rows([(1, "buy", 100.0, 50.0)])
        fill = simulate_maker_fill(
            bid_book(0.0), trades, side="buy", limit_price=100.0, size=1.0, join_ts=ts(0.5)
        )
        assert fill.filled_size == 0.0

    def test_prints_at_better_level_ignored(self):
        # Sell prints at 100.6 hit a better bid than our 100; queue untouched.
        book = make_book_rows(
            [(0, "bid", 100.6, 1.0, True), (0, "bid", 100.0, 1.0, True), (0, "ask", 101.0, 1.0, True)]
        )
        trades = make_trade_rows([(1, "sell", 100.6, 1.0)])
        fill = simulate_maker_fill(
            book, trades, side="buy", limit_price=100.0, size=1.0, join_ts=ts(0.5)
        )
        assert fill.filled_size == 0.0
        assert fill.volume_at_level == 0.0


class TestTwoTimestampRule:
    def test_trades_before_join_do_not_count(self):
        trades = make_trade_rows([(0.4, "sell", 100.0, 100.0), (1, "sell", 100.0, 5.5)])
        fill = simulate_maker_fill(
            bid_book(5.0), trades, side="buy", limit_price=100.0, size=1.0, join_ts=ts(0.5)
        )
        # Only the t=1 print counts: 5 eat queue, 0.5 fill us.
        assert fill.filled_size == pytest.approx(0.5)

    def test_queue_sized_from_book_knowable_at_join(self):
        # Book grows the level at t=1 (after join): queue must use t=0.5 state.
        book = make_book_rows(
            [
                (0, "bid", 100.0, 2.0, True),
                (0, "ask", 101.0, 1.0, True),
                (1, "bid", 100.0, 50.0, False),
            ]
        )
        trades = make_trade_rows([(2, "sell", 100.0, 2.5)])
        fill = simulate_maker_fill(
            book, trades, side="buy", limit_price=100.0, size=1.0, join_ts=ts(0.5)
        )
        assert fill.queue_ahead_at_join == 2.0
        assert fill.filled_size == pytest.approx(0.5)


class TestTimeout:
    def test_timeout_cancels_remainder(self):
        trades = make_trade_rows([(1, "sell", 100.0, 5.5), (30, "sell", 100.0, 5.0)])
        fill = simulate_maker_fill(
            bid_book(5.0), trades, side="buy", limit_price=100.0, size=2.0,
            join_ts=ts(0.5), timeout=pd.Timedelta(seconds=10),
        )
        assert fill.filled_size == pytest.approx(0.5)  # t=30 print is beyond timeout
        assert fill.fill_ts is None


class TestGuards:
    @pytest.mark.parametrize(
        "kwargs",
        [
            {"side": "hold", "limit_price": 100.0, "size": 1.0},
            {"side": "buy", "limit_price": 0.0, "size": 1.0},
            {"side": "buy", "limit_price": 100.0, "size": 0.0},
        ],
    )
    def test_bad_args_rejected(self, kwargs):
        trades = make_trade_rows([(1, "sell", 100.0, 1.0)])
        with pytest.raises(ValueError):
            simulate_maker_fill(bid_book(), trades, join_ts=ts(0.5), **kwargs)
