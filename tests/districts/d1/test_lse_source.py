"""LSE raw rows -> District 1 frames: the known_ts rules, day-chunked
pagination over a fake client, and the two "refused at the source" guards
(future window, explicit holdout) -- no network, per the charter.
"""
from __future__ import annotations

import pandas as pd
import pytest

from districts.d1 import lse_source as L
from districts.d1 import schemas as S
from holdout import crystallize

UTC = "UTC"


class FakeLSEClient:
    """Serves canned candle/tick pages keyed by the (start, end) ISO strings
    passed in, and records every call so pagination/chunking is provable."""

    def __init__(self, candle_pages=None, tick_pages=None):
        self.candle_pages = candle_pages or {}
        self.tick_pages = tick_pages or {}
        self.candle_calls = []
        self.tick_calls = []

    def candles(self, symbol, resolution, start, end):
        self.candle_calls.append((symbol, resolution, start, end))
        return self.candle_pages.get((start, end), [])

    def history(self, symbol, start, end):
        self.tick_calls.append((symbol, start, end))
        return self.tick_pages.get((start, end), [])


# --- known_ts rules ----------------------------------------------------------


def test_bar_event_ts_is_the_bucket_close_not_the_start():
    rows = [{"time": "2026-09-15T00:00:00Z", "open": 100, "high": 101, "low": 99, "close": 100.5, "volume": 1.0}]
    df = L.bars_to_frame("lse", "BTC-USD", rows)
    expected_close = pd.Timestamp("2026-09-15T00:00:01Z")
    assert df.iloc[0][S.EVENT_TS] == expected_close


def test_bar_known_ts_adds_the_stated_candle_latency():
    rows = [{"time": "2026-09-15T00:00:00Z", "open": 100, "high": 101, "low": 99, "close": 100.5, "volume": 1.0}]
    df = L.bars_to_frame("lse", "BTC-USD", rows)
    assert df.iloc[0][S.KNOWN_TS] == df.iloc[0][S.EVENT_TS] + L.LSE_CANDLE_LATENCY


def test_bars_to_frame_writes_venue_lse_never_kraken():
    """No venue field in LSE's own crypto catalog (D-134) -- this module must
    never claim the venue is Kraken on its own."""
    rows = [{"time": "2026-09-15T00:00:00Z", "open": 100, "high": 101, "low": 99, "close": 100.5, "volume": 1.0}]
    df = L.bars_to_frame("lse", "BTC-USD", rows)
    assert (df[S.VENUE] == "lse").all()


def test_bars_to_frame_uses_the_shared_bars_schema():
    assert S.SCHEMAS[L.CHANNEL_LSE_BARS_1S] is S.D1_SPOT_BARS_SCHEMA


def test_bars_to_frame_empty_rows_returns_correct_columns():
    df = L.bars_to_frame("lse", "BTC-USD", [])
    assert list(df.columns) == list(S.D1_SPOT_BARS_SCHEMA.columns)


def test_tick_event_ts_is_never_imputed():
    rows = [{"timestamp": "2026-09-15T00:00:00.500Z", "price": 60000.0, "bid": 59999.0, "ask": 60001.0, "volume": 0.1}]
    df = L.ticks_to_frame("lse", "BTC-USD", rows)
    assert df.iloc[0][S.EVENT_TS_IMPUTED] is False or df.iloc[0][S.EVENT_TS_IMPUTED] == False  # noqa: E712


def test_tick_known_ts_adds_the_stated_tick_latency():
    rows = [{"timestamp": "2026-09-15T00:00:00Z", "price": 60000.0, "bid": None, "ask": None, "volume": 0.1}]
    df = L.ticks_to_frame("lse", "BTC-USD", rows)
    assert df.iloc[0][S.KNOWN_TS] == df.iloc[0][S.EVENT_TS] + L.LSE_TICK_LATENCY


def test_tick_bid_ask_may_be_null():
    rows = [{"timestamp": "2026-09-15T00:00:00Z", "price": 60000.0, "bid": None, "ask": None, "volume": 0.1}]
    df = L.ticks_to_frame("lse", "BTC-USD", rows)
    assert pd.isna(df.iloc[0]["bid"])
    assert pd.isna(df.iloc[0]["ask"])


# --- symbol codes -------------------------------------------------------------


def test_unknown_symbol_raises_with_a_clear_message():
    client = FakeLSEClient()
    with pytest.raises(ValueError, match="no LSE symbol code"):
        L.fetch_bars_1s(client, "lse", "DOGE-USD", pd.Timestamp("2020-01-01", tz=UTC), pd.Timestamp("2020-01-02", tz=UTC))


# --- day chunking / pagination -------------------------------------------------


