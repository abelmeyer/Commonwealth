"""options_lab.deribit.DeribitClient over canned payloads — no network.

Fixtures under tests/options_lab/fixtures/deribit/ are the `result` arrays for
get_instruments / get_book_summary_by_currency, trimmed to two expiries of a
handful of strikes each (see the docstring in options_lab/quotes.py for what
the fixtures also exercise on the quote-conversion side).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

pytest.importorskip("numpy", reason="numpy is options_lab's runtime dep — requirements-optionslab.txt")

import options_lab.deribit as deribit_module
from options_lab.deribit import DeribitClient, DeribitError, is_retryable

FIXTURES = Path(__file__).parent / "fixtures" / "deribit"


def _load(name: str):
    with open(FIXTURES / f"{name}.json") as fh:
        return json.load(fh)


class HTTPErrorLike(Exception):
    """Stands in for urllib.error.HTTPError: is_retryable only reads .code."""

    def __init__(self, code: int, message: str = "boom") -> None:
        super().__init__(message)
        self.code = code


class ScriptedFetch:
    """Maps a URL substring to either a canned payload or a queue of
    exceptions-then-payload, so tests can script "429, 429, then success"
    without any real HTTP.
    """

    def __init__(self) -> None:
        self.calls: "list[str]" = []
        self._by_substring: "dict[str, object]" = {}

    def on(self, substring: str, response) -> None:
        self._by_substring[substring] = response

    def __call__(self, url: str, timeout: float):
        self.calls.append(url)
        for substring, response in self._by_substring.items():
            if substring in url:
                if isinstance(response, list):
                    # A scripted sequence: pop the next step (exception or payload).
                    step = response.pop(0)
                    if isinstance(step, Exception):
                        raise step
                    return step
                return response
        raise AssertionError(f"unscripted URL: {url}")


def _envelope(result):
    return {"jsonrpc": "2.0", "result": result}


def test_get_instruments_returns_the_result_array():
    fetch = ScriptedFetch()
    fetch.on("get_instruments", _envelope(_load("btc_instruments")))
    client = DeribitClient("https://www.deribit.com", 5.0, fetch)

    result = client.get_instruments("BTC")

    assert result == _load("btc_instruments")
    assert "currency=BTC" in fetch.calls[0]
    assert "kind=option" in fetch.calls[0]
    assert "expired=false" in fetch.calls[0]


def test_get_book_summary_by_currency_returns_the_result_array():
    fetch = ScriptedFetch()
    fetch.on("get_book_summary_by_currency", _envelope(_load("btc_book_summary")))
    client = DeribitClient("https://www.deribit.com", 5.0, fetch)

    result = client.get_book_summary_by_currency("BTC")

    assert result == _load("btc_book_summary")


def test_get_only_two_methods_exist_and_neither_can_write():
    """Structural GET-only check: the only public API surface is these two
    read methods — there is no way to reach an authenticated or write path.
    """
    public_methods = {
        name for name in dir(DeribitClient)
        if not name.startswith("_") and callable(getattr(DeribitClient, name))
    }
    assert public_methods == {"get_instruments", "get_book_summary_by_currency"}


def test_retries_on_429_then_succeeds():
    fetch = ScriptedFetch()
    fetch.on("get_instruments", [HTTPErrorLike(429), _envelope(_load("btc_instruments"))])
    sleeps: "list[float]" = []
    client = DeribitClient(
        "https://www.deribit.com", 5.0, fetch,
        max_retries=3, retry_backoff_seconds=1.0, sleep=sleeps.append, monotonic=lambda: 0.0,
    )

    result = client.get_instruments("BTC")

    assert result == _load("btc_instruments")
    assert sleeps == [1.0]  # one backoff, at the base delay (2**0 == 1)


def test_retries_on_5xx():
    fetch = ScriptedFetch()
    fetch.on("get_instruments", [HTTPErrorLike(503), _envelope(_load("btc_instruments"))])
    client = DeribitClient(
        "https://www.deribit.com", 5.0, fetch,
        max_retries=2, retry_backoff_seconds=0.01, sleep=lambda s: None,
    )

    result = client.get_instruments("BTC")
    assert result == _load("btc_instruments")


def test_never_retries_on_400():
    fetch = ScriptedFetch()
    fetch.on("get_instruments", [HTTPErrorLike(400)])
    sleeps: "list[float]" = []
    client = DeribitClient(
        "https://www.deribit.com", 5.0, fetch,
        max_retries=5, retry_backoff_seconds=1.0, sleep=sleeps.append,
    )

    with pytest.raises(HTTPErrorLike):
        client.get_instruments("BTC")
    assert sleeps == []  # no backoff was ever attempted
    assert len(fetch.calls) == 1  # no retry burned a second request


def test_exhausted_retry_budget_raises_the_last_error():
    fetch = ScriptedFetch()
    fetch.on("get_instruments", [HTTPErrorLike(429), HTTPErrorLike(429)])
    client = DeribitClient(
        "https://www.deribit.com", 5.0, fetch,
        max_retries=1, retry_backoff_seconds=0.0, sleep=lambda s: None,
    )

    with pytest.raises(HTTPErrorLike):
        client.get_instruments("BTC")
    assert len(fetch.calls) == 2  # the original attempt plus exactly one retry


def test_pacing_holds_the_floor_between_requests():
    fetch = ScriptedFetch()
    fetch.on("get_instruments", _envelope(_load("btc_instruments")))
    fetch.on("get_book_summary_by_currency", _envelope(_load("btc_book_summary")))
    sleeps: "list[float]" = []
    clock = {"t": 0.0}
    client = DeribitClient(
        "https://www.deribit.com", 5.0, fetch,
        min_request_interval=0.2, sleep=sleeps.append, monotonic=lambda: clock["t"],
    )

    client.get_instruments("BTC")
    client.get_book_summary_by_currency("BTC")

    assert sleeps == [0.2]  # no wait before the first request, the full floor before the second


def test_unrecognised_envelope_raises_and_logs_once(caplog):
    deribit_module._seen_envelopes.clear()  # dedup state is module-global; isolate this test
    fetch = ScriptedFetch()
    fetch.on("get_instruments", {"jsonrpc": "2.0", "unexpected_key": []})
    client = DeribitClient("https://www.deribit.com", 5.0, fetch)

    with caplog.at_level(logging.WARNING, logger="options_lab.deribit"):
        with pytest.raises(DeribitError):
            client.get_instruments("BTC")
        with pytest.raises(DeribitError):
            client.get_instruments("BTC")

    warnings = [r for r in caplog.records if "unrecognised response envelope" in r.message]
    assert len(warnings) == 1  # logged once, not once per call


def test_in_band_json_rpc_error_is_never_retried():
    """Deribit answers a rejected call with HTTP 200 and {"error": ...} —
    is_retryable only ever sees transport-level exceptions, so this must
    surface immediately rather than exhaust the retry budget on something a
    retry could never fix.
    """
    fetch = ScriptedFetch()
    fetch.on("get_instruments", {"jsonrpc": "2.0", "error": {"code": 10, "message": "bad_request"}})
    client = DeribitClient("https://www.deribit.com", 5.0, fetch, max_retries=3, sleep=lambda s: None)

    with pytest.raises(DeribitError):
        client.get_instruments("BTC")
    assert len(fetch.calls) == 1


def test_is_retryable_classifies_by_http_code_and_message():
    assert is_retryable(HTTPErrorLike(429))
    assert is_retryable(HTTPErrorLike(500))
    assert is_retryable(HTTPErrorLike(503))
    assert not is_retryable(HTTPErrorLike(400))
    assert not is_retryable(HTTPErrorLike(404))
    assert is_retryable(Exception("429 Too Many Requests"))
    assert not is_retryable(Exception("connection reset"))
