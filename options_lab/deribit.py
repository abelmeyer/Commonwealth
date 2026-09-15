"""Read-only client for Deribit's PUBLIC API v2 (SPEC §13/§14 Phase 8).

Stdlib-only (urllib), mirroring ``cornucopia/kalshi/client.py``'s shape: the
transport is injectable (``fetch(url, timeout) -> dict``) so every consumer is
unit-testable with canned payloads and no network.

Endpoint choice — two calls per currency, never one call per instrument.
``get_instruments`` returns the authoritative contract definitions (numeric
``strike``, ``expiration_timestamp`` in epoch ms, ``option_type``) for every
option in a currency. Parsing those out of Deribit's ``instrument_name``
string ("BTC-8JAN27-100000-C") instead would be exactly the kind of
format-parsing fragility this project avoids elsewhere (two-timestamp rule,
pandera schemas) — so ``options_lab/quotes.py`` never does it.
``get_book_summary_by_currency`` returns bid/ask/mark_iv/underlying_price for
EVERY instrument of a currency in one call, which is what keeps a full BTC+ETH
refit at four requests total (2 currencies x 2 endpoints) rather than one
request per instrument (Deribit lists well over a thousand live option
instruments per currency at any time). The two responses are joined by
``instrument_name`` in ``quotes.py``.

Only these two GET methods exist on this client — no ``get_order_book``
(per-instrument bid/ask IV, which would cost one request per strike and is not
needed here), no ``buy``/``sell``/``private/*`` path, and no way to pass
authentication. The module is structurally unable to place an order.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

log = logging.getLogger("options_lab.deribit")

# fetch(url, timeout) -> parsed JSON. Swap in tests.
Fetch = Callable[[str, float], Any]


def http_fetch(url: str, timeout: float) -> Any:  # pragma: no cover - network
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def is_retryable(exc: BaseException) -> bool:
    """True for 429/5xx — the venue asking to slow down, or a transient server
    fault — never for 400: a malformed request will not succeed by repeating
    it, so retrying one would just burn the retry budget masking a real bug.
    """
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code == 429 or 500 <= code < 600
    text = str(exc)
    return "429" in text or "Too Many Requests" in text


class DeribitError(RuntimeError):
    """The transport succeeded but the JSON-RPC envelope was not a usable result."""


# Distinct response envelopes already reported, so a run over many methods logs
# an unrecognised shape once rather than once per instrument.
_seen_envelopes: "set[str]" = set()


def _note_envelope(payload: Any, method: str) -> None:
    keys = sorted(payload) if isinstance(payload, dict) else type(payload).__name__
    signature = f"{method}:{keys}"
    if signature in _seen_envelopes or len(_seen_envelopes) >= 8:
        return
    _seen_envelopes.add(signature)
    log.warning(
        "Deribit %s: unrecognised response envelope: keys=%s sample=%s",
        method, keys, repr(payload)[:300],
    )


class DeribitClient:
    """GET-only wrapper for Deribit's public v2 API.

    Only ``get_instruments`` and ``get_book_summary_by_currency`` are exposed;
    there is no method on this class capable of writing anything to Deribit.
    """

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
        # Injectable so tests assert on pacing/backoff without spending the time.
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic
        self._last_request_at: Optional[float] = None

    def _pace(self) -> None:
        """Hold the floor between requests, measured from the end of the
        previous one — the honest reading of "requests per second" for a
        serial caller regardless of how long each request took.
        """
        if self.min_request_interval <= 0 or self._last_request_at is None:
            return
        waited = self._monotonic() - self._last_request_at
        remaining = self.min_request_interval - waited
        if remaining > 0:
            self._sleep(remaining)

    def _get(self, method: str, **params: Any) -> Any:
        query = {k: v for k, v in params.items() if v is not None}
        url = f"{self.api_base}{method}"
        if query:
            url += "?" + urllib.parse.urlencode(query)

        attempt = 0
        while True:
            self._pace()
            try:
                payload = self._fetch(url, self.timeout)
                self._last_request_at = self._monotonic()
            except Exception as exc:  # noqa: BLE001 - classified immediately
                self._last_request_at = self._monotonic()
                if attempt >= self.max_retries or not is_retryable(exc):
                    # Not a backoff-able error, or the budget is spent: let it
                    # out. A rate-limited call must never be indistinguishable
                    # from one that found nothing.
                    raise
                delay = self.retry_backoff_seconds * (2 ** attempt)
                log.warning(
                    "Deribit %s: %s — backing off %.1fs (retry %d/%d)",
                    method, exc, delay, attempt + 1, self.max_retries,
                )
                self._sleep(delay)
                attempt += 1
                continue

            if not isinstance(payload, dict):
                _note_envelope(payload, method)
                raise DeribitError(f"{method}: response was not a JSON object")
            if "error" in payload:
                # Deribit answers malformed/rejected JSON-RPC calls with HTTP
                # 200 and the error inline rather than an HTTP error status.
                raise DeribitError(f"{method}: {payload['error']!r}")
            if "result" not in payload:
                _note_envelope(payload, method)
                raise DeribitError(f"{method}: response has no 'result'")
            return payload["result"]

    def get_instruments(
        self, currency: str, *, kind: str = "option", expired: bool = False
    ) -> "list[dict[str, Any]]":
        """Contract definitions for every option instrument of ``currency``."""
        result = self._get(
            "/api/v2/public/get_instruments",
            currency=currency, kind=kind, expired=str(expired).lower(),
        )
        if not isinstance(result, list):
            _note_envelope(result, "get_instruments")
            return []
        return result

    def get_book_summary_by_currency(
        self, currency: str, *, kind: str = "option"
    ) -> "list[dict[str, Any]]":
        """Bid/ask/mark_iv/underlying_price for every instrument of ``currency``."""
        result = self._get(
            "/api/v2/public/get_book_summary_by_currency",
            currency=currency, kind=kind,
        )
        if not isinstance(result, list):
            _note_envelope(result, "get_book_summary_by_currency")
            return []
        return result
