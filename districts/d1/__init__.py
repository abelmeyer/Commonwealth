"""District 1 -- crypto perps (spot recording venue + research history).

This package is the Round 20 / D-196 addition: pre-recording historical data
for the venue District 1 already trades (Kraken spot, D-035/D-036) plus a
research-only perpetual funding-rate tap for H1 (RULES §4), landing in a
capped, resumable local cache -- never in the recorder's live tape
(``cornucopia/recorder/``) and never in Cloudflare R2 (D-194 §6: R2 holds only
tape we recorded ourselves, and this is all re-downloadable).

Public surface:

* ``ResearchCache`` -- the capped, resumable zstd-Parquet cache (cache.py).
* ``D1CacheStore`` -- reads the cache with the same holdout-clamp pattern
  ``cornucopia.loaders.pit.PITLoader`` uses for the recorder's tape
  (store.py): unclamped for research, ``for_tribute(...)`` for a registered
  tribute.
* ``schemas`` -- the pandera contract; ``trades``/``funding`` are the SAME
  schema objects as ``cornucopia.recorder.schemas`` (shared, not duplicated),
  ``d1_spot_bars_1m`` is new.
* ``kraken_client`` / ``kraken_source`` -- Kraken spot OHLC + Trades, GET-only,
  read-only, paginated with backoff (D-036 is the recording/trading venue).
* ``funding_source`` -- Bybit perpetual funding-rate history, research-only
  (D-006); reachability from the home node is UNVERIFIED by this track, see
  ``docs/data-sources-crypto.md``.
* ``lse_client`` / ``lse_source`` -- London Strategic Edge 1-second candles
  (and, optionally, the raw tick tape) for crypto, via the ``lse-data`` SDK,
  chunked by day, resumable (Round 20 charter, W20; D-134, D-191, D-209). Not
  attributed to any venue (LSE's crypto tape carries no venue field, D-134) --
  see ``tools/lse_venue_check.py`` for the check that decides whether it is
  usable as a stand-in for Kraken.
* ``loader`` -- the CLI that ties a source to the cache
  (``python -m districts.d1.loader --help``).

Nothing here holds a trading credential, arms a live flag, or writes to
``cornucopia/`` or the recorder's registry.
"""
from .cache import CacheCapExceeded, DEFAULT_CACHE_ROOT, ResearchCache
from .store import D1CacheStore

__all__ = ["CacheCapExceeded", "D1CacheStore", "DEFAULT_CACHE_ROOT", "ResearchCache"]
