"""Kraken raw rows -> District 1 frames: the known_ts rules, and pagination
with a resumable cursor over a fake client (no network, per the charter).
"""
from __future__ import annotations

import pandas as pd
import pytest

from districts.d1 import kraken_source as K
from districts.d1 import schemas as S

UTC = "UTC"


class FakeKrakenClient:
    """Serves canned OHLC/trade pages keyed by the ``since`` cursor passed in."""

    def __init__(self, ohlc_pages=None, trade_pages=None):
        self.ohlc_pages = ohlc_pages or {}
        self.trade_pages = trade_pages or {}
        self.ohlc_calls = []
        self.trade_calls = []

    def ohlc(self, pair, interval_minutes=1, since=None):
        self.ohlc_calls.append(since)
        return self.ohlc_pages.get(since, ([], None))

    def trades(self, pair, since=None):
        self.trade_calls.append(since)
        return self.trade_pages.get(since, ([], None))


# --- known_ts rules ---------------------------------------------------------


def test_bar_event_ts_is_the_bucket_close_not_the_start():
    # Kraken's own "time" field is bucket START (unix seconds).
    rows = [[1_700_000_000, "100", "101", "99", "100.5", "100.2", "1.5", 4]]
    df = K.bars_to_frame("kraken", "BTC-USD", rows, interval_minutes=1)
    expected_close = pd.Timestamp(1_700_000_000, unit="s", tz=UTC) + pd.Timedelta(minutes=1)
    assert df.iloc[0][S.EVENT_TS] == expected_close


def test_bar_known_ts_is_close_plus_the_stated_candle_latency():
    rows = [[1_700_000_000, "100", "101", "99", "100.5", "100.2", "1.5", 4]]
    df = K.bars_to_frame("kraken", "BTC-USD", rows, interval_minutes=1)
    assert df.iloc[0][S.KNOWN_TS] - df.iloc[0][S.EVENT_TS] == K.CANDLE_LATENCY


def test_trade_event_ts_is_the_venues_own_timestamp_never_imputed():
    rows = [[100.0, "0.01", 1_700_000_000.5, "b", "l", "", "T1"]]
    df = K.trades_to_frame("kraken", "BTC-USD", rows)
    assert df.iloc[0][S.EVENT_TS] == pd.Timestamp(1_700_000_000.5, unit="s", tz=UTC)
    assert df.iloc[0][S.EVENT_TS_IMPUTED] == False  # noqa: E712 - explicit bool check


def test_trade_known_ts_is_event_ts_plus_the_stated_trade_latency():
    rows = [[100.0, "0.01", 1_700_000_000.0, "b", "l", "", "T1"]]
    df = K.trades_to_frame("kraken", "BTC-USD", rows)
    assert df.iloc[0][S.KNOWN_TS] - df.iloc[0][S.EVENT_TS] == K.TRADE_LATENCY


def test_trade_side_maps_kraken_b_s_to_buy_sell():
    rows = [
        [100.0, "0.01", 1_700_000_000.0, "b", "l", "", "T1"],
        [100.0, "0.01", 1_700_000_001.0, "s", "l", "", "T2"],
    ]
    df = K.trades_to_frame("kraken", "BTC-USD", rows)
    assert list(df["side"]) == ["buy", "sell"]


def test_trade_without_a_trade_id_is_nullable_not_a_crash():
    """Some venues omit a stable id (TRADES_SCHEMA comment) — older Kraken rows
    had 6 elements, no 7th trade_id."""
    rows = [[100.0, "0.01", 1_700_000_000.0, "b", "l", ""]]
    df = K.trades_to_frame("kraken", "BTC-USD", rows)
    assert df.iloc[0]["trade_id"] is None


def test_unknown_symbol_raises_a_clear_error():
    with pytest.raises(ValueError, match="PAIR_CODES"):
        K.fetch_bars(
            FakeKrakenClient(), "kraken", "DOGE-USD",
            pd.Timestamp("2023-01-01", tz=UTC), pd.Timestamp("2023-01-02", tz=UTC),
        )