def test_fetch_bars_1s_makes_one_call_per_utc_day():
    start = pd.Timestamp("2026-09-14T12:00:00Z")
    end = pd.Timestamp("2026-09-16T06:00:00Z")
    client = FakeLSEClient()
    L.fetch_bars_1s(client, "lse", "BTC-USD", start, end)
    assert len(client.candle_calls) == 3  # 09-14, 09-15, 09-16
    days = [pd.Timestamp(c[2]).date() for c in client.candle_calls]
    assert days == [pd.Timestamp("2026-09-14").date(), pd.Timestamp("2026-09-15").date(), pd.Timestamp("2026-09-16").date()]


def test_fetch_bars_1s_windows_to_start_end_and_dedupes():
    day = pd.Timestamp("2026-09-15", tz=UTC)
    day_start = day
    rows = [
        {"time": (day_start + pd.Timedelta(seconds=s)).isoformat(), "open": 1, "high": 1, "low": 1, "close": 1, "volume": 0}
        for s in range(0, 5)
    ]
    key = (day_start.isoformat(), (day_start + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)).isoformat())
    client = FakeLSEClient(candle_pages={key: rows})
    start = day_start  # exclusive lower bound in fetch (event_ts > start)
    end = day_start + pd.Timedelta(seconds=3)
    out = L.fetch_bars_1s(client, "lse", "BTC-USD", start, end)
    # event_ts values are close = bucket_start + 1s, for bucket starts 0..4s -> closes 1..5s
    assert list(out[S.EVENT_TS].dt.second) == [1, 2, 3]


def test_fetch_bars_1s_resume_since_continues_from_its_own_day():
    start = pd.Timestamp("2026-09-14", tz=UTC)
    end = pd.Timestamp("2026-09-16", tz=UTC)
    resume = pd.Timestamp("2026-09-15T05:00:00Z")
    client = FakeLSEClient()
    L.fetch_bars_1s(client, "lse", "BTC-USD", start, end, resume_since=resume)
    days = [pd.Timestamp(c[2]).date() for c in client.candle_calls]
    assert days == [pd.Timestamp("2026-09-15").date(), pd.Timestamp("2026-09-16").date()]


def test_fetch_ticks_uses_history_and_chunks_by_day():
    start = pd.Timestamp("2026-09-15T00:00:00Z")
    end = pd.Timestamp("2026-09-16T00:00:01Z")
    client = FakeLSEClient()
    L.fetch_ticks(client, "lse", "BTC-USD", start, end)
    assert len(client.tick_calls) == 2


def test_fetch_bars_1s_empty_result_has_correct_columns():
    client = FakeLSEClient()
    out = L.fetch_bars_1s(client, "lse", "BTC-USD", pd.Timestamp("2026-09-15", tz=UTC), pd.Timestamp("2026-09-15T00:00:01Z"))
    assert list(out.columns) == list(S.D1_SPOT_BARS_SCHEMA.columns)


# --- refused at the source ------------------------------------------------------


def test_fetch_bars_1s_refuses_a_future_window_before_any_call():
    client = FakeLSEClient()

    def _boom(*a, **k):
        raise AssertionError("network should never be reached for a future window")

    client.candles = _boom
    now = pd.Timestamp.now(tz=UTC)
    with pytest.raises(ValueError, match="in the future"):
        L.fetch_bars_1s(client, "lse", "BTC-USD", now, now + pd.Timedelta(days=1))


def test_fetch_ticks_refuses_a_future_window_before_any_call():
    client = FakeLSEClient()
    client.history = lambda *a, **k: (_ for _ in ()).throw(AssertionError("unreachable"))
    now = pd.Timestamp.now(tz=UTC)
    with pytest.raises(ValueError, match="in the future"):
        L.fetch_ticks(client, "lse", "BTC-USD", now, now + pd.Timedelta(days=1))


def test_fetch_bars_1s_checks_an_explicit_holdout_before_any_call():
    client = FakeLSEClient()
    client.candles = lambda *a, **k: (_ for _ in ()).throw(AssertionError("unreachable"))
    boundary = crystallize("D1", pd.Timestamp("2026-01-01", tz=UTC))
    with pytest.raises(Exception) as excinfo:
        L.fetch_bars_1s(
            client, "lse", "BTC-USD",
            pd.Timestamp("2026-01-02", tz=UTC), pd.Timestamp("2026-01-03", tz=UTC),
            holdout=boundary,
        )
    assert "holdout" in type(excinfo.value).__name__.lower() or "HoldoutReachError" in str(type(excinfo.value))


def test_fetch_bars_1s_with_holdout_allows_a_read_before_the_boundary():
    day = pd.Timestamp("2020-01-01", tz=UTC)
    client = FakeLSEClient()
    boundary = crystallize("D1", pd.Timestamp("2026-01-01", tz=UTC))
    out = L.fetch_bars_1s(client, "lse", "BTC-USD", day, day + pd.Timedelta(seconds=1), holdout=boundary)
    assert list(out.columns) == list(S.D1_SPOT_BARS_SCHEMA.columns)
