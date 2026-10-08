"""Perpetual funding-rate history for District 1 research (H1, RULES §4).

D-006's venue analysis already settled that Binance's and Bybit's perpetual
products are, for a New York/US-based operator, **research only, never a
trading venue** ("Data only, via a permitted-jurisdiction node. Never a
trading venue"). This module exists exactly for that research use: H1
(cross-sectional funding carry) needs funding-rate history across venues,
which Kraken spot (District 1's trading venue, ``kraken_source.py``) does not
carry at all -- funding only exists on a perpetual-futures product.

**Reachability is unverified.** This worker session runs in a sandboxed
container whose network policy denies every exchange host tried (Kraken,
Coinbase, Binance, Bybit, OKX, CoinGecko all refused at the gateway) -- see
``docs/data-sources-crypto.md``. D-032 separately already found Binance's own
API geo-blocks a US IP (HTTP 451), which is why Bybit is the default here
rather than Binance; but Bybit's reachability from the operator's actual home
node is **not independently confirmed by this track**. The integrator or the
operator should run one smoke call before scheduling anything against it.

Two-timestamp rule: funding is known at its own settlement instant -- the
Round 20 charter's own words, "funding at its settlement time" -- not a
separate publication lag, matching how ``cornucopia/kalshi/backfill.py``'s
``venue_clock`` treats other backfilled (rather than live-polled) history:
this is data pulled after the fact, on the venue's own clock, for a settlement
that was final the moment it happened.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, List, Optional

import pandas as pd

from . import schemas as S

log = logging.getLogger("districts.d1.funding_source")

Fetch = Callable[[str, float], "dict[str, Any]"]


def http_fetch(url: str, timeout: float) -> "dict[str, Any]":  # pragma: no cover - network
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "commonwealth-research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def is_rate_limited(exc: BaseException) -> bool:
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code == 429 or 500 <= code < 600
    text = str(exc)
    return "429" in text or "Too Many Requests" in text


class BybitAPIError(RuntimeError):
    """Bybit answered with a non-zero ``retCode``."""


class BybitFundingClient:
    """GET wrapper for Bybit's public linear-perpetual funding-rate history.

    ``GET /v5/market/funding/history`` (category=linear) is documented public,
    read-only, no key required. Stdlib ``urllib`` only, mirroring
    ``kraken_client.KrakenClient`` and ``cornucopia/kalshi/client.py``.
    """

    API_BASE = "https://api.bybit.com"
    #: Bybit's documented maximum page size for this endpoint.
    PAGE_LIMIT = 200

    def __init__(
        self,
        api_base: str = API_BASE,
        timeout: float = 10.0,
        fetch: Optional[Fetch] = None,
        *,
        min_request_interval: float = 0.2,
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
        url = f"{self.api_base}{path}?{urllib.parse.urlencode(query)}"
        attempt = 0
        while True:
            self._pace()
            try:
                payload = self._fetch(url, self.timeout)
                self._last_request_at = self._monotonic()
                ret_code = payload.get("retCode")
                if ret_code not in (0, "0", None):
                    raise BybitAPIError(f"retCode={ret_code} retMsg={payload.get('retMsg')}")
                return payload
            except Exception as exc:  # noqa: BLE001 - classified immediately
                self._last_request_at = self._monotonic()
                if attempt >= self.max_retries or not is_rate_limited(exc):
                    raise
                delay = self.retry_backoff_seconds * (2 ** attempt)
                log.warning(
                    "Bybit %s: %s -- backing off %.1fs (retry %d/%d)",
                    path, exc, delay, attempt + 1, self.max_retries,
                )
                self._sleep(delay)
                attempt += 1

    def funding_history(self, symbol: str, start_ms: int, end_ms: int) -> "List[dict[str, Any]]":
        """One page of funding settlements for ``symbol`` (linear perp).

        Bybit returns this page newest-first with no forward cursor, so
        callers page BACKWARD from ``end_ms`` (``funding_source.fetch_funding``).
        """
        payload = self._get(
            "/v5/market/funding/history",
            category="linear", symbol=symbol, startTime=start_ms, endTime=end_ms, limit=self.PAGE_LIMIT,
        )
        result = payload.get("result") or {}
        return list(result.get("list") or [])


#: Round-trip note for the geo-blocked alternative (D-032): Binance's
#: ``GET /fapi/v1/fundingRate`` is the equivalent public endpoint and would
#: slot into the same ``fetch_funding`` shape, but D-032 already measured
#: ``fapi.binance.com`` returning HTTP 451 from the operator's US home node,
#: so it is documented here rather than wired -- see docs/data-sources-crypto.md.
BINANCE_FUNDING_NOTE = (
    "Binance USD-M futures publishes GET /fapi/v1/fundingRate publicly, but "
    "D-032 measured fapi.binance.com returning HTTP 451 from the operator's "
    "US-based home node; not wired here for that reason."
)


def funding_to_frame(venue: str, symbol: str, rows: "List[dict[str, Any]]") -> pd.DataFrame:
    """Bybit's raw funding-history rows -> a schema-validated District 1 funding frame."""
    funding_schema = S.SCHEMAS[S.CHANNEL_D1_FUNDING]
    if not rows:
        return pd.DataFrame(columns=list(funding_schema.columns))
    records = []
    for row in rows:
        event_ts = pd.Timestamp(int(row["fundingRateTimestamp"]), unit="ms", tz="UTC")
        records.append(
            {
                S.VENUE: venue,
                S.SYMBOL: symbol,
                S.EVENT_TS: event_ts,
                # Known at settlement -- see module docstring.
                S.KNOWN_TS: event_ts,
                S.EVENT_TS_IMPUTED: False,
                "funding_rate": float(row["fundingRate"]),
                "mark_price": None,
                "next_funding_ts": None,
            }
        )
    df = pd.DataFrame.from_records(records)
    return S.validate(S.CHANNEL_D1_FUNDING, df)


