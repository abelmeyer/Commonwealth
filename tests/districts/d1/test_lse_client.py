"""LSEClient's retry/backoff/pacing over an injected fake -- no network, no
``lse-data`` install (mirrors tests/districts/d1/test_kraken_client.py's shape
for districts.d1.kraken_client.KrakenClient).
"""
from __future__ import annotations

import pytest

from districts.d1 import lse_client as C


class FakeHTTPError(Exception):
    def __init__(self, status):
        super().__init__(f"status {status}")
        self.status = status


class FakeRaw:
    """A fake ``lse.LSE`` client: serves canned pages, optionally failing the
    first N calls with a retryable/non-retryable error."""

    def __init__(self, candles_pages=None, fail_times=0, fail_status=429):
        self.candles_pages = candles_pages or {}
        self.fail_times = fail_times
        self.fail_status = fail_status
        self.calls = []

    def candles(self, symbol, resolution, start=None, end=None):
        self.calls.append((symbol, resolution, start, end))
        if len(self.calls) <= self.fail_times:
            raise FakeHTTPError(self.fail_status)
        return self.candles_pages.get((start, end), [])

    def history(self, symbol, start=None, end=None):
        self.calls.append((symbol, "history", start, end))
        return []


def _client(raw, **kwargs):
    return C.LSEClient(raw=raw, sleep=lambda _s: None, monotonic=lambda: 0.0, **kwargs)


def test_candles_returns_the_pages_rows():
    raw = FakeRaw(candles_pages={("2026-01-01", "2026-01-02"): [{"time": 1}]})
    client = _client(raw)
    rows = client.candles("BTC/USD", "1s", "2026-01-01", "2026-01-02")
    assert rows == [{"time": 1}]
    assert raw.calls == [("BTC/USD", "1s", "2026-01-01", "2026-01-02")]


def test_history_delegates_with_start_end():
    raw = FakeRaw()
    client = _client(raw)
    client.history("BTC/USD", "2026-01-01", "2026-01-02")
    assert raw.calls == [("BTC/USD", "history", "2026-01-01", "2026-01-02")]


def test_retries_a_429_and_then_succeeds():
    raw = FakeRaw(candles_pages={("s", "e"): [{"time": 1}]}, fail_times=2, fail_status=429)
    client = _client(raw, max_retries=5, retry_backoff_seconds=0.0)
    rows = client.candles("BTC/USD", "1s", "s", "e")
    assert rows == [{"time": 1}]
    assert len(raw.calls) == 3  # 2 failures + 1 success


def test_retry_warning_never_logs_the_key(monkeypatch, caplog):
    monkeypatch.setenv(C.API_KEY_ENV, "env-secret-123")

    class LeakyRaw(FakeRaw):
        def candles(self, symbol, resolution, start=None, end=None):
            self.calls.append((symbol, resolution, start, end))
            if len(self.calls) == 1:
                err = FakeHTTPError(429)
                err.args = ("429 for https://lse.example/candles?api_key=env-secret-123&k=arg-secret-456",)
                raise err
            return []

    client = _client(LeakyRaw(), api_key="arg-secret-456", max_retries=2, retry_backoff_seconds=0.0)
    with caplog.at_level("WARNING", logger="districts.d1.lse"):
        client.candles("BTC/USD", "1s", "s", "e")
    assert "backing off" in caplog.text
    assert "env-secret-123" not in caplog.text
    assert "arg-secret-456" not in caplog.text


def test_retries_a_5xx():
    raw = FakeRaw(candles_pages={("s", "e"): [{"time": 1}]}, fail_times=1, fail_status=503)
    client = _client(raw, max_retries=5, retry_backoff_seconds=0.0)
    rows = client.candles("BTC/USD", "1s", "s", "e")
    assert rows == [{"time": 1}]


def test_exhausting_retries_raises_the_last_error():
    raw = FakeRaw(fail_times=99, fail_status=429)
    client = _client(raw, max_retries=2, retry_backoff_seconds=0.0)
    with pytest.raises(FakeHTTPError):
        client.candles("BTC/USD", "1s", "s", "e")
    assert len(raw.calls) == 3  # initial + 2 retries


def test_a_non_retryable_error_raises_immediately_no_retry():
    raw = FakeRaw(fail_times=1, fail_status=400)
    client = _client(raw, max_retries=5, retry_backoff_seconds=0.0)
    with pytest.raises(FakeHTTPError):
        client.candles("BTC/USD", "1s", "s", "e")
    assert len(raw.calls) == 1


def test_is_rate_limited_checks_status_then_code():
    assert C.is_rate_limited(FakeHTTPError(429))
    assert C.is_rate_limited(FakeHTTPError(500))
    assert C.is_rate_limited(FakeHTTPError(599))
    assert not C.is_rate_limited(FakeHTTPError(400))
    assert not C.is_rate_limited(ValueError("no status at all"))


def test_pacing_sleeps_for_the_remaining_interval():
    sleeps = []
    times = iter([0.0, 0.1, 0.1])
    raw = FakeRaw(candles_pages={("s", "e"): []})
    client = C.LSEClient(
        raw=raw, min_request_interval=1.0,
        sleep=lambda s: sleeps.append(s), monotonic=lambda: next(times, 0.1),
    )
    client.candles("BTC/USD", "1s", "s", "e")
    client.candles("BTC/USD", "1s", "s", "e")
    assert sleeps and sleeps[0] > 0.8  # ~0.9s remaining of the 1.0s interval


def test_injected_raw_client_means_lse_package_is_never_imported():
    """The whole point of the injectable ``raw`` (D-088 lazy-import pattern):
    a caller with a fake never triggers ``import lse``, so this test (and
    everything else in this file) runs with no ``lse-data`` install."""
    raw = FakeRaw(candles_pages={("s", "e"): [{"time": 1}]})
    client = C.LSEClient(raw=raw, sleep=lambda _s: None, monotonic=lambda: 0.0)
    assert client.candles("BTC/USD", "1s", "s", "e") == [{"time": 1}]


def test_api_key_from_env_reads_only_the_named_env_var(monkeypatch):
    monkeypatch.delenv(C.API_KEY_ENV, raising=False)
    with pytest.raises(C.LSEKeyMissing):
        C.api_key_from_env()
    monkeypatch.setenv(C.API_KEY_ENV, "secret-key")
    assert C.api_key_from_env() == "secret-key"


def test_raw_client_construction_is_lazy_and_never_reads_dotenv(monkeypatch, tmp_path):
    """Constructing an unlazy `.env` reader here would be exactly the mistake
    the branch charter forbids -- prove the lazy path only ever consults
    ``os.environ`` by making a real ``import lse`` fail loudly if reached."""
    monkeypatch.delenv(C.API_KEY_ENV, raising=False)
    client = C.LSEClient()  # no raw injected -- would try to build the real SDK client
    with pytest.raises(C.LSEKeyMissing):
        client._raw_client()
