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

* **The holdout boundary** — when a loader is built ``for_tribute`` (or handed
  an explicit ``holdout=``), a window that ends past the tribute's forward
  boundary, or overlaps a locked interval, raises
  :class:`holdout.HoldoutReachError` *before the store is touched*. Until this
  landed, RULES §1's "never loaded" was convention plus downstream structural
  absence — the loader itself had no notion of a holdout and served
  holdout-dated rows to anyone who asked (red-team finding H2).

Windows are ``known_ts`` intervals and bounds must be tz-aware UTC — a naive
timestamp is ambiguous, and ambiguity about *when we knew something* is the
one thing this project cannot afford.

**On the unclamped constructor.** ``PITLoader(store)`` with no boundary still
exists and is still legitimate: QC, recorder health, gap scans and
pre-registration exploration all read data that belongs to no tribute, and a
guard that forced them to invent a boundary would teach people to invent
boundaries. The enforcement lives where a tribute is involved:
:meth:`PITLoader.for_tribute` is the only way to get a loader for registered
work, and it refuses to build one when the manifest carries no crystallized
snapshot. An unclamped loader is therefore a visible, named choice rather
than the silent default it used to be.
"""
from __future__ import annotations

import warnings
from typing import TYPE_CHECKING, Any, Mapping, Optional

import pandas as pd

from ..recorder import schemas as S
from .store import validate_against

if TYPE_CHECKING:  # pragma: no cover - typing only
    from holdout import HoldoutBoundary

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
        holdout: "Optional[HoldoutBoundary]" = None,
        schemas: "Optional[Mapping[str, Any]]" = None,
    ) -> None:
        if on_leak not in _ON_LEAK_MODES:
            raise ValueError(f"on_leak must be one of {_ON_LEAK_MODES}, got {on_leak!r}")
        self._store = store
        self._on_leak = on_leak
        self._leak_tolerance = leak_tolerance
        self._holdout = holdout
        # Which channels this loader will serve, and what validates them. The
        # recorder's contract is the default because every streamed channel
        # lives there; District 2's daily bars deliberately do not (see
        # store.py's docstring on why registering them there would make the
        # nightly audit report a permanently silent equities feed).
        self._schemas = S.SCHEMAS if schemas is None else schemas

    @classmethod
    def for_tribute(
        cls,
        store: Any,
        frontmatter: "Mapping[str, Any]",
        **kwargs: Any,
    ) -> "PITLoader":
        """A loader clamped to one registered tribute's crystallized holdout.

        The only sanctioned way to read data *for a tribute*. Raises
        :class:`holdout.HoldoutReachError` when the manifest carries no
        snapshot — an unregistered manifest has no boundary, and inventing one
        at read time is exactly the move RULES §1 forbids.
        """
        from holdout import boundary_from_manifest

        return cls(store, holdout=boundary_from_manifest(frontmatter), **kwargs)

    @property
    def holdout(self) -> "Optional[HoldoutBoundary]":
        """The boundary this loader enforces, or ``None`` if unclamped."""
        return self._holdout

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
        if channel not in self._schemas:
            raise KeyError(
                f"unknown channel {channel!r}; expected one of {sorted(self._schemas)}"
            )
        start = _require_utc("start", start)
        end = _require_utc("end", end)
        if end < start:
            raise ValueError(f"end {end} precedes start {start}")

        if self._holdout is not None:
            # Checked BEFORE the store read, deliberately: a refusal must not
            # depend on what the store happens to hold. If the guard only
            # fired when rows came back, an empty holdout window would train
            # people that the request was fine — and it would fire later, on
            # the day the data existed.
            self._holdout.check(start, end)

        raw = self._store.read(channel, venue, symbol, start, end)
        if raw is None or raw.empty:
            return pd.DataFrame(columns=list(self._schemas[channel].columns))

        df = validate_against(self._schemas, channel, raw.reset_index(drop=True))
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

    # D3 (Kalshi). Same guarantees as the D1 wrappers — the holdout is checked
    # before the store is touched and the two-timestamp rule is enforced on
    # the way out, which for resolutions is the difference between a backtest
    # and a time machine (D-151).
    def load_kalshi_book(self, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        return self.load(S.CHANNEL_KALSHI_BOOK, venue, symbol, start, end)

    def load_kalshi_trades(self, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        return self.load(S.CHANNEL_KALSHI_TRADES, venue, symbol, start, end)

    def load_kalshi_resolutions(self, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """How a market ended, readable no earlier than we polled it.

        The window is a ``known_ts`` window like every other load, so a
        strategy asking "what had resolved by time T" gets what we could have
        known at T — not what the venue had settled by then.
        """
        return self.load(S.CHANNEL_KALSHI_RESOLUTIONS, venue, symbol, start, end)
