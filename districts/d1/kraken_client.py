"""Thin read-only client for Kraken's public REST market-data endpoints.

Kraken spot is District 1's recording AND trading venue (D-035/D-036); this is
the *history* Kraken serves over REST for dates the live recorder does not have
(``config/d1_universe.yaml`` records ``trades`` from the home node going
forward only). Stdlib ``urllib`` only, mirroring ``cornucopia/kalshi/client.py``:
no new HTTP dependency, an injectable transport so every consumer is
unit-testable against canned payloads and no network, GET only.

**Kraken answers a rate limit or a bad request with HTTP 200.** The failure is
inside the JSON body's ``error`` array (``["EAPI:Rate limit exceeded"]``,
``["EGeneral:Temporary lockout"]``, ...), never a 429/5xx status — so the
retry classifier reads the body, not the status code, unlike the Kalshi client
this mirrors.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, List, Optional, Tuple

log = logging.getLogger("districts.d1.kraken")

API_BASE = "https://api.kraken.com/0/public"

#: fetch(url, timeout) -> parsed JSON dict. Swap in tests.
Fetch = Callable[[str, float], "dict[str, Any]"]


def http_fetch(url: str, timeout: float) -> "dict[str, Any]":  # pragma: no cover - network
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "commonwealth-research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class KrakenAPIError(RuntimeError):
    """Kraken answered with a non-empty ``error`` array that is not a rate limit."""


class KrakenRateLimited(RuntimeError):
    """Kraken's own rate-limit / temporary-lockout message (HTTP 200 body)."""


def _classify(payload: "dict[str, Any]") -> None:
    errors = payload.get("error") or []
    if not errors:
        return
    text = "; ".join(str(e) for e in errors)
    lowered = text.lower()
    if "rate limit" in lowered or "too many requests" in lowered or "temporary lockout" in lowered:
        raise KrakenRateLimited(text)
    raise KrakenAPIError(text)


def is_rate_limited(exc: BaseException) -> bool:
    """True for a response that means "slow down", not "no" — the retry loop's test."""
    if isinstance(exc, KrakenRateLimited):
        return True
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code == 429 or 500 <= code < 600
    return False


class KrakenClient:
    """GET wrappers for Kraken's public OHLC and Trades endpoints."""

    def __init__(
        self,
        api_base: str = API_BASE,
        timeout: float = 10.0,
        fetch: Optional[Fetch] = None,
        *,
        min_request_interval: float = 1.0,
        max_retries: int = 5,
        retry_backoff_seconds: float = 2.0,
        sleep: Optional[Callable[[float], None]] = None,
        monotonic: Optional[Callable[[], float]] = None,
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout
        self._fetch = fetch or http_fetch
        self.min_request_interval = max(0.0, float(min_request_interval))
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        # Injectable so tests assert on pacing/backoff without spending real time.
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic
        self._last_request_at: Optional[float] = None

    def _pace(self) -> None:
        if self.min_request_interval <= 0 or self._last_request_at is None:
            return
        waited = self._monotonic() - self._last_request_at
        remaining = self.min_request_interval - waited
        if remaining > 0:
            self._sleep(remaining)

    def _get(self, path: str, **params: Any) -> "dict[str, Any]":
        query = {k: v for k, v in params.items() if v is not None}
        url = f"{self.api_base}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)

        attempt = 0
        while True:
            self._pace()
            try:
                payload = self._fetch(url, self.timeout)
                self._last_request_at = self._monotonic()
                _classify(payload)
                return payload
            except Exception as exc:  # noqa: BLE001 - classified immediately
                self._last_request_at = self._monotonic()
                if attempt >= self.max_retries or not is_rate_limited(exc):
                    raise
                delay = self.retry_backoff_seconds * (2 ** attempt)
                log.warning(
                    "Kraken %s: %s -- backing off %.1fs (retry %d/%d)",
                    path, exc, delay, attempt + 1, self.max_retries,
                )
                self._sleep(delay)
                attempt += 1

    def ohlc(
        self, pair: str, interval_minutes: int = 1, since: Optional[int] = None
    ) -> "Tuple[List[Any], Optional[int]]":
        """One page of OHLC rows for ``pair`` and the venue's ``last`` cursor.

        Kraken serves at most ~720 intervals per call regardless of ``since``
        -- a venue limit, not a bug here: the caller pages forward with the
        returned ``last`` until it stops advancing (``kraken_source.fetch_bars``).
        The result envelope keys the rows by Kraken's own pair name (which may
        differ from the ``pair`` argument, e.g. ``XXBTZUSD``), so the single
        non-``last`` key is taken whatever it is spelled.
        """
        payload = self._get("/OHLC", pair=pair, interval=interval_minutes, since=since)
        result = payload.get("result") or {}
        last = result.get("last")
        rows: "List[Any]" = []
        for key, value in result.items():
            if key == "last":
                continue
            rows = value or []
            break
        return rows, (int(last) if last is not None else None)

    def trades(self, pair: str, since: Optional[str] = None) -> "Tuple[List[Any], Optional[str]]":
        """One page of trades (up to 1000) for ``pair`` and the venue's ``last``
        cursor -- a nanosecond-resolution string, passed verbatim as the next
        ``since`` (Kraken's own pagination contract; do not parse it as seconds).
        """
        payload = self._get("/Trades", pair=pair, since=since)
        result = payload.get("result") or {}
        last = result.get("last")
        rows: "List[Any]" = []
        for key, value in result.items():
            if key == "last":
                continue
            rows = value or []
            break
        return rows, (str(last) if last is not None else None)


__all__ = ["KrakenAPIError", "KrakenClient", "KrakenRateLimited", "http_fetch", "is_rate_limited"]
