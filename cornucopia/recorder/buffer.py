"""Row batching for the recorder.

Appending to ArcticDB per-message would be far too slow for L2 book traffic, so
rows are accumulated per (venue, channel) and flushed as a validated DataFrame
when a size or time threshold trips. Validation happens here, at the storage
boundary, so a malformed record is caught before it ever lands on disk.

Time is injected (``now_fn``) so the flush-on-age logic is deterministically
testable without real clocks.
"""
from __future__ import annotations

from typing import Any, Callable

import pandas as pd

from . import schemas as S


class ChannelBuffer:
    """Accumulates canonical rows for one (venue, channel) and flushes on threshold."""

    def __init__(
        self,
        venue: str,
        channel: str,
        max_rows: int,
        max_seconds: float,
        now_fn: Callable[[], float],
    ) -> None:
        if channel not in S.SCHEMAS:
            raise KeyError(f"unknown channel {channel!r}")
        self.venue = venue
        self.channel = channel
        self.max_rows = max_rows
        self.max_seconds = max_seconds
        self._now = now_fn
        self._rows: list[dict[str, Any]] = []
        self._last_flush = now_fn()

    def add(self, rows: list[dict[str, Any]]) -> None:
        self._rows.extend(rows)

    def should_flush(self) -> bool:
        if not self._rows:
            return False
        if len(self._rows) >= self.max_rows:
            return True
        return (self._now() - self._last_flush) >= self.max_seconds

    def drain(self) -> pd.DataFrame | None:
        """Return the buffered rows as a schema-validated DataFrame and reset.

        Returns ``None`` when there is nothing buffered. Raises
        ``pandera.errors.SchemaError`` if the batch violates its contract.
        """
        if not self._rows:
            return None
        df = pd.DataFrame(self._rows)
        df = S.validate(self.channel, df)
        self._rows = []
        self._last_flush = self._now()
        return df

    def __len__(self) -> int:
        return len(self._rows)
