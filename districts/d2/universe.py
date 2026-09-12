"""D2 PIT universe (SPEC §4/§5 audit #3): ``universe(asof)`` incl. delisted names.

Reuses ``cornucopia.loaders.PITUniverse`` wholesale rather than
reimplementing membership-interval logic — that class's own docstring calls
``from_records`` "the canonical path once D2 equities land," and this module
is that landing. All this file adds is: (1) reading the versioned membership
table from ``config/d2_universe.yaml`` (the "explicit, versioned membership
table" ``from_records`` wants), and (2) turning ``PITUniverse``'s plain
symbol strings into ``districts.protocol.Instrument`` objects, per district's
richer return type.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Sequence

import pandas as pd
import yaml

from cornucopia.loaders import Listing, PITUniverse

from ..protocol import Instrument

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "d2_universe.yaml"


def load_listings(path: "Path | str" = DEFAULT_CONFIG_PATH) -> "tuple[str, List[Listing]]":
    """Parse ``config/d2_universe.yaml`` into ``(venue, [Listing, ...])``.

    Raises ``ValueError`` on a missing ``symbol``/``listed_ts`` — a malformed
    membership entry must fail loudly, not silently drop the name (the same
    fail-closed doctrine the recorder schemas apply to malformed data).
    """
    with open(path, "r") as f:
        raw = yaml.safe_load(f) or {}
    venue = raw.get("venue")
    if not venue:
        raise ValueError(f"{path}: missing top-level 'venue'")
    listings = []
    for i, entry in enumerate(raw.get("listings") or []):
        symbol = entry.get("symbol")
        listed_ts = entry.get("listed_ts")
        if not symbol or not listed_ts:
            raise ValueError(f"{path}: listings[{i}] missing 'symbol' or 'listed_ts': {entry!r}")
        delisted_raw = entry.get("delisted_ts")
        listings.append(
            Listing(
                venue=venue,
                symbol=symbol,
                listed_ts=pd.Timestamp(listed_ts),
                delisted_ts=pd.Timestamp(delisted_raw) if delisted_raw else None,
            )
        )
    return venue, listings


class D2Universe:
    """Survivorship-safe D2 universe over an explicit membership table."""

    def __init__(self, venue: str, listings: Sequence[Listing]):
        self._venue = venue
        self._pit = PITUniverse(listings)

    @classmethod
    def from_config(cls, path: "Path | str" = DEFAULT_CONFIG_PATH) -> "D2Universe":
        venue, listings = load_listings(path)
        return cls(venue, listings)

    @classmethod
    def from_listings(cls, venue: str, listings: Sequence[Listing]) -> "D2Universe":
        return cls(venue, listings)

    @classmethod
    def from_store(cls, path: "Path | str | None" = None) -> "D2Universe":
        """The real CRSP membership table written by ``universe_loader``.

        ``from_config`` reads the five-name illustrative fixture; this reads
        ``data/d2/universe.csv.gz`` — every common-share listing interval
        CRSP knows about, delisted names included. The file is gitignored and
        machine-local by licence (D-142), so a missing one raises
        ``FileNotFoundError`` naming the loader rather than falling back to
        the fixture: a survivorship-safe universe must never silently become
        a five-name toy.
        """
        from .universe_loader import DEFAULT_TABLE_PATH, frame_to_listings, read_table

        frame = read_table(DEFAULT_TABLE_PATH if path is None else path)
        listings = frame_to_listings(frame)
        venues = {l.venue for l in listings}
        if len(venues) > 1:
            raise ValueError(f"universe table mixes venues {sorted(venues)}; expected exactly one")
        return cls(venues.pop() if venues else "ALPACA", listings)

    @property
    def pit(self) -> PITUniverse:
        """The underlying ``cornucopia.loaders.PITUniverse`` (escape hatch for
        callers that want raw ``Listing``s, e.g. ``FixtureEquityDataSource``)."""
        return self._pit

    def universe(self, asof: "pd.Timestamp") -> List[Instrument]:
        """PIT universe as of ``asof``, including names since delisted."""
        listings = self._pit.listings_asof(pd.Timestamp(asof), venue=self._venue)
        return [
            Instrument(
                symbol=l.symbol,
                venue=l.venue,
                listed_ts=l.listed_ts,
                delisted_ts=l.delisted_ts,
            )
            for l in sorted(listings, key=lambda l: l.symbol)
        ]
