"""ArcticDB writer for recorded market data.

One ArcticDB library per channel; within a library each feed is the symbol
``"{venue}.{symbol}"``. Rows are indexed on ``known_ts`` — the honest clock a
point-in-time read must respect — with ``event_ts`` retained as a column so no
information is lost.

``arcticdb`` is imported lazily inside the constructor so the pure recorder
modules (and their tests) import cleanly on a machine without it installed.
"""
from __future__ import annotations

import pandas as pd

from . import schemas as S

_LIBRARIES = tuple(S.SCHEMAS)  # one ArcticDB library per recorded channel


class ArcticWriter:
    """Append-only writer keyed by (channel -> library, feed -> arctic symbol)."""

    def __init__(self, arctic_uri: str, schemas=None) -> None:
        import arcticdb  # lazy: heavy native dep, only needed to actually record

        # The recorder's registry by default; a backfill passes its own
        # (``cornucopia.kalshi.backfill_schemas``, D-174) so its channels get
        # libraries and validation without joining the list of live feeds.
        self._schemas = S.SCHEMAS if schemas is None else schemas
        self._arctic = arcticdb.Arctic(arctic_uri)
        self._libs = {}
        for lib in tuple(self._schemas):
            if not self._arctic.has_library(lib):
                self._arctic.create_library(lib)
            self._libs[lib] = self._arctic[lib]

    @staticmethod
    def _arctic_symbol(venue: str, symbol: str) -> str:
        return f"{venue}.{symbol}"

    def write(self, channel: str, df: pd.DataFrame) -> int:
        """Append one validated batch. Returns the number of rows written.

        The batch is re-validated (defence in depth), indexed on ``known_ts``
        and sorted, then appended per feed. ArcticDB appends assume the new data
        is chronologically at/after existing data, which holds for a live feed.

        **``prune_previous_versions=True`` is load-bearing, not tidiness** (D-094).
        Every ArcticDB append creates a new version, and by default every earlier
        version is retained. The recorder flushes on a 5-second timer, so each
        symbol accumulates ~10,000 appends a day and the store grows with the
        square of that count rather than with the data. Measured on the live
        droplet: ``book_l2`` reached **2,063 B/row** against a ~34 B/row payload,
        and ``trades`` — a low-rate feed, so ~1.7 rows per append — reached
        **52,222 B/row**. 20.91 GB of disk held roughly 300 MB of market data.

        Reproduced locally at 290 rows/append, which is the observed book_l2
        shape:

            appends   retained   pruned
                100      73 B      54 B
                500      97 B      48 B
               2000     210 B      47 B

        Retained-version cost grows without bound in append count; pruned cost is
        flat. Compaction does NOT substitute for this — ``defragment_symbol_data``
        on the same store made it 9% *larger*, because it rewrites data without
        dropping versions and LMDB never returns pages to the filesystem.

        Nothing reads an older version: this is an append-only recorder and every
        consumer wants the newest state. The versions being dropped are pure
        bookkeeping about writes that already landed.
        """
        if df is None or df.empty:
            return 0
        if channel not in self._schemas:
            raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(self._schemas)}")
        df = self._schemas[channel].validate(df, lazy=True)
        lib = self._libs[channel]
        written = 0
        # A batch may mix feeds (multiple symbols); append each feed separately.
        for (venue, symbol), feed_df in df.groupby([S.VENUE, S.SYMBOL], sort=False):
            indexed = feed_df.set_index(S.KNOWN_TS, drop=False).sort_index()
            sym = self._arctic_symbol(str(venue), str(symbol))
            if lib.has_symbol(sym):
                lib.append(sym, indexed, validate_index=True,
                           prune_previous_versions=True)
            else:
                lib.write(sym, indexed, prune_previous_versions=True)
            written += len(indexed)
        return written
