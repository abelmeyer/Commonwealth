"""Thin retry/backoff wrapper around the ``lse-data`` SDK client (London
Strategic Edge), read-only, GET-only history calls (Round 20 charter, W20;
D-134, D-191, docs/lse-site-map-2026-09-07.md).

Mirrors ``districts.d1.kraken_client.KrakenClient``: an injectable transport
so every consumer is unit-testable against a fake with no network and no
``lse-data`` install. The one difference from Kraken/Bybit's stdlib-``urllib``
clients is that LSE is reached through the vendor's own SDK (``lse-data`` on
PyPI, imported as ``lse``), per ``tools/lse_probe.py`` -- so what is wrapped
here is an SDK client object, not a URL.

``lse`` is imported lazily, inside :meth:`LSEClient._raw_client`, the same
D-088 pattern (``gamemaker/family_wise.py``'s lazy ``arch`` import, D-192's
lazy ``pyarrow``/``boto3``): it is in neither requirements-core.txt nor
requirements-dev.txt, so CI's default ``tests`` job never installs it, and
every test in this package passes a fake ``raw`` client and never triggers
the import.

The vendor's site is blocked from this container (docs/lse-site-map's own
"How this was checked" section), so the SDK's exact ``candles()``/
``history()`` call shape below is read off the site map and the 0.14.0
README as seen from PyPI, not exercised live -- see ``lse_source.py``'s
module docstring for what that leaves unverified and how the proposed smoke
test (this worker's final report, not a change on this branch) resolves it.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Callable, Optional

log = logging.getLogger("districts.d1.lse")

#: The only env var this module will ever read a key from -- never ``.env``,
#: never printed, never logged (worker charter, W20). The same name
#: ``tools/lse_probe.py``'s ``_load_key()`` checks first.
API_KEY_ENV = "LSE_API_KEY"


class LSEAPIError(RuntimeError):
    """The SDK raised something that is not a rate limit / transient failure."""


class LSERateLimited(RuntimeError):
    """A 429 or 5xx from the vendor -- slow down, not "no"."""


class LSEKeyMissing(RuntimeError):
    """``LSE_API_KEY`` is not set in the environment."""


def api_key_from_env() -> str:
    """The LSE key, read from ``LSE_API_KEY`` only.

    Never reads ``.env`` (this branch's charter forbids it -- the key lives
    only in the home node's ``.env``; export it into the environment before
    running this loader) and never logs the value.
    """
    key = os.environ.get(API_KEY_ENV)
    if not key:
        raise LSEKeyMissing(
            f"{API_KEY_ENV} is not set. Export it from the home node's .env before "
            "running this loader -- this module never reads .env itself."
        )
    return key


def is_rate_limited(exc: BaseException) -> bool:
    """True for "slow down", per the same status-code convention
    ``kraken_client.is_rate_limited`` / ``funding_source.is_rate_limited`` use.
    ``tools/lse_probe.py`` reads a raised ``LSEError``'s ``.status``; the SDK's
    HTTP-transport errors (``urllib``-style) carry ``.code`` instead, so both
    attribute names are checked.
    """
    status = getattr(exc, "status", None)
    if status is None:
        status = getattr(exc, "code", None)
    if isinstance(status, int):
        return status == 429 or 500 <= status < 600
    return False


class LSEClient:
    """Retry/backoff/pacing wrapper over one ``lse.LSE`` SDK instance.

    ``raw`` is injectable -- a test fake exposing ``.candles()`` /
    ``.history()`` -- so every caller in this package is unit-testable with
    no network and no ``lse-data`` install. Left unset, the real SDK client
    is constructed lazily on first use, from :func:`api_key_from_env`.
    """

    def __init__(
        self,
        raw: Optional[Any] = None,
        *,
        api_key: Optional[str] = None,
        timeout: float = 30.0,
        min_request_interval: float = 0.5,
        max_retries: int = 5,
        retry_backoff_seconds: float = 2.0,
        sleep: Optional[Callable[[float], None]] = None,
        monotonic: Optional[Callable[[], float]] = None,
    ) -> None:
        self._raw = raw
        self._api_key = api_key
        self.timeout = timeout
        self.min_request_interval = max(0.0, float(min_request_interval))
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        # Injectable so tests assert on pacing/backoff without spending real time.
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic
        self._last_request_at: Optional[float] = None

    def _raw_client(self) -> Any:
        if self._raw is None:
            # Resolve the key BEFORE importing the SDK: a missing key should
            # fail as LSEKeyMissing even where ``lse-data`` happens not to be
            # installed at all (every CI job, per the D-088 pattern below).
            key = self._api_key or api_key_from_env()
            from lse import LSE  # type: ignore  # lazy: not installed in CI (D-088 pattern)

            self._raw = LSE(api_key=key)
        return self._raw

    def _pace(self) -> None:
        if self.min_request_interval <= 0 or self._last_request_at is None:
            return
        waited = self._monotonic() - self._last_request_at
        remaining = self.min_request_interval - waited
        if remaining > 0:
            self._sleep(remaining)

    def _redacted(self, exc: Exception) -> str:
        """``exc`` as text with the key masked: an SDK error may quote its request URL."""
        text = str(exc)
        for key in (self._api_key, os.environ.get(API_KEY_ENV)):
            if key:
                text = text.replace(key, "***")
        return text

    def _call(self, fn: Callable[[], Any]) -> Any:
        attempt = 0
        while True:
            self._pace()
            try:
                result = fn()
                self._last_request_at = self._monotonic()
                return result
            except Exception as exc:  # noqa: BLE001 - classified immediately
                self._last_request_at = self._monotonic()
                if attempt >= self.max_retries or not is_rate_limited(exc):
                    raise
                delay = self.retry_backoff_seconds * (2 ** attempt)
                log.warning(
                    "LSE call failed: %s -- backing off %.1fs (retry %d/%d)",
                    self._redacted(exc), delay, attempt + 1, self.max_retries,
                )
                self._sleep(delay)
                attempt += 1

    def candles(self, symbol: str, resolution: str, start: str, end: str) -> Any:
        """One page of candles for ``symbol`` at ``resolution`` in ``[start, end]``.

        ASSUMED call shape (site blocked; see ``lse_source.py``'s module
        docstring, unverified point 2): ``client.candles(symbol, resolution,
        start=..., end=...)``, ISO-8601 strings, returning a list of
        row-mappings -- the same shape every other catalog/candles call
        ``tools/lse_probe.py`` already exercises (``head()``'s own JSON dump).
        """
        raw = self._raw_client()
        return self._call(lambda: raw.candles(symbol, resolution, start=start, end=end))

    def history(self, symbol: str, start: str, end: str) -> Any:
        """The raw tick tape export for ``symbol`` (``client.history(symbol)``,
        docs/lse-site-map-2026-09-07.md line 37) -- optional, used only by
        :func:`districts.d1.lse_source.fetch_ticks`. Same ASSUMED
        ``start``/``end`` keyword contract as :meth:`candles`.
        """
        raw = self._raw_client()
        return self._call(lambda: raw.history(symbol, start=start, end=end))


__all__ = [
    "API_KEY_ENV",
    "LSEAPIError",
    "LSEClient",
    "LSEKeyMissing",
    "LSERateLimited",
    "api_key_from_env",
    "is_rate_limited",
]
