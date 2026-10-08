"""Storage backends for the point-in-time loaders (SPEC §5, Track F).

The store contract is duck-typed and deliberately identical to the QC reader
contract (``cornucopia/qc/report.py``), so one implementation can serve both:

* ``read(channel, venue, symbol, start, end) -> DataFrame | None`` — rows whose
  ``known_ts`` falls in ``[start, end]`` (both bounds inclusive, matching
  ArcticDB ``date_range`` semantics); ``None`` if the feed has never been seen.
* ``list_feeds(channel) -> list[(venue, symbol)]`` — feeds with any stored data.

Three implementations:

* ``TapeStore`` — the store of record since D-193: the write-once Parquet tape
  (tape/v1 layout) through ``cornucopia.tape.reader.TapeReader``, which the QC
  audit and the Capitol read too. Point-in-time is enforced exactly as before,
  because none of it ever lived in the store: ``PITLoader`` checks the holdout
  boundary before the store is touched, then re-filters, re-validates and
  refuses ``known_ts < event_ts`` on the way out.

* ``ArcticStore`` — the real thing, a thin wrapper over the QC
  ``ArcticReader`` (same library-per-channel layout, same ``"{venue}.{symbol}"``
  arctic symbol scheme written by ``recorder/storage.ArcticWriter``, rows
  indexed on ``known_ts``). ``arcticdb`` is imported lazily so this module —
  and everything that only needs ``MemoryStore`` — imports cleanly without the
  native dep (D-031: CI installs requirements-dev.txt only).
* ``MemoryStore`` — an in-memory stand-in with the same semantics, fed from
  ``tools/synth_market_data.py`` frames, so the loader and lookahead tests are
  deterministic and never depend on live recorded data.

**Which schema registry validates a batch is a parameter, not a constant.**
``cornucopia.recorder.schemas.SCHEMAS`` is the D1/D3 *recorder's* channel
contract: everything in it is a feed the recorder writes continuously, and
several systems read it as exactly that list — ``recorder/storage.py`` creates
one ArcticDB library per entry, ``qc/config.py`` assigns every entry an offline
tolerance, and the nightly audit in ``qc/report.py`` iterates it looking for
feeds that have gone quiet. A District 2 daily bar is none of those things: it
is pulled from CRSP on demand, not streamed, so registering it there would make
the nightly audit report an equities feed as permanently silent and the
Capitol's Data page show a dead recorder channel. Both would be false.

So D2 keeps its own registry (``districts.d2.schemas.SCHEMAS``, the pattern
``cornucopia.edgar.schemas`` established) and passes it in. The column names
are shared — ``event_ts``, ``known_ts``, ``symbol``, ``venue`` — so the
two-timestamp guard and the holdout check work over either registry unchanged.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

import pandas as pd

from ..recorder import schemas as S

FeedKey = Tuple[str, str, str]  # (channel, venue, symbol)


def validate_against(schemas, channel: str, df):
    """``schemas[channel].validate(df)``, with a message naming the registry's own channels.

    The one line every registry's ``validate()`` duplicates
    (:mod:`cornucopia.recorder.schemas`, :mod:`cornucopia.edgar.schemas`,
    :mod:`districts.d2.schemas`), lifted so callers that take a registry as a
    parameter do not have to pick one of them at import time.
    """
    if channel not in schemas:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(schemas)}")
    return schemas[channel].validate(df, lazy=True)


class MemoryStore:
    """In-memory store with ArcticDB read semantics, for tests and research.

    ``ingest`` validates every batch against the channel's pandera contract
    (same defence-in-depth as ``ArcticWriter.write``), splits it per feed, and
    keeps each feed indexed and sorted on ``known_ts``.
    """

    def __init__(self, schemas: Optional[Mapping[str, Any]] = None) -> None:
        self._feeds: Dict[FeedKey, pd.DataFrame] = {}
        #: Defaults to the recorder's channel contract; pass another registry
        #: (``districts.d2.schemas.SCHEMAS``) to hold a non-recorded channel.
        self._schemas = S.SCHEMAS if schemas is None else schemas

    def ingest(self, channel: str, df: pd.DataFrame) -> int:
        """Add one batch (may mix feeds). Returns the number of rows ingested."""
        if df is None or df.empty:
            return 0
        df = validate_against(self._schemas, channel, df)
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


class TapeStore:
    """The tape/v1 layout behind the store contract (D-193).

    Same shape as ``ArcticStore``: a thin wrapper over the reader the QC audit
    uses, so there is one piece of code that knows how the tape comes off disk.
    Opening it creates nothing; a missing root is refused, never made.
    """

    def __init__(self, root: Any) -> None:
        from pathlib import Path

        from ..tape.reader import TapeReader  # lazy: pulls in pyarrow

        root = Path(root)
        if not root.is_dir():
            raise FileNotFoundError(f"no tape at {root}")
        self._reader = TapeReader(root)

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
