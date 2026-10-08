"""Kraken's public REST client: pagination cursors, and the HTTP-200-body rate
limit / retry-with-backoff path (Kraken never answers a rate limit with 429).
"""
from __future__ import annotations

import pytest

from districts.d1.kraken_client import (
    KrakenAPIError,
    KrakenClient,
    KrakenRateLimited,
    is_rate_limited,
)


def test_is_rate_limited_recognizes_the_kraken_body_shape():
    assert is_rate_limited(KrakenRateLimited("EAPI:Rate limit exceeded"))


def test_is_rate_limited_false_for_an_ordinary_api_error():
    assert not is_rate_limited(KrakenAPIError("EQuery:Unknown asset pair"))


def _fetch_sequence(responses):
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        result = responses[len(calls) - 1]
        if isinstance(result, Exception):
            raise result
        return result

    return fetch, calls


def test_ohlc_takes_the_single_non_last_key_whatever_its_spelling():
    payload = {"error": [], "result": {"XXBTZUSD": [[1, "1", "2", "0.5", "1.5", "1", "10", 4]], "last": 1000}}
    fetch, calls = _fetch_sequence([payload])
    client = KrakenClient(fetch=fetch, min_request_interval=0, max_retries=0)
    rows, last = client.ohlc("XBTUSD", interval_minutes=1, since=0)
    assert rows == [[1, "1", "2", "0.5", "1.5", "1", "10", 4]]
    assert last == 1000


def test_trades_returns_the_venues_nanosecond_last_cursor_as_a_string():
    payload = {"error": [], "result": {"XXBTZUSD": [[100.0, "1", 1000.0, "b", "l", "", "T1"]], "last": "1000000000000"}}
    fetch, calls = _fetch_sequence([payload])
    client = KrakenClient(fetch=fetch, min_request_interval=0, max_retries=0)
    rows, last = client.trades("XBTUSD", since="0")
    assert last == "1000000000000"
    assert isinstance(last, str)


def test_a_populated_error_array_that_is_not_a_rate_limit_raises_immediately():
    payload = {"error": ["EQuery:Unknown asset pair"], "result": {}}
    fetch, calls = _fetch_sequence([payload])
    client = KrakenClient(fetch=fetch, min_request_interval=0, max_retries=3)
    with pytest.raises(KrakenAPIError):
        client.ohlc("NOTAPAIR")
    assert len(calls) == 1  # no retry burned on a non-rate-limit error


def test_rate_limit_body_triggers_exponential_backoff_then_succeeds():
    ok_payload = {"error": [], "result": {"XXBTZUSD": [], "last": 5}}
    responses = [
        {"error": ["EAPI:Rate limit exceeded"], "result": {}},
        {"error": ["EAPI:Rate limit exceeded"], "result": {}},
        ok_payload,
    ]
    fetch, calls = _fetch_sequence(responses)
    sleeps = []
    client = KrakenClient(
        fetch=fetch, min_request_interval=0, max_retries=3, retry_backoff_seconds=1.0,
        sleep=sleeps.append, monotonic=lambda: 0.0,
    )
    rows, last = client.ohlc("XBTUSD")
    assert rows == []
    assert last == 5
    assert len(calls) == 3
    assert sleeps == [1.0, 2.0]  # 1 * 2**0, 1 * 2**1


def test_retries_exhausted_reraises():
    responses = [{"error": ["EAPI:Rate limit exceeded"], "result": {}}] * 3
    fetch, calls = _fetch_sequence(responses)
    client = KrakenClient(
        fetch=fetch, min_request_interval=0, max_retries=2, retry_backoff_seconds=0.01,
        sleep=lambda _s: None, monotonic=lambda: 0.0,
    )
    with pytest.raises(KrakenRateLimited):
        client.ohlc("XBTUSD")
    assert len(calls) == 3  # initial + 2 retries


def test_pacing_sleeps_the_remaining_floor_between_requests():
    payload = {"error": [], "result": {"XXBTZUSD": [], "last": None}}
    fetch, calls = _fetch_sequence([payload, payload])
    clock = {"t": 0.0}
    sleeps = []

    def monotonic():
        return clock["t"]

    def sleep(seconds):
        sleeps.append(seconds)
        clock["t"] += seconds

    client = KrakenClient(fetch=fetch, min_request_interval=1.0, max_retries=0, sleep=sleep, monotonic=monotonic)
    client.ohlc("XBTUSD")
    clock["t"] += 0.4  # only 0.4s elapsed before the second call
    client.ohlc("XBTUSD")
    assert sleeps == [pytest.approx(0.6)]
