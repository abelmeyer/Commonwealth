"""The D-007 seam: where a real survivorship-free equity data source plugs in.

D-007 (DECISIONS.md, OPEN) — the survivorship-free daily equity data source —
is deferred (D-063): the analysis is done (docs/D-007-equity-data-analysis.md
recommends EODHD, ~$22/mo, inside the pre-registered $0-30/mo budget) but no
vendor account exists yet, and this worker session has no network access or
budget authority to open one. D-063's own trigger clause fires the moment a
D2 task is scheduled — which this track is — so **the PR body for this track
flags D-007 for the integrator to re-raise with the user**; a worker cannot
write that decision itself (docs/parallel-tracks.md rule 2).

Per the Track charter: "work against a fixture and make the seam for a real
source explicit." ``EquityDataSource`` is that seam — the one interface
``districts.d2.district.D2District`` depends on. Swapping ``
FixtureEquityDataSource`` below for a real EODHD-backed implementation is a
one-file change; nothing in ``district.py``, ``universe.py`` or ``bars``
consumers needs to know the difference.
"""
from __future__ import annotations

import hashlib
from typing import Iterable, List, Protocol, Sequence

import pandas as pd

from cornucopia.loaders import Listing

from . import schemas as S
from .calendar import NYSECalendar

#: GUESS — vendor publication lag after the closing bell before a daily bar is
#: actually available to pull. Real vendors publish EOD data anywhere from
#: same-evening to next-morning; replace with a measured value once a real
#: ``EquityDataSource`` (D-007) exists. Conservative (next-morning) on purpose
#: per RULES §3's "conservative-only drift without an amendment" doctrine.
PUBLICATION_LAG = pd.Timedelta(hours=17)  # 4pm ET close -> ~9am ET next day


class EquityDataSource(Protocol):
    """What a District 2 data source must provide. The D-007 seam."""

    def listings(self) -> Iterable[Listing]:
        """Membership intervals (venue, symbol, listed_ts, delisted_ts) —
        fed to ``cornucopia.loaders.PITUniverse`` for survivorship-safe
        ``universe(asof)``."""
        ...

    def daily_bars(
        self, symbols: Sequence[str], start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.DataFrame:
        """OHLCV bars for ``symbols`` with ``event_ts`` in ``[start, end]``,
        validated against ``districts.d2.schemas.D2_BARS_SCHEMA``."""
        ...


def _deterministic_walk(symbol: str, n: int, *, start_price: float = 50.0) -> "list[float]":
    """Reproducible pseudo-random daily returns, seeded from the symbol name.

    Not a market model — a stand-in so ``FixtureEquityDataSource`` produces
    the same bars on every run (no ``random`` module, no external seed state)
    without depending on numpy's RNG machinery for a fixture this small.
    """
    seed = int(hashlib.sha256(symbol.encode("utf-8")).hexdigest(), 16)
    prices = [start_price]
    for i in range(n - 1):
        # LCG-style deterministic "noise" in [-1, 1), scaled to a ~1.5%/day move.
        seed = (seed * 6364136223846793005 + 1442695040888963407) % (2**64)
        noise = (seed / 2**64) * 2.0 - 1.0
        prices.append(max(0.5, prices[-1] * (1.0 + noise * 0.015)))
    return prices


class FixtureEquityDataSource:
    """Deterministic synthetic ``EquityDataSource`` — the D-007 placeholder.

    Takes an explicit list of ``Listing``s (see ``config/d2_universe.yaml``
    via ``districts.d2.universe.load_config``) and generates OHLCV bars over
    each listing's own active window intersected with the requested range —
    a delisted name gets bars only up to its ``delisted_ts``, never after,
    matching what a real vendor would (and must, per SPEC §5 audit #3) do.
    """

    def __init__(self, listings: Sequence[Listing], calendar: "NYSECalendar | None" = None):
        self._listings = list(listings)
        self._calendar = calendar or NYSECalendar()

    def listings(self) -> List[Listing]:
        return list(self._listings)

    def daily_bars(
        self, symbols: Sequence[str], start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.DataFrame:
        start = pd.Timestamp(start)
        end = pd.Timestamp(end)
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start/end must be tz-aware (UTC)")
        symbol_set = set(symbols)
        rows = []
        for listing in self._listings:
            if listing.symbol not in symbol_set:
                continue
            # calendar.sessions() works at day granularity (SPEC: a session is
            # a whole trading day) so this is a superset covering every
            # candidate day; the per-bar checks below apply the EXACT
            # sub-day boundary from listed_ts/delisted_ts (Listing.active_at
            # semantics: listed_ts inclusive, delisted_ts exclusive), so a
            # delisting timestamped at that day's close correctly drops that
            # day's own bar rather than including a day the name was already
            # off the tape.
            window_start = max(start, listing.listed_ts)
            window_end = min(end, listing.delisted_ts) if listing.delisted_ts is not None else end
            if window_end < window_start:
                continue
            sessions = self._calendar.sessions(window_start, window_end)
            if not sessions:
                continue
            prices = _deterministic_walk(listing.symbol, len(sessions))
            for session, close_px in zip(sessions, prices):
                event_ts = self._calendar.session_close_utc(session)
                if not (start <= event_ts <= end):
                    continue
                if event_ts < listing.listed_ts:
                    continue
                if listing.delisted_ts is not None and event_ts >= listing.delisted_ts:
                    continue
                open_px = close_px * 0.997
                high_px = max(open_px, close_px) * 1.004
                low_px = min(open_px, close_px) * 0.996
                rows.append(
                    {
                        S.SYMBOL: listing.symbol,
                        S.VENUE: listing.venue,
                        S.EVENT_TS: event_ts,
                        S.KNOWN_TS: event_ts + PUBLICATION_LAG,
                        S.OPEN: open_px,
                        S.HIGH: high_px,
                        S.LOW: low_px,
                        S.CLOSE: close_px,
                        S.VOLUME: 1_000_000.0,
                    }
                )
        if not rows:
            return pd.DataFrame(columns=list(S.D2_BARS_SCHEMA.columns))
        df = pd.DataFrame(rows).sort_values([S.SYMBOL, S.EVENT_TS]).reset_index(drop=True)
        return S.validate(S.CHANNEL_D2_BARS, df)
