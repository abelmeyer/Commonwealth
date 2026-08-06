"""Book reconstruction: snapshot/delta semantics and the known_ts cutoff."""
from __future__ import annotations

import pandas as pd
import pytest

from costs.book import book_state, mid_asof
from tests.costs.frames import make_book_rows, simple_book_frame, ts


class TestReconstruction:
    def test_snapshot_state(self):
        state = book_state(simple_book_frame(), ts(5))
        assert state.best_bid == 99.0
        assert state.best_ask == 100.0
        assert state.mid == 99.5
        assert state.spread_bps == pytest.approx((100.0 - 99.0) / 99.5 * 1e4)
        assert list(state.asks["price"]) == [100.0, 101.0, 102.0]
        assert list(state.bids["price"]) == [99.0, 98.0]

    def test_delta_removes_level_and_adds_level(self):
        state = book_state(simple_book_frame(), ts(11))
        assert state.best_ask == 101.0  # ask@100 removed via size 0
        assert state.best_bid == 99.5  # new level added
        assert state.mid == pytest.approx(100.25)

    def test_delta_updates_size_last_wins(self):
        df = make_book_rows(
            [
                (0, "ask", 100.0, 1.0, True),
                (0, "bid", 99.0, 1.0, True),
                (5, "ask", 100.0, 7.0, False),
            ]
        )
        assert book_state(df, ts(6)).depth_at("ask", 100.0) == 7.0

    def test_snapshot_replaces_whole_book(self):
        df = make_book_rows(
            [
                (0, "bid", 99.0, 2.0, True),
                (0, "ask", 100.0, 1.0, True),
                (10, "bid", 90.0, 3.0, True),  # new snapshot: only these levels live
                (10, "ask", 91.0, 4.0, True),
            ]
        )
        state = book_state(df, ts(11))
        assert state.best_bid == 90.0
        assert state.best_ask == 91.0
        assert state.depth_at("bid", 99.0) == 0.0  # pre-snapshot level is gone

    def test_empty_before_first_row(self):
        state = book_state(simple_book_frame(), ts(0) - pd.Timedelta(seconds=1))
        assert state.mid is None
        assert state.best_bid is None


class TestTwoTimestampRule:
    def test_cutoff_is_known_ts_not_event_ts(self):
        # Rows carry event_ts = known_ts - 50ms. A cutoff 10ms before the
        # delta's known_ts is AFTER its event_ts — an event_ts filter would
        # leak the update in; the known_ts filter must not.
        cutoff = ts(10) - pd.Timedelta(milliseconds=10)
        state = book_state(simple_book_frame(), cutoff)
        assert state.best_ask == 100.0  # delta not yet knowable
        assert state.mid == 99.5

    def test_row_visible_exactly_at_known_ts(self):
        assert mid_asof(simple_book_frame(), ts(10)) == pytest.approx(100.25)

    def test_naive_timestamp_rejected(self):
        with pytest.raises(ValueError, match="timezone-aware"):
            book_state(simple_book_frame(), pd.Timestamp("2026-08-01T00:00:05"))


class TestGuards:
    def test_mixed_instruments_rejected(self):
        a = simple_book_frame()
        b = make_book_rows([(0, "bid", 1.0, 1.0, True)], symbol="ETH-USD")
        both = pd.concat([a, b], ignore_index=True)
        with pytest.raises(ValueError, match="single"):
            book_state(both, ts(1))

    def test_invalid_frame_rejected(self):
        bad = simple_book_frame().drop(columns=["side"])
        with pytest.raises(Exception):  # pandera SchemaError(s)
            book_state(bad, ts(1))
