"""ArcticDB implementation of the QC reader contract (see report.py).

Read-only counterpart of ``recorder/storage.ArcticWriter``: same
library-per-channel layout, same ``"{venue}.{symbol}"`` arctic symbol scheme,
rows indexed on ``known_ts``. ``arcticdb`` is imported lazily so the pure QC
logic and its tests never need the native dep.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import pandas as pd


def _restore_utc(df: pd.DataFrame) -> pd.DataFrame:
    """Re-attach UTC to datetime columns ArcticDB hands back tz-naive.

    The storage contract (schemas.py) writes every timestamp tz-aware UTC;
    ArcticDB normalizes to UTC nanoseconds internally but returns naive
    datetimes, so localizing back to UTC is lossless — and required, or every
    comparison against an aware window bound raises.
    """
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_datetime64_any_dtype(series) and getattr(series.dt, "tz", None) is None:
            df[col] = series.dt.tz_localize("UTC")
    if isinstance(df.index, pd.DatetimeIndex) and df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    return df


class ArcticReader:
    def __init__(self, arctic_uri: str) -> None:
        import arcticdb  # lazy: heavy native dep, only needed against real data

        self._arctic = arcticdb.Arctic(arctic_uri)

    def _lib(self, channel: str):
        if not self._arctic.has_library(channel):
            return None
        return self._arctic[channel]

    def _resolve(self, lib, venue: str, symbol: str) -> Optional[str]:
        """Stored arctic symbol for a feed, matched case-insensitively (D-076).

        The versioned universe writes the venue as ``kraken``; cryptofeed
        reports it as ``KRAKEN``, and the recorder stores what the venue says.
        Exact matching therefore made every expected D1 feed look MISSING while
        the same data was audited a second time as "observed-only" — the loudest
        alarm in the report, fired permanently, on data that was present. Worse
        than the noise: a genuinely dead feed would have produced an identical
        report, so the check was not checking anything.

        Resolving here rather than normalizing at write time is deliberate: it
        fixes data already on disk, needs no migration, and cannot be defeated
        by a venue that changes its capitalization later.
        """
        exact = f"{venue}.{symbol}"
        if lib.has_symbol(exact):
            return exact
        want = exact.lower()
        for candidate in lib.list_symbols():
            if candidate.lower() == want:
                return candidate
        return None

    def list_feeds(self, channel: str) -> List[Tuple[str, str]]:
        lib = self._lib(channel)
        if lib is None:
            return []
        feeds = []
        for arctic_symbol in lib.list_symbols():
            # ArcticWriter joins as f"{venue}.{symbol}"; venue names carry no dot.
            venue, _, symbol = arctic_symbol.partition(".")
            feeds.append((venue, symbol))
        return feeds

    def read_window(
        self,
        channel: str,
        venue: str,
        symbol: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> Optional[pd.DataFrame]:
        lib = self._lib(channel)
        if lib is None:
            return None
        arctic_symbol = self._resolve(lib, venue, symbol)
        if arctic_symbol is None:
            return None
        return _restore_utc(lib.read(arctic_symbol, date_range=(start, end)).data)

    def row_count(self, channel: str, venue: str, symbol: str) -> Optional[int]:
        """Total stored rows for a feed, WITHOUT reading them (D-075).

        Metadata only — ArcticDB keeps the row count in the symbol description,
        so this costs one small read regardless of how big the feed is. The
        audit uses it to decide whether a feed is worth slicing: chunking a
        700-row Kalshi market into 144 windowed reads is 144x the I/O for no
        memory benefit, and there are ~700 such markets.
        """
        lib = self._lib(channel)
        if lib is None:
            return None
        arctic_symbol = self._resolve(lib, venue, symbol)
        if arctic_symbol is None:
            return None
        try:
            return int(lib.get_description(arctic_symbol).row_count)
        except Exception:  # noqa: BLE001 - unknown size just means "assume large"
            return None

    def last_known_ts(self, channel: str, venue: str, symbol: str) -> Optional[pd.Timestamp]:
        lib = self._lib(channel)
        if lib is None:
            return None
        arctic_symbol = self._resolve(lib, venue, symbol)
        if arctic_symbol is None:
            return None
        tail = lib.tail(arctic_symbol, 1).data
        if tail is None or tail.empty:
            return None
        return _restore_utc(tail).index[-1]

    def first_known_ts(self, channel: str, venue: str, symbol: str) -> Optional[pd.Timestamp]:
        """The feed's first-ever row (D-103): what separates a real leading-edge
        gap (the feed existed and went silent) from a spurious one (the feed had
        not started yet). One-row read, same cost profile as ``last_known_ts``."""
        lib = self._lib(channel)
        if lib is None:
            return None
        arctic_symbol = self._resolve(lib, venue, symbol)
        if arctic_symbol is None:
            return None
        head = lib.head(arctic_symbol, 1).data
        if head is None or head.empty:
            return None
        return _restore_utc(head).index[0]
