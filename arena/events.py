"""Time-ordered market events assembled from recorded/synthetic channel frames.

Every recorded channel (SPEC §5, ``cornucopia.recorder.schemas``) carries the
``event_ts``/``known_ts`` pair. ``build_event_stream`` merges frames across
channels into ONE stream sorted strictly by ``known_ts`` — ``event_ts`` is
carried along on each event for logging/diagnostics only and is never
consulted to decide delivery order or timing. That is the two-timestamp
rule (CLAUDE.md, SPEC §5/§6): the Engine's notion of "now" is ``known_ts``,
full stop.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import pandas as pd

from cornucopia.recorder import schemas as S

_COMMON_COLS = {S.VENUE, S.SYMBOL, S.EVENT_TS, S.KNOWN_TS, S.EVENT_TS_IMPUTED}


@dataclass(frozen=True)
class MarketEvent:
    """One row from one channel, ready for delivery to the Engine's loop.

    ``fields`` holds the channel-specific columns only (e.g. side/price/size
    for book/trades, funding_rate/mark_price for funding) — the common
    envelope (venue, symbol, the two timestamps) is promoted to named
    attributes.
    """

    channel: str
    known_ts: pd.Timestamp
    event_ts: pd.Timestamp
    venue: str
    symbol: str
    fields: Mapping[str, Any]

    def __getitem__(self, key: str) -> Any:
        return self.fields[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.fields.get(key, default)


def _frame_to_events(channel: str, df: pd.DataFrame) -> list[MarketEvent]:
    extra_cols = [c for c in df.columns if c not in _COMMON_COLS]
    events = []
    for row in df.itertuples(index=False):
        row_d = row._asdict()
        events.append(
            MarketEvent(
                channel=channel,
                known_ts=row_d[S.KNOWN_TS],
                event_ts=row_d[S.EVENT_TS],
                venue=row_d[S.VENUE],
                symbol=row_d[S.SYMBOL],
                fields={c: row_d[c] for c in extra_cols},
            )
        )
    return events


def build_event_stream(frames: Mapping[str, pd.DataFrame]) -> list[MarketEvent]:
    """Merge channel frames into one time-ordered stream, sorted by known_ts.

    ``frames`` maps channel name (e.g. ``cornucopia.recorder.schemas.CHANNEL_BOOK``)
    to a schema-valid dataframe; a channel may contain multiple venues/symbols.
    Ties in ``known_ts`` break by channel name then ``event_ts``, for
    determinism only — this never lets a later ``event_ts`` jump ahead of an
    earlier (or equal) ``known_ts``, which is the one thing that must never
    happen.
    """
    events: list[MarketEvent] = []
    for channel, df in frames.items():
        events.extend(_frame_to_events(channel, df))
    events.sort(key=lambda e: (e.known_ts, e.channel, e.event_ts))
    return events
