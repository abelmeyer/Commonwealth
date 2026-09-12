"""A minimal fake replicating the ``supabase-py`` query-builder chain.

Copied in shape from ``tests/mission_control/fakes.py`` (that package is
deleted the moment this track merges, D-119). Real code:
``client.table(name).select(cols).eq(col, val).order(col, desc=..).execute()``
returning an object with ``.data``. Reproducing exactly that surface is what
lets the credentialed path — the one no machine can run today — be exercised
with no network and no database, so it is not shipped untested.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any


class FakeQuery:
    def __init__(self, rows: "list[dict]") -> None:
        self._rows = list(rows)

    def select(self, *_args: Any, **_kwargs: Any) -> "FakeQuery":
        return self

    def eq(self, column: str, value: Any) -> "FakeQuery":
        self._rows = [r for r in self._rows if r.get(column) == value]
        return self

    def order(self, column: str, desc: bool = False) -> "FakeQuery":
        self._rows = sorted(self._rows, key=lambda r: str(r.get(column) or ""), reverse=desc)
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=list(self._rows))


class FakeSupabaseClient:
    """Holds canned rows per table name; ``.table(name)`` starts a FakeQuery."""

    def __init__(self, tables: "dict[str, list[dict]]") -> None:
        self._tables = tables

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self._tables.get(name, []))


class FakeArcticReader:
    """The two methods ``capitol.export.recorder_source`` needs from the store.

    ``feeds`` maps ``(venue, channel, symbol)`` to the newest ``known_ts`` (a
    tz-aware ``datetime`` or ``pd.Timestamp``), or ``None`` for a feed that
    exists on disk with no readable row.
    """

    def __init__(self, feeds):
        self.feeds = dict(feeds)

    def list_feeds(self, channel):
        return [(venue, symbol) for (venue, ch, symbol) in self.feeds if ch == channel]

    def last_known_ts(self, channel, venue, symbol):
        for (v, ch, s), last in self.feeds.items():
            if ch == channel and v.lower() == venue.lower() and s.lower() == symbol.lower():
                return last
        return None