# --- pagination / resume -----------------------------------------------------


def test_fetch_bars_pages_forward_until_last_stops_advancing():
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-01T00:05:00", tz=UTC)
    since0 = int(start.timestamp()) - 1
    row = lambda t: [t, "100", "101", "99", "100.5", "100.2", "1.5", 4]  # noqa: E731
    t1 = int(start.timestamp())
    t2 = t1 + 60
    client = FakeKrakenClient(
        ohlc_pages={
            since0: ([row(t1)], t2),
            t2: ([row(t2)], t2),  # last stops advancing -> pagination ends
        }
    )
    df = K.fetch_bars(client, "kraken", "BTC-USD", start, end)
    assert len(df) == 2
    assert client.ohlc_calls == [since0, t2]


def test_fetch_bars_windows_strictly_to_start_end():
    start = pd.Timestamp("2023-01-01T00:01:00", tz=UTC)
    end = pd.Timestamp("2023-01-01T00:02:00", tz=UTC)
    since0 = int(start.timestamp()) - 1
    row = lambda t: [t, "100", "101", "99", "100.5", "100.2", "1.5", 4]  # noqa: E731
    # bucket starting at t=start-60 closes exactly at `start` -> excluded (not > start)
    before = int(start.timestamp()) - 60
    inside = int(start.timestamp())
    client = FakeKrakenClient(ohlc_pages={since0: ([row(before), row(inside)], inside)})
    df = K.fetch_bars(client, "kraken", "BTC-USD", start, end)
    assert len(df) == 1
    assert df.iloc[0][S.EVENT_TS] == pd.Timestamp(inside, unit="s", tz=UTC) + pd.Timedelta(minutes=1)


def test_fetch_bars_resumes_from_a_cursor_without_rewalking_history():
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-01T00:05:00", tz=UTC)
    resume_since = int(start.timestamp()) + 120  # pretend 2 bars already cached
    row = lambda t: [t, "100", "101", "99", "100.5", "100.2", "1.5", 4]  # noqa: E731
    client = FakeKrakenClient(ohlc_pages={resume_since: ([row(resume_since)], resume_since)})
    df = K.fetch_bars(client, "kraken", "BTC-USD", start, end, resume_since=resume_since)
    assert client.ohlc_calls == [resume_since]  # never asked for the earlier window again
    assert len(df) == 1


def test_fetch_bars_refuses_a_window_older_than_kraken_serves():
    """Kraken's OHLC answers an old ``since`` with only its ~720 most recent bars."""
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-06-01T00:00:00", tz=UTC)
    since0 = int(start.timestamp()) - 1
    recent = int(end.timestamp()) - 720 * 60
    row = lambda t: [t, "100", "101", "99", "100.5", "100.2", "1.5", 4]  # noqa: E731
    client = FakeKrakenClient(ohlc_pages={since0: ([row(recent)], recent)})
    with pytest.raises(K.KrakenOHLCDepthExceeded):
        K.fetch_bars(client, "kraken", "BTC-USD", start, end)


def test_fetch_trades_pages_and_dedups_by_trade_id():
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-01T00:05:00", tz=UTC)
    since0 = str(int(start.timestamp() * 1e9))
    t1 = start.timestamp() + 1
    t2 = start.timestamp() + 2
    page1 = [[100.0, "0.01", t1, "b", "l", "", "T1"]]
    last1 = str(int(t1 * 1e9))
    page2 = [[100.0, "0.01", t1, "b", "l", "", "T1"], [100.0, "0.02", t2, "s", "l", "", "T2"]]
    last2 = str(int(t2 * 1e9))
    client = FakeKrakenClient(trade_pages={since0: (page1, last1), last1: (page2, last2), last2: (page2, last2)})
    df = K.fetch_trades(client, "kraken", "BTC-USD", start, end)
    assert sorted(df["trade_id"]) == ["T1", "T2"]
