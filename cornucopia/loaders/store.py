"""Storage backends for the point-in-time loaders (SPEC §5, Track F).

The store contract is duck-typed and deliberately identical to the QC reader
contract (``cornucopia/qc/report.py``), so one implementation can serve both:

* ``read(channel, venue, symbol, start, end) -> DataFrame | None`` — rows whose
  ``known_ts`` falls in ``[start, end]`` (both bounds inclusive, matching
  ArcticDB ``date_range`` semantics); ``None`` if the feed has never been seen.
* ``list_feeds(channel) -> list[(venue, symbol)]`` — feeds with any stored data.

Two implementations:

* ``ArcticStore`` — the real thing, a thin wrapper over the QC
  ``ArcticReader`` (same library-per-channel layout, same ``"{venue}.{symbol}"``
  arctic symbol scheme written by ``recorder/storage.ArcticWriter``, rows
  indexed on ``known_ts``). ``arcticdb`` is imported lazily so this module —
  and everything that only needs ``MemoryStore`` — imports cleanly without the
  native dep (D-031: CI installs requirements-dev.txt only).
* ``MemoryStore`` — an in-memory stand-in with the same semantics, fed from
  ``tools/synth_market_data.py`` frames, so the loader and lookahead tests are
  deterministic and never depend on live recorded data.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pandas as pd

from ..recorder import schemas as S

FeedKey = Tuple[str, str, str]  # (channel, venue, symbol)


class MemoryStore:
    """In-memory store with ArcticDB read semantics, for tests and research.

    ``ingest`` validates every batch against the channel's pandera contract
    (same defence-in-depth as ``ArcticWriter.write``), splits it per feed, and
    keeps each feed indexed and sorted on ``known_ts``.
    """

    def __init__(self) -> None:
        self._feeds: Dict[FeedKey, pd.DataFrame] = {}

    def ingest(self, channel: str, df: pd.DataFrame) -> int:
        """Add one batch (may mix feeds). Returns the number of rows ingested."""
        if df is None or df.empty:
            return 0
        df = S.validate(channel, df)
        ingested = 0
        for (venue, symbol), feed_df in df.groupby([S.VENUE, S.SYMBOL], sort=False):
            indexed = feed_df.set_index(S.KNOWN_TS, drop=False).sort_index()
            key = (channel, str(venue), str(symbol))
            existing = self._feeds.get(key)
            if existing is not None:
                indexed = pd.concat([existing, indexed]).sort_index()
            self._feeds[key] = indexed
            ingested += len(feed_df)
        return ingested

    def list_feeds(self, channel: str) -> List[Tuple[str, str]]:
        return sorted(
            (venue, symbol) for (chan, venue, symbol) in self._feeds if chan == channel
        )

    def read(
        self,
        channel: str,
        venue: str,
        symbol: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> Optional[pd.DataFrame]:
        feed = self._feeds.get((channel, venue, symbol))
        if feed is None:
            return None
        mask = (feed.index >= start) & (feed.index <= end)
        return feed.loc[mask].copy()


class ArcticStore:
    """ArcticDB-backed store: the QC ``ArcticReader`` behind the store contract.

    Reuses the QC reader rather than reimplementing it so there is exactly one
    piece of code that knows how recorded data comes off disk (library layout,
    ``known_ts`` index, UTC restoration). ``arcticdb`` loads lazily inside the
    QC reader's constructor.
    """

    def __init__(self, arctic_uri: str) -> None:
        from ..qc.arctic_reader import ArcticReader  # lazy: pulls in arcticdb

        self._reader = ArcticReader(arctic_uri)

    def list_feeds(self, channel: str) -> List[Tuple[str, str]]:
        return self._reader.list_feeds(channel)

    def read(
        self,
        channel: str,
        venue: str,
        symbol: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> Optional[pd.DataFrame]:
        return self._reader.read_window(channel, venue, symbol, start, end)
