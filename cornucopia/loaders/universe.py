"""Point-in-time universe membership (SPEC §5 audit #3, Track F).

``universe(asof)`` answers "which symbols were tradeable *as of that moment*",
on the ``known_ts`` clock. Getting this wrong produces the two classic biases:

* **Survivorship bias** — dropping names that have since delisted. A backtest
  over survivors only trades the winners by construction.
* **Listing lookahead** — including names before the moment we could have
  known they existed.

Membership is interval-based: a ``Listing`` records when a (venue, symbol)
became known-tradeable and, if it has since delisted/retired, when that became
known. A symbol may relist (multiple intervals). ``universe(asof)`` includes a
symbol iff some interval contains ``asof`` — so a historical ``asof`` includes
names that are dead *today*, and never includes names born after it.

Sources: ``from_records`` for an explicit, versioned membership table (the
canonical path once D2 equities land), and ``from_store`` which derives
observed intervals from recorded data (first row seen → listed; feed silent
for ``stale_after`` → retired at ``last_seen + stale_after``, the earliest
moment we could honestly have concluded it was gone — not at ``last_seen``
itself, which we only recognize as final in hindsight).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, List, Optional, Sequence

import pandas as pd

from ..recorder import schemas as S

# Wide-open bounds for "read the whole feed" derivations. pd.Timestamp.min/max
# themselves overflow ArcticDB's date_range arithmetic, so use round values.
_BEGINNING_OF_TIME = pd.Timestamp("1970-01-01", tz="UTC")
_END_OF_TIME = pd.Timestamp("2200-01-01", tz="UTC")


def _require_utc(name: str, ts: Any) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be tz-aware (UTC), got {ts!r}")
    return ts.tz_convert("UTC")


@dataclass(frozen=True)
class Listing:
    """One membership interval, on the known_ts clock.

    ``listed_ts`` — when the symbol became known-tradeable (inclusive).
    ``delisted_ts`` — when its delisting became known (exclusive); ``None``
    means still listed today.
    """

    venue: str
    symbol: str
    listed_ts: pd.Timestamp
    delisted_ts: Optional[pd.Timestamp] = None

    def active_at(self, asof: pd.Timestamp) -> bool:
        if asof < self.listed_ts:
            return False
        return self.delisted_ts is None or asof < self.delisted_ts


class PITUniverse:
    """Survivorship-safe universe over a set of membership intervals."""

    def __init__(self, listings: Iterable[Listing]) -> None:
        validated: List[Listing] = []
        for listing in listings:
            listed = _require_utc(f"{listing.venue}.{listing.symbol} listed_ts", listing.listed_ts)
            delisted = listing.delisted_ts
            if delisted is not None:
                delisted = _require_utc(f"{listing.venue}.{listing.symbol} delisted_ts", delisted)
                if delisted <= listed:
                    raise ValueError(
                        f"{listing.venue}.{listing.symbol}: delisted_ts {delisted} "
                        f"must be after listed_ts {listed}"
                    )
            validated.append(Listing(listing.venue, listing.symbol, listed, delisted))
        self._listings = tuple(validated)

    @classmethod
    def from_records(cls, records: Sequence[dict]) -> "PITUniverse":
        """Build from plain dicts (e.g. a versioned YAML membership table)."""
        return cls(
            Listing(
                venue=r["venue"],
                symbol=r["symbol"],
                listed_ts=pd.Timestamp(r["listed_ts"]),
                delisted_ts=pd.Timestamp(r["delisted_ts"]) if r.get("delisted_ts") else None,
            )
            for r in records
        )

    @classmethod
    def from_store(
        cls,
        store: Any,
        channel: str = S.CHANNEL_TRADES,
        *,
        stale_after: pd.Timedelta,
    ) -> "PITUniverse":
        """Derive observed membership intervals from recorded data.

        A feed is treated as retired if it has been silent for ``stale_after``
        relative to the newest data anywhere in the channel; its
        ``delisted_ts`` is ``last_seen + stale_after``.
        """
        spans = []
        for venue, symbol in store.list_feeds(channel):
            df = store.read(channel, venue, symbol, _BEGINNING_OF_TIME, _END_OF_TIME)
            if df is None or df.empty:
                continue
            known = df[S.KNOWN_TS]
            spans.append((venue, symbol, known.min(), known.max()))
        if not spans:
            return cls(())
        channel_latest = max(last for *_, last in spans)
        listings = [
            Listing(
                venue,
                symbol,
                first,
                last + stale_after if channel_latest - last > stale_after else None,
            )
            for venue, symbol, first, last in spans
        ]
        return cls(listings)

    @property
    def listings(self) -> tuple:
        return self._listings

    def listings_asof(self, asof: pd.Timestamp, *, venue: Optional[str] = None) -> List[Listing]:
        asof = _require_utc("asof", asof)
        return [
            l for l in self._listings
            if l.active_at(asof) and (venue is None or l.venue == venue)
        ]

    def universe(self, asof: pd.Timestamp, *, venue: Optional[str] = None) -> List[str]:
        """Sorted symbols tradeable as of ``asof`` — including names dead today."""
        return sorted({l.symbol for l in self.listings_asof(asof, venue=venue)})
