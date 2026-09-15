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
import time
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


def is_rate_limited(exc: BaseException) -> bool:
    """True for a venue response that means "slow down", not "no".

    Checks the HTTP status where the exception carries one (``HTTPError``
    exposes ``.code``) and falls back to the rendered message, because the
    transport is injectable and a fake raises whatever it likes. 5xx is
    included: a retry is the right response to a server that is briefly
    unwell, and the caller still sees the error if the retries run out.
    """
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code == 429 or 500 <= code < 600
    text = str(exc)
    return "429" in text or "Too Many Requests" in text


class KalshiClient:
    """GET wrappers for the three endpoints the poller needs."""

    def __init__(
        self,
        api_base: str,
        timeout: float,
        fetch: Optional[Fetch] = None,
        *,
        min_request_interval: float = 0.0,
        max_retries: int = 0,
        retry_backoff_seconds: float = 1.0,
        sleep: Optional[Callable[[float], None]] = None,
        monotonic: Optional[Callable[[], float]] = None,
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.timeout = timeout
        self._fetch = fetch or http_fetch
        self.min_request_interval = max(0.0, float(min_request_interval))
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        # Injectable so the tests assert on pacing without spending the time.
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic
        self._last_request_at: Optional[float] = None

    def _pace(self) -> None:
        """Hold the floor between requests, so a big cycle does not burst.

        Measured from the END of the previous request, which is the honest
        reading of "requests per second" for a serial caller: the venue sees
        one request per ``min_request_interval`` regardless of how long each
        one took.
        """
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
                result = self._fetch(url, self.timeout)
                self._last_request_at = self._monotonic()
                return result
            except Exception as exc:  # noqa: BLE001 - classified immediately
                self._last_request_at = self._monotonic()
                if attempt >= self.max_retries or not is_rate_limited(exc):
                    # Not a backoff-able error, or the budget is spent: let it
                    # out. A rate-limited poll must never be indistinguishable
                    # from a poll that found nothing.
                    raise
                delay = self.retry_backoff_seconds * (2 ** attempt)
                log.warning(
                    "Kalshi %s: %s — backing off %.1fs (retry %d/%d)",
                    path, exc, delay, attempt + 1, self.max_retries,
                )
                self._sleep(delay)
                attempt += 1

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

    #: The status(es) asked for when looking for an ended market.
    #:
    #: `finalized` USED TO BE HERE and is not a valid value: the live API
    #: answers `status=finalized` with HTTP 400 (D-167). D-151 recorded the
    #: belief that "Kalshi uses the two words for the same state at different
    #: ages" — an assumption never checked against the venue, and the test
    #: fixture mocked it as valid, so CI stayed green over a call that has
    #: never once worked in production.
    #:
    #: `closed` is deliberately NOT here either, and for a sharper reason.
    #: A closed market has stopped trading but may not have paid out, so its
    #: `result` is still empty — and `normalize_resolutions` reads an empty
    #: result as **void**. Asking for `closed` would therefore file every
    #: market that merely stopped trading as refunded, which is a false
    #: outcome written into the one channel a D3 tribute is judged on. A
    #: settled market is the only market whose result is a fact.
    SETTLED_STATUSES: "tuple[str, ...]" = ("settled",)

    def settled_markets(
        self, series_ticker: str, min_close_ts: Optional[int] = None
    ) -> "list[dict[str, Any]]":
        """Markets under one series that have ENDED, merged by ticker.

        ``min_close_ts`` (epoch seconds) bounds the query to markets that
        closed since then — without it the set grows without limit and every
        two-minute cycle would re-page the whole history of the series.

        **A failure on one status does not discard another's results.** That
        is the actual defect behind D-167, and it is worth stating because
        the merge was written to be defensive and was not: one invalid status
        raised out of the middle of the loop, so the `settled` markets already
        collected were thrown away with it and every cycle reported
        ``resolutions=0``. Books and trades kept recording, so nothing looked
        broken — the one channel a D3 tribute is judged on was simply empty.

        Every status is therefore attempted independently and its failure
        recorded. If **all** of them fail the last error is re-raised, because
        an empty list would say "this series has settled nothing", which is a
        different and false claim (the honest-empty doctrine: absence of data
        and inability to read are never the same answer).
        """
        by_ticker: "dict[str, dict[str, Any]]" = {}
        failures: "list[tuple[str, Exception]]" = []
        for status in self.SETTLED_STATUSES:
            try:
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
            except Exception as exc:  # noqa: BLE001 - isolate one status
                failures.append((status, exc))
                log.warning(
                    "Kalshi %s: status=%s failed (%s); continuing with the other statuses",
                    series_ticker, status, exc,
                )
        if failures and len(failures) == len(self.SETTLED_STATUSES):
            raise failures[-1][1]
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

    def trades(
        self, market_ticker: str, min_ts: Optional[int] = None, max_ts: Optional[int] = None
    ) -> "list[dict[str, Any]]":
        """Trades for one market in [``min_ts``, ``max_ts``] (epoch seconds), all pages.

        The poller passes ``min_ts`` only (everything since the last cycle);
        the backfill bounds both ends so one settled market's whole tape is
        one bounded request rather than "everything since".
        """
        trades: "list[dict[str, Any]]" = []
        cursor: Optional[str] = None
        while True:
            page = self._get(
                "/markets/trades", ticker=market_ticker, min_ts=min_ts, max_ts=max_ts, cursor=cursor
            )
            trades.extend(page.get("trades") or [])
            cursor = page.get("cursor") or None
            if not cursor:
                return trades

    def candlesticks(
        self,
        series_ticker: str,
        market_ticker: str,
        start_ts: int,
        end_ts: int,
        period_minutes: int = 1,
    ) -> "list[dict[str, Any]]":
        """One market's OHLC history from the venue: bid, ask and price per bucket.

        ``GET /series/{series}/markets/{ticker}/candlesticks`` with
        ``period_interval`` in minutes (1, 60 or 1440). This is the endpoint
        that makes a *history* of the 15-minute markets available at all — the
        orderbook endpoint is a live snapshot with no past — and it carries the
        top of book per bucket, not depth (D-174 says what that does and does
        not license). The envelope key is ``candlesticks``; anything else is
        reported once and returned empty rather than guessed at.
        """
        payload = self._get(
            f"/series/{series_ticker}/markets/{market_ticker}/candlesticks",
            start_ts=start_ts,
            end_ts=end_ts,
            period_interval=period_minutes,
        )
        if isinstance(payload, dict):
            candles = payload.get("candlesticks")
            if isinstance(candles, list):
                return candles
        _note_envelope(payload, "candlesticks")
        return []
