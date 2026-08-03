"""Thin read-only client for Kalshi's public v2 market-data endpoints.

Stdlib-only (urllib), mirroring alerts.py: no new dependency for I/O this
simple. The transport is injectable so every consumer is unit-testable with
canned payloads and no network. Strictly read-only by construction — the only
verb this module knows is GET, so it structurally cannot take trading action
(the D-019/LLM-write-access invariant extended to D3).
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

# fetch(url, timeout) -> parsed JSON dict. Swap in tests.
Fetch = Callable[[str, float], "dict[str, Any]"]


def http_fetch(url: str, timeout: float) -> "dict[str, Any]":  # pragma: no cover - network
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class KalshiClient:
    """GET wrappers for the three endpoints the poller needs."""

    def __init__(self, api_base: str, timeout: float, fetch: Optional[Fetch] = None) -> None:
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout
        self._fetch = fetch or http_fetch

    def _get(self, path: str, **params: Any) -> "dict[str, Any]":
        query = {k: v for k, v in params.items() if v is not None}
        url = f"{self.api_base}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        return self._fetch(url, self.timeout)

    def open_markets(self, series_ticker: str) -> "list[dict[str, Any]]":
        """All open markets under one series, following cursor pagination."""
        markets: "list[dict[str, Any]]" = []
        cursor: Optional[str] = None
        while True:
            page = self._get("/markets", series_ticker=series_ticker, status="open", cursor=cursor)
            markets.extend(page.get("markets") or [])
            cursor = page.get("cursor") or None
            if not cursor:
                return markets

    def orderbook(self, market_ticker: str) -> "dict[str, Any]":
        """One market's current book: {'yes': [[price, count], ...], 'no': [...]}."""
        return self._get(f"/markets/{market_ticker}/orderbook").get("orderbook") or {}

    def trades(self, market_ticker: str, min_ts: Optional[int] = None) -> "list[dict[str, Any]]":
        """Trades for one market since ``min_ts`` (epoch seconds), all pages."""
        trades: "list[dict[str, Any]]" = []
        cursor: Optional[str] = None
        while True:
            page = self._get("/markets/trades", ticker=market_ticker, min_ts=min_ts, cursor=cursor)
            trades.extend(page.get("trades") or [])
            cursor = page.get("cursor") or None
            if not cursor:
                return trades
