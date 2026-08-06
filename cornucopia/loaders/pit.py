"""Point-in-time loads keyed on ``known_ts`` (SPEC §5, Track F).

``PITLoader`` is the only sanctioned way research code reads recorded market
data. It enforces, on every load:

* **Window discipline** — returned rows satisfy ``start <= known_ts <= end``,
  re-filtered here even though the store already windows, because the loader
  trusts nothing upstream of it.
* **Schema contract** — every frame is re-validated against the channel's
  pandera schema (audit #4's contract, defence in depth).
* **The two-timestamp guard** — a row with ``known_ts < event_ts`` claims we
  knew an event before it happened. That is a recorder bug or corrupted data,
  and exactly what ``tools/synth_market_data.py --planted-leak`` plants so the
  lookahead suite can prove this guard works. Default is to refuse to serve
  such data (``on_leak="raise"``); ``leak_tolerance`` exists for documented
  venue clock skew, not for making failures quiet.

Windows are ``known_ts`` intervals and bounds must be tz-aware UTC — a naive
timestamp is ambiguous, and ambiguity about *when we knew something* is the
one thing this project cannot afford.
"""
from __future__ import annotations

import warnings
from typing import Any

import pandas as pd

from ..recorder import schemas as S

_ON_LEAK_MODES = ("raise", "warn", "ignore")


class PITViolation(ValueError):
    """Recorded data violates the two-timestamp rule (known_ts < event_ts)."""


def find_leaks(df: pd.DataFrame, tolerance: pd.Timedelta = pd.Timedelta(0)) -> pd.DataFrame:
    """Rows claiming to be known before they happened, beyond ``tolerance``.

    ``tolerance`` allows for documented venue clock skew (event clocks slightly
    ahead of our receipt clock); the default of zero is the honest baseline.
    """
    mask = df[S.KNOWN_TS] < (df[S.EVENT_TS] - tolerance)
    return df.loc[mask]


def _require_utc(name: str, ts: Any) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        raise ValueError(
            f"{name} must be tz-aware (UTC): a naive timestamp is ambiguous about "
            f"when we knew something, got {ts!r}"
        )
    return ts.tz_convert("UTC")


class PITLoader:
    """Windowed, ``known_ts``-keyed loads per channel over a store backend.

    ``store`` follows the contract in store.py (``MemoryStore``/``ArcticStore``).
    """

    def __init__(
        self,
        store: Any,
        *,
        on_leak: str = "raise",
        leak_tolerance: pd.Timedelta = pd.Timedelta(0),
    ) -> None:
        if on_leak not in _ON_LEAK_MODES:
            raise ValueError(f"on_leak must be one of {_ON_LEAK_MODES}, got {on_leak!r}")
        self._store = store
        self._on_leak = on_leak
        self._leak_tolerance = leak_tolerance

    def load(
        self,
        channel: str,
        venue: str,
        symbol: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.DataFrame:
        """Rows for one feed with ``start <= known_ts <= end``, sorted on ``known_ts``.

        Returns an empty frame (correct columns) for a feed or window with no
        data — absence of data is a QC finding, not a load error.
        """
        if channel not in S.SCHEMAS:
            raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(S.SCHEMAS)}")
        start = _require_utc("start", start)
        end = _require_utc("end", end)
        if end < start:
            raise ValueError(f"end {end} precedes start {start}")

        raw = self._store.read(channel, venue, symbol, start, end)
        if raw is None or raw.empty:
            return pd.DataFrame(columns=list(S.SCHEMAS[channel].columns))

        df = S.validate(channel, raw.reset_index(drop=True))
        df = df[(df[S.KNOWN_TS] >= start) & (df[S.KNOWN_TS] <= end)]
        df = df.sort_values(S.KNOWN_TS, kind="stable").reset_index(drop=True)

        leaks = find_leaks(df, self._leak_tolerance)
        if not leaks.empty:
            msg = (
                f"{len(leaks)} row(s) of {channel} {venue}.{symbol} violate the "
                f"two-timestamp rule (known_ts < event_ts): first offender "
                f"event_ts={leaks[S.EVENT_TS].iloc[0]} known_ts={leaks[S.KNOWN_TS].iloc[0]}"
            )
            if self._on_leak == "raise":
                raise PITViolation(msg)
            if self._on_leak == "warn":
                warnings.warn(msg, stacklevel=2)
        return df

    # SPEC §5 / Track F public signatures — one wrapper per recorded channel.
    def load_book(self, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        return self.load(S.CHANNEL_BOOK, venue, symbol, start, end)

    def load_trades(self, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        return self.load(S.CHANNEL_TRADES, venue, symbol, start, end)

    def load_funding(self, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        return self.load(S.CHANNEL_FUNDING, venue, symbol, start, end)

    def load_open_interest(self, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        return self.load(S.CHANNEL_OPEN_INTEREST, venue, symbol, start, end)
