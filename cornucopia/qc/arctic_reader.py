"""ArcticDB implementation of the QC reader contract (see report.py).

Read-only counterpart of ``recorder/storage.ArcticWriter``: same
library-per-channel layout, same ``"{venue}.{symbol}"`` arctic symbol scheme,
rows indexed on ``known_ts``. ``arcticdb`` is imported lazily so the pure QC
logic and its tests never need the native dep.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import pandas as pd


class ArcticReader:
    def __init__(self, arctic_uri: str) -> None:
        import arcticdb  # lazy: heavy native dep, only needed against real data

        self._arctic = arcticdb.Arctic(arctic_uri)

    def _lib(self, channel: str):
        if not self._arctic.has_library(channel):
            return None
        return self._arctic[channel]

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
        arctic_symbol = f"{venue}.{symbol}"
        if not lib.has_symbol(arctic_symbol):
            return None
        return lib.read(arctic_symbol, date_range=(start, end)).data

    def last_known_ts(self, channel: str, venue: str, symbol: str) -> Optional[pd.Timestamp]:
        lib = self._lib(channel)
        if lib is None:
            return None
        arctic_symbol = f"{venue}.{symbol}"
        if not lib.has_symbol(arctic_symbol):
            return None
        tail = lib.tail(arctic_symbol, 1).data
        if tail is None or tail.empty:
            return None
        return tail.index[-1]
