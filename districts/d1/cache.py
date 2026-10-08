"""District 1's on-disk research cache: zstd Parquet under ``data/research-cache/``,
capped at a hard ceiling per source, refused rather than evicted (Round 20 charter).

**Why a cap, and why refuse instead of evict.** D-144 is the lesson this repeats:
the $6/mo droplet died of disk-full twice before the recorder's own scope was cut
back, and 98.5% of what filled it was retained-version bookkeeping nobody chose.
A silent LRU evict would recreate exactly that failure mode one layer up — a
tribute's backtest would quietly lose the oldest history it depends on with no
record that anything was dropped. Refusing is the honest failure: the operator
(or the loader's own next run) sees exactly why, and decides whether to raise the
cap or fetch less, rather than discovering it as a hole in a Sharpe ratio months
later.

**Layout.** ``data/research-cache/<source>/<channel>/<venue>-<symbol>.parquet`` —
one file per feed. A research cache capped at single-digit gigabytes per source is
small enough to hold as one file per feed and rewrite it whole on each incremental
pull; that is also what makes resuming trivial, because the file's own maximum
``known_ts`` (or ``event_ts`` for a feed pulled by that clock) IS the cursor to
resume from — nothing else needs to remember where a prior run stopped.

Nothing here goes to Cloudflare R2 (D-194 §6: R2 holds only tape we recorded
ourselves; anything re-downloadable, like this cache, never goes there).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_ROOT = REPO_ROOT / "data" / "research-cache"
#: Round 20 charter: "a hard 5 GB cap per source (refuse, never evict silently)".
DEFAULT_CAP_BYTES = 5 * 1024**3


class CacheCapExceeded(RuntimeError):
    """A write would push one source's cache past its cap. Refused, never evicted."""


def _guard_source(source: str) -> str:
    if not source or source in (".", "..") or "/" in source or "\\" in source:
        raise ValueError(f"invalid cache source name {source!r}")
    return source


def source_bytes(source: str, root: "Path" = DEFAULT_CACHE_ROOT) -> int:
    """Current on-disk size of one source's whole cache tree, in bytes."""
    base = Path(root) / _guard_source(source)
    if not base.is_dir():
        return 0
    return sum(p.stat().st_size for p in base.rglob("*") if p.is_file())


@dataclass
class ResearchCache:
    """One data source's capped, resumable Parquet cache.

    ``source`` names the venue/vendor (``"kraken"``, ``"bybit"``, ...) — the cap
    in the Round 20 charter is per source, so each gets its own accounting
    independent of how many channels or symbols it serves.
    """

    source: str
    root: Path = field(default_factory=lambda: DEFAULT_CACHE_ROOT)
    cap_bytes: int = DEFAULT_CAP_BYTES

    def __post_init__(self) -> None:
        self.source = _guard_source(self.source)
        self.root = Path(self.root)

    # -- paths ---------------------------------------------------------

    def source_root(self) -> Path:
        return self.root / self.source

    def channel_root(self, channel: str) -> Path:
        return self.source_root() / channel

    def feed_path(self, channel: str, venue: str, symbol: str) -> Path:
        safe_symbol = str(symbol).replace("/", "-")
        return self.channel_root(channel) / f"{venue}-{safe_symbol}.parquet"

    # -- reads -----------------------------------------------------------

    def read(self, channel: str, venue: str, symbol: str) -> pd.DataFrame:
        path = self.feed_path(channel, venue, symbol)
        if not path.is_file():
            return pd.DataFrame()
        return pd.read_parquet(path)

    def resume_cursor(
        self, channel: str, venue: str, symbol: str, *, ts_column: str = "known_ts"
    ) -> "Optional[pd.Timestamp]":
        """The latest ``ts_column`` value already cached for this feed.

        ``None`` means "nothing cached yet — start from the beginning of the
        requested window", never "the beginning of time": the caller's own
        ``start`` argument still bounds a first pull.
        """
        existing = self.read(channel, venue, symbol)
        if existing.empty or ts_column not in existing.columns:
            return None
        value = existing[ts_column].max()
        return None if pd.isna(value) else pd.Timestamp(value)

    def bytes_used(self) -> int:
        return source_bytes(self.source, self.root)

    # -- writes ------------------------------------------------------------

    def write(self, channel: str, venue: str, symbol: str, frame: pd.DataFrame) -> Path:
        """Merge ``frame`` into the feed's cached rows and persist, capped.

        Merges with whatever is already on disk (a resumed pull's page can
        legitimately overlap the last row of a prior run) and de-duplicates on
        the columns that identify a row uniquely for the channel at hand,
        before the cap is checked against the file this write would actually
        produce — never against the frame in memory, which is not what ends
        up on disk.
        """
        path = self.feed_path(channel, venue, symbol)
        existing = self.read(channel, venue, symbol)
        combined = pd.concat([existing, frame], ignore_index=True) if not existing.empty else frame.copy()

        dedup_cols = [c for c in ("trade_id",) if c in combined.columns and combined[c].notna().all()]
        if not dedup_cols:
            dedup_cols = [c for c in ("event_ts", "side", "price", "size") if c in combined.columns] or [
                c for c in ("event_ts",) if c in combined.columns
            ]
        if dedup_cols:
            combined = combined.drop_duplicates(subset=dedup_cols, keep="last")
        sort_col = "known_ts" if "known_ts" in combined.columns else combined.columns[0]
        combined = combined.sort_values(sort_col, kind="stable").reset_index(drop=True)

        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".tmp.parquet")
        # Measured before the temp file lands in the same tree, so the new
        # bytes are counted once, not twice.
        used_bytes = self.bytes_used()
        combined.to_parquet(tmp_path, engine="pyarrow", compression="zstd", index=False)

        prior_bytes = path.stat().st_size if path.is_file() else 0
        new_bytes = tmp_path.stat().st_size
        prospective_total = used_bytes - prior_bytes + new_bytes
        if prospective_total > self.cap_bytes:
            tmp_path.unlink(missing_ok=True)
            raise CacheCapExceeded(
                f"writing {channel} {venue}.{symbol} would bring {self.source!r}'s cache to "
                f"{prospective_total / 1e9:.2f} GB, over its {self.cap_bytes / 1e9:.1f} GB cap "
                "(Round 20 charter) -- refused, nothing written. Fetch a shorter window, or "
                "raise cap_bytes deliberately; this cache never evicts silently."
            )
        tmp_path.replace(path)
        return path


__all__ = ["CacheCapExceeded", "DEFAULT_CACHE_ROOT", "DEFAULT_CAP_BYTES", "ResearchCache", "source_bytes"]
