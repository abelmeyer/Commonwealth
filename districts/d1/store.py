"""Serve District 1's research cache to consumers, with the same holdout-clamp
pattern ``cornucopia.loaders.pit.PITLoader`` uses for the recorder's live tape
(that module is this track's read-only reference, per the Round 20 charter --
nothing about its holdout design is reimplemented here, only reused).

**Why an unclamped store is still legitimate.** ``pit.py``'s own docstring
says it plainly: "QC, recorder health, gap scans and pre-registration
exploration all read data that belongs to no tribute, and a guard that forced
them to invent a boundary would teach people to invent boundaries." The same
is true of a research cache that exists before any tribute has registered
against it. What RULES §1 actually forbids is serving data *for a tribute*
past its crystallized holdout -- so the enforcement point here, exactly as in
``pit.py``, is the explicit clamp: :meth:`D1CacheStore.for_tribute`.

**Why District 1's clamp cannot be a fixed calendar date, unlike District 2's.**
RULES §1's D1 row is tribute-relative on both halves: the *forward* boundary is
"a tribute's registration timestamp", and the *historical* clause locks "the
most recent 20% of any pre-recording historical window used" -- a fraction of
a window each tribute chooses, not a window this cache module could know in
advance. ``holdout.crystallize("D1", registered_at, historical_window=...)`` is
where that computation already lives (``holdout/boundary.py``); this module's
job is only to check the resulting :class:`~holdout.HoldoutBoundary` before
ever touching the cache, mirroring ``PITLoader.load``'s "checked BEFORE the
store read, deliberately" comment word for word in intent.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, List, Mapping, Optional, Tuple

import pandas as pd

from . import schemas as S
from .cache import DEFAULT_CACHE_ROOT, ResearchCache

if TYPE_CHECKING:  # pragma: no cover - typing only
    from holdout import HoldoutBoundary


def _require_utc(name: str, ts) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be tz-aware (UTC), got {ts!r}")
    return ts.tz_convert("UTC")


class D1CacheStore:
    """Duck-typed store contract (``read``/``list_feeds``) over a :class:`ResearchCache`.

    Same two methods, same semantics, as ``cornucopia.loaders.store.MemoryStore``
    / ``ArcticStore`` and ``districts.d2.bars_loader.D2BarStore``: ``read``
    windows inclusively on ``known_ts``, ``list_feeds`` names the feeds that
    actually carry rows.
    """

    def __init__(self, cache: ResearchCache, *, holdout: "Optional[HoldoutBoundary]" = None) -> None:
        self._cache = cache
        self._holdout = holdout

    @classmethod
    def for_tribute(cls, cache: ResearchCache, frontmatter: Mapping) -> "D1CacheStore":
        """A store clamped to one registered tribute's crystallized D1 holdout.

        The only sanctioned way to read this cache *for a tribute* -- refuses
        (via :class:`holdout.HoldoutReachError`) when the manifest carries no
        snapshot, exactly as ``PITLoader.for_tribute`` does for the recorder's
        tape: an unregistered manifest has no boundary, and inventing one at
        read time is precisely what RULES §1 forbids.
        """
        from holdout import boundary_from_manifest

        return cls(cache, holdout=boundary_from_manifest(frontmatter))

    @property
    def holdout(self) -> "Optional[HoldoutBoundary]":
        return self._holdout

    def list_feeds(self, channel: str) -> "List[Tuple[str, str]]":
        if channel not in S.SCHEMAS:
            return []
        base = self._cache.channel_root(channel)
        if not base.is_dir():
            return []
        feeds: "List[Tuple[str, str]]" = []
        for path in sorted(base.glob("*.parquet")):
            if path.name.endswith(".tmp.parquet"):
                # A crash mid-write can leave one of these behind (cache.py's
                # write() replaces it atomically on success, unlinks it on a
                # cap refusal); it is not a finished feed either way.
                continue
            venue, _, symbol = path.stem.partition("-")
            if venue and symbol:
                feeds.append((venue, symbol))
        return feeds

    def read(
        self, channel: str, venue: str, symbol: str, start: pd.Timestamp, end: pd.Timestamp
    ) -> "Optional[pd.DataFrame]":
        if channel not in S.SCHEMAS:
            return None
        start = _require_utc("start", start)
        end = _require_utc("end", end)
        if end < start:
            raise ValueError(f"end {end} precedes start {start}")
        if self._holdout is not None:
            # Checked BEFORE the cache is touched -- a refusal must not depend
            # on whether the file happens to exist yet.
            self._holdout.check(start, end)
        frame = self._cache.read(channel, venue, symbol)
        if frame.empty:
            return frame
        mask = (frame[S.KNOWN_TS] >= start) & (frame[S.KNOWN_TS] <= end)
        return frame.loc[mask].reset_index(drop=True)


__all__ = ["D1CacheStore", "DEFAULT_CACHE_ROOT", "ResearchCache"]
