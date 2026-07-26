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

_LIBRARIES = (
    S.CHANNEL_BOOK,
    S.CHANNEL_TRADES,
    S.CHANNEL_FUNDING,
    S.CHANNEL_OPEN_INTEREST,
)


class ArcticWriter:
    """Append-only writer keyed by (channel -> library, feed -> arctic symbol)."""

    def __init__(self, arctic_uri: str) -> None:
        import arcticdb  # lazy: heavy native dep, only needed to actually record

        self._arctic = arcticdb.Arctic(arctic_uri)
        self._libs = {}
        for lib in _LIBRARIES:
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
        """
        if df is None or df.empty:
            return 0
        df = S.validate(channel, df)
        lib = self._libs[channel]
        written = 0
        # A batch may mix feeds (multiple symbols); append each feed separately.
        for (venue, symbol), feed_df in df.groupby([S.VENUE, S.SYMBOL], sort=False):
            indexed = feed_df.set_index(S.KNOWN_TS, drop=False).sort_index()
            sym = self._arctic_symbol(str(venue), str(symbol))
            if lib.has_symbol(sym):
                lib.append(sym, indexed, validate_index=True)
            else:
                lib.write(sym, indexed)
            written += len(indexed)
        return written
