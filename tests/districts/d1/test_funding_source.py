"""Bybit funding-rate history: pagination backward from `end`, and the
"known at settlement" timestamp rule (no network, per the charter).
"""
from __future__ import annotations

import pandas as pd
import pytest

from districts.d1 import funding_source as F
from districts.d1 import schemas as S

UTC = "UTC"


class FakeBybitClient:
    def __init__(self, pages):
        # pages: dict keyed by the `endTime` cursor -> list of raw rows
        self.pages = pages
        self.calls = []

    def funding_history(self, symbol, start_ms, end_ms):
        self.calls.append(end_ms)
        return self.pages.get(end_ms, [])


def _row(ts_ms, rate="0.0001"):
    return {"symbol": "BTCUSDT", "fundingRate": rate, "fundingRateTimestamp": str(ts_ms)}


def test_known_ts_equals_event_ts_settlement_is_the_source_of_knowledge():
    df = F.funding_to_frame("bybit", "BTC-USD", [_row(1_700_000_000_000)])
    assert df.iloc[0][S.KNOWN_TS] == df.iloc[0][S.EVENT_TS]


def test_funding_rate_is_parsed_as_float():
    df = F.funding_to_frame("bybit", "BTC-USD", [_row(1_700_000_000_000, rate="-0.00015")])
    assert df.iloc[0]["funding_rate"] == pytest.approx(-0.00015)


def test_mark_price_and_next_funding_ts_are_nullable_when_unavailable():
    df = F.funding_to_frame("bybit", "BTC-USD", [_row(1_700_000_000_000)])
    assert pd.isna(df.iloc[0]["mark_price"])
    assert pd.isna(df.iloc[0]["next_funding_ts"])


def test_fetch_funding_pages_backward_from_end_until_it_reaches_start():
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-02T00:00:00", tz=UTC)
    end_ms = int(end.timestamp() * 1000)
    # The oldest row on the second page is AT start (== start_ms), so the
    # pager recognizes it has reached the left edge and stops without a
    # third round trip.
    start_ms = int(start.timestamp() * 1000)
    mid_ms = end_ms - 8 * 3600 * 1000
    client = FakeBybitClient(
        {
            end_ms: [_row(end_ms - 3600 * 1000), _row(mid_ms)],
            mid_ms - 1: [_row(start_ms)],
        }
    )
    df = F.fetch_funding(client, "bybit", "BTC-USD", start, end)
    assert len(df) == 3
    assert client.calls == [end_ms, mid_ms - 1]


def test_fetch_funding_stops_when_no_more_rows():
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-02T00:00:00", tz=UTC)
    end_ms = int(end.timestamp() * 1000)
    client = FakeBybitClient({end_ms: [_row(end_ms - 3600 * 1000)]})
    df = F.fetch_funding(client, "bybit", "BTC-USD", start, end)
    assert len(df) == 1


def test_fetch_funding_windows_to_start_end_inclusive():
    start = pd.Timestamp("2023-01-01T00:00:00", tz=UTC)
    end = pd.Timestamp("2023-01-02T00:00:00", tz=UTC)
    end_ms = int(end.timestamp() * 1000)
    outside_ms = int(start.timestamp() * 1000) - 3600 * 1000  # before start
    client = FakeBybitClient({end_ms: [_row(end_ms), _row(outside_ms)]})
    df = F.fetch_funding(client, "bybit", "BTC-USD", start, end)
    assert len(df) == 1
    assert df.iloc[0][S.EVENT_TS] == end


def test_is_rate_limited_recognizes_429_and_5xx():
    class FakeHTTPError(Exception):
        def __init__(self, code):
            self.code = code

    assert F.is_rate_limited(FakeHTTPError(429))
    assert F.is_rate_limited(FakeHTTPError(503))
    assert not F.is_rate_limited(FakeHTTPError(404))