def fetch_funding(
    client: BybitFundingClient,
    venue: str,
    symbol: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    progress: Optional[Any] = None,
) -> pd.DataFrame:
    """Every funding settlement for ``symbol`` with ``event_ts`` in ``[start, end]``.

    Paginated BACKWARD from ``end`` (Bybit's own ordering for this endpoint);
    resumable because a re-run over an overlapping window only ever produces
    the same settlement rows, which ``ResearchCache.write`` deduplicates on
    ``event_ts`` when merging into the cache.
    """
    start_ms, end_ms = int(start.timestamp() * 1000), int(end.timestamp() * 1000)
    frames: "List[pd.DataFrame]" = []
    cursor_end = end_ms
    oldest_seen: Optional[int] = None
    for page in range(2000):
        rows = client.funding_history(symbol, start_ms, cursor_end)
        if progress is not None:
            progress(f"  {symbol} funding: page {page + 1} end={cursor_end} rows={len(rows)}")
        if not rows:
            break
        frame = funding_to_frame(venue, symbol, rows)
        frames.append(frame)
        oldest_ms = min(int(r["fundingRateTimestamp"]) for r in rows)
        if oldest_ms == oldest_seen or oldest_ms <= start_ms:
            break
        oldest_seen = oldest_ms
        cursor_end = oldest_ms - 1
    funding_schema = S.SCHEMAS[S.CHANNEL_D1_FUNDING]
    if not frames:
        return pd.DataFrame(columns=list(funding_schema.columns))
    out = pd.concat(frames, ignore_index=True)
    out = out[(out[S.EVENT_TS] >= start) & (out[S.EVENT_TS] <= end)]
    out = out.drop_duplicates(subset=[S.EVENT_TS], keep="last")
    return out.sort_values(S.EVENT_TS, kind="stable").reset_index(drop=True)


__all__ = [
    "BINANCE_FUNDING_NOTE",
    "BybitAPIError",
    "BybitFundingClient",
    "fetch_funding",
    "funding_to_frame",
]
