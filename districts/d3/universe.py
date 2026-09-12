"""D3 PIT universe — which Kalshi markets existed, as of a moment we knew it.

Kalshi mints and retires contracts continuously and publishes no historical
membership table, so a *declared* universe is impossible and a naively
*current* one is a survivorship trap: asking the venue today which markets
exist under KXFED tells you about the ones that have not yet been retired.

This universe is therefore **observed**: a market is in the universe at
``asof`` if our own recording had seen a row for it by ``asof``. That is
point-in-time by construction — it cannot contain a market we had not yet
discovered, and it keeps markets that have since settled, which is precisely
what a backtest needs and what asking the live API would lose.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd
import yaml

from cornucopia.recorder import schemas as S

from ..protocol import Instrument

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "d3_universe.yaml"
VENUE = "kalshi"


def load_series(path: "Path | str" = DEFAULT_CONFIG_PATH) -> "List[str]":
    """The tracked series tickers from the versioned D3 universe file."""
    with open(path, "r") as fh:
        raw = yaml.safe_load(fh) or {}
    series = [str(s).strip() for s in (raw.get("series") or []) if str(s).strip()]
    if not series:
        raise ValueError(f"{path}: missing non-empty 'series'")
    return series


def series_of(market_ticker: str) -> str:
    """The series a market ticker belongs to (``KXFED-26SEP-T4.00`` → ``KXFED``).

    Kalshi's tickers are ``SERIES-EVENT-STRIKE``; the series is the first
    segment. Used to group the store's markets under the tracked series
    without a second API call.
    """
    return str(market_ticker).split("-", 1)[0]


class D3Universe:
    """Markets observed under the tracked series, asof-aware.

    ``store`` is any object with the recorder store's ``list_feeds(channel)``
    and the PIT loader's read path — in practice ``ArcticReader`` on the
    recorder node, or a ``MemoryStore`` in tests. Nothing here opens a
    network connection: the venue is not asked what exists, the tape is.
    """

    def __init__(
        self,
        loader: Any,
        series: "Optional[Sequence[str]]" = None,
        store: Any = None,
    ) -> None:
        self._loader = loader
        self._series = list(series) if series is not None else load_series()
        self._store = store if store is not None else getattr(loader, "_store", None)

    @classmethod
    def from_config(cls, loader: Any, path: "Path | str" = DEFAULT_CONFIG_PATH, **kwargs: Any) -> "D3Universe":
        return cls(loader, series=load_series(path), **kwargs)

    @property
    def series(self) -> "List[str]":
        return list(self._series)

    def markets(self) -> "List[str]":
        """Every market ticker the store holds under a tracked series."""
        seen: "Dict[str, None]" = {}
        for channel in (S.CHANNEL_KALSHI_BOOK, S.CHANNEL_KALSHI_TRADES, S.CHANNEL_KALSHI_RESOLUTIONS):
            for venue, symbol in self._list_feeds(channel):
                if venue.lower() != VENUE:
                    continue
                if series_of(symbol) in self._series:
                    seen.setdefault(symbol, None)
        return sorted(seen)

    def _list_feeds(self, channel: str) -> "List[tuple]":
        lister = getattr(self._store, "list_feeds", None)
        if not callable(lister):
            return []
        try:
            return list(lister(channel))
        except Exception:  # noqa: BLE001 - a channel the store has never seen is not an error
            return []

    def universe(self, asof: "pd.Timestamp") -> "List[Instrument]":
        """Markets we had seen a row for at ``asof`` — settled ones included.

        ``listed_ts`` is the first ``known_ts`` we recorded for the market (when
        *we* learned it existed, not when the venue created it — we cannot know
        the latter and will not pretend to). ``delisted_ts`` is the ``known_ts``
        of its resolution, when one has been recorded; a market that has
        resolved stays in the universe with that date set, which is how a
        backtest sees the contracts that ended.
        """
        asof = _utc(asof)
        window_start = pd.Timestamp("1970-01-01", tz="UTC")
        instruments: "List[Instrument]" = []
        for symbol in self.markets():
            first_seen = self._first_known(symbol, window_start, asof)
            if first_seen is None:
                continue  # nothing recorded at or before asof: not yet in the universe
            resolved = self._resolved_at(symbol, window_start, asof)
            instruments.append(
                Instrument(
                    symbol=symbol,
                    venue=VENUE,
                    listed_ts=first_seen,
                    delisted_ts=resolved,
                )
            )
        return instruments

    def _first_known(self, symbol: str, start: pd.Timestamp, asof: pd.Timestamp) -> "Optional[pd.Timestamp]":
        earliest: "Optional[pd.Timestamp]" = None
        for channel in (S.CHANNEL_KALSHI_BOOK, S.CHANNEL_KALSHI_TRADES):
            frame = self._loader.load(channel, VENUE, symbol, start, asof)
            if frame is None or frame.empty:
                continue
            first = frame[S.KNOWN_TS].min()
            if earliest is None or first < earliest:
                earliest = first
        return earliest

    def _resolved_at(self, symbol: str, start: pd.Timestamp, asof: pd.Timestamp) -> "Optional[pd.Timestamp]":
        frame = self._loader.load(S.CHANNEL_KALSHI_RESOLUTIONS, VENUE, symbol, start, asof)
        if frame is None or frame.empty:
            return None
        return frame[S.KNOWN_TS].max()


def _utc(ts: Any) -> pd.Timestamp:
    stamp = pd.Timestamp(ts)
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
