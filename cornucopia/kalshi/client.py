"""Thin read-only client for Kalshi's public v2 market-data endpoints.

Stdlib-only (urllib), mirroring alerts.py: no new dependency for I/O this
simple. The transport is injectable so every consumer is unit-testable with
canned payloads and no network. Strictly read-only by construction — the only
verb this module knows is GET, so it structurally cannot take trading action
(the D-019/LLM-write-access invariant extended to D3).
"""
from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

log = logging.getLogger("kalshi.client")

# Envelope spellings for the orderbook response. `orderbook_fp` is what the
# live API returned on 2026-08-05 ("fp" = the floating-point/decimal shape
# that also renamed the trade fields, D-051); `orderbook` was the documented
# name. Both are accepted so a rollback either way keeps recording.
_ORDERBOOK_KEYS = ("orderbook", "orderbook_fp")


def _first_present(payload: "dict[str, Any]", keys: "tuple[str, ...]") -> Any:
    for key in keys:
        value = payload.get(key)
        if value:
            return value
    return None

# Distinct response envelopes already reported, so a 347-market cycle logs the
# shape once rather than 347 times.
_seen_envelopes: "set[str]" = set()


def _note_envelope(payload: Any, expected_key: str) -> None:
    """Report an unrecognised response envelope once per distinct shape."""
    keys = sorted(payload) if isinstance(payload, dict) else type(payload).__name__
    signature = f"{expected_key}:{keys}"
    if signature in _seen_envelopes or len(_seen_envelopes) >= 4:
        return
    _seen_envelopes.add(signature)
    log.warning(
        "Kalshi response has no usable %r: observed keys=%s sample=%s",
        expected_key, keys, repr(payload)[:300],
    )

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

    def settled_markets(
        self, series_ticker: str, min_close_ts: Optional[int] = None
    ) -> "list[dict[str, Any]]":
        """Markets under one series that have SETTLED, newest window first.

        ``min_close_ts`` (epoch seconds) bounds the query to markets that
        closed since then — without it the set grows without limit and every
        two-minute cycle would re-page the whole history of the series.

        Kalshi has two spellings for "this is over": `status=settled` and
        `status=finalized` (settled markets move to finalized once payouts
        complete). Both are asked for and the results merged by ticker, so a
        resolution is recorded whichever side of that transition the poll
        catches — the same defensiveness the trade parser needed when the
        venue renamed its price fields under us (D-051).
        """
        by_ticker: "dict[str, dict[str, Any]]" = {}
        for status in ("settled", "finalized"):
            cursor: Optional[str] = None
            while True:
                page = self._get(
                    "/markets",
                    series_ticker=series_ticker,
                    status=status,
                    min_close_ts=min_close_ts,
                    cursor=cursor,
                )
                for market in page.get("markets") or []:
                    ticker = market.get("ticker")
                    if ticker:
                        by_ticker.setdefault(str(ticker), market)
                cursor = page.get("cursor") or None
                if not cursor:
                    break
        return list(by_ticker.values())

    def orderbook(self, market_ticker: str) -> "dict[str, Any]":
        """One market's current book: {'yes': [[price, count], ...], 'no': [...]}.

        Returns the envelope's ``orderbook`` value, falling back to the whole
        response when that key is absent — Kalshi renamed its trade fields
        under us once already (D-051), so an envelope rename is the same class
        of change and should degrade to "try the payload itself" rather than
        to silence.

        The 2026-08-05 run recorded book_rows=0 across all 347 markets with NO
        diagnostic, because ``.get("orderbook") or {}`` collapsed an
        unrecognised envelope to an empty dict before the normalizer could
        report it. Whatever this returns, the shape is now logged once.
        """
        payload = self._get(f"/markets/{market_ticker}/orderbook")
        book = _first_present(payload, _ORDERBOOK_KEYS) if isinstance(payload, dict) else None
        if book:
            return book
        _note_envelope(payload, "orderbook")
        # No 'orderbook' key: the response may BE the book under a new shape.
        if isinstance(payload, dict) and any(
            k in payload
            for k in ("yes", "no", "yes_dollars", "no_dollars", "yes_levels", "no_levels", "levels")
        ):
            return payload
        return {}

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
