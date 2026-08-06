"""MidPriceTracker: reference price derived only from already-observed events."""
import pandas as pd

from cornucopia.recorder import schemas as S

from arena.events import MarketEvent
from arena.pricing import MidPriceTracker

T0 = pd.Timestamp("2026-01-01T00:00:00Z")
T1 = pd.Timestamp("2026-01-01T00:00:01Z")


def book_event(known_ts, side, price, size, symbol="BTC"):
    return MarketEvent(
        channel=S.CHANNEL_BOOK,
        known_ts=known_ts,
        event_ts=known_ts,
        venue="SYNTH",
        symbol=symbol,
        fields={S.SIDE: side, S.PRICE: price, S.SIZE: size, S.IS_SNAPSHOT: False},
    )


def trade_event(known_ts, price, symbol="BTC"):
    return MarketEvent(
        channel=S.CHANNEL_TRADES,
        known_ts=known_ts,
        event_ts=known_ts,
        venue="SYNTH",
        symbol=symbol,
        fields={S.SIDE: "buy", S.PRICE: price, S.SIZE: 1.0},
    )


def funding_event(known_ts, mark_price, symbol="BTC"):
    return MarketEvent(
        channel=S.CHANNEL_FUNDING,
        known_ts=known_ts,
        event_ts=known_ts,
        venue="SYNTH",
        symbol=symbol,
        fields={S.FUNDING_RATE: 0.0001, S.MARK_PRICE: mark_price, S.NEXT_FUNDING_TS: known_ts},
    )


def test_no_price_before_any_event():
    tracker = MidPriceTracker()
    assert tracker.price("BTC") is None


def test_book_mid_needs_both_sides():
    tracker = MidPriceTracker()
    tracker.observe(book_event(T0, "bid", 99.0, 1.0))
    assert tracker.price("BTC") is None  # only one side seen so far
    tracker.observe(book_event(T0, "ask", 101.0, 1.0))
    assert tracker.price("BTC") == 100.0


def test_book_best_bid_ask_within_a_group():
    tracker = MidPriceTracker()
    for side, price in [("bid", 98.0), ("bid", 99.0), ("ask", 102.0), ("ask", 101.0)]:
        tracker.observe(book_event(T0, side, price, 1.0))
    # best bid = max(98,99)=99, best ask = min(102,101)=101 -> mid 100
    assert tracker.price("BTC") == 100.0


def test_zero_size_level_removal_does_not_move_touch():
    tracker = MidPriceTracker()
    tracker.observe(book_event(T0, "bid", 99.0, 1.0))
    tracker.observe(book_event(T0, "ask", 101.0, 1.0))
    tracker.observe(book_event(T0, "bid", 150.0, 0.0))  # a removal, not a real bid
    assert tracker.price("BTC") == 100.0


def test_new_known_ts_group_resets_stale_touch():
    tracker = MidPriceTracker()
    tracker.observe(book_event(T0, "bid", 99.0, 1.0))
    tracker.observe(book_event(T0, "ask", 101.0, 1.0))
    assert tracker.price("BTC") == 100.0
    # New tick: only a bid arrives so far — the old ask must not leak forward.
    tracker.observe(book_event(T1, "bid", 199.0, 1.0))
    assert tracker.price("BTC") == 100.0  # unchanged: no complete pair in the new group yet
    tracker.observe(book_event(T1, "ask", 201.0, 1.0))
    assert tracker.price("BTC") == 200.0


def test_trade_overwrites_reference_price():
    tracker = MidPriceTracker()
    tracker.observe(book_event(T0, "bid", 99.0, 1.0))
    tracker.observe(book_event(T0, "ask", 101.0, 1.0))
    tracker.observe(trade_event(T1, 105.0))
    assert tracker.price("BTC") == 105.0


def test_funding_mark_price_seeds_reference_price():
    tracker = MidPriceTracker()
    assert tracker.price("BTC") is None
    tracker.observe(funding_event(T0, mark_price=500.0))
    assert tracker.price("BTC") == 500.0


def test_assets_are_independent():
    tracker = MidPriceTracker()
    tracker.observe(book_event(T0, "bid", 99.0, 1.0, symbol="BTC"))
    tracker.observe(book_event(T0, "ask", 101.0, 1.0, symbol="BTC"))
    assert tracker.price("ETH") is None
    assert tracker.price("BTC") == 100.0


def test_snapshot_is_a_defensive_copy():
    tracker = MidPriceTracker()
    tracker.observe(book_event(T0, "bid", 99.0, 1.0))
    tracker.observe(book_event(T0, "ask", 101.0, 1.0))
    snap = tracker.snapshot()
    snap["BTC"] = -1.0
    assert tracker.price("BTC") == 100.0
