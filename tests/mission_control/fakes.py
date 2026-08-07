"""A minimal fake replicating the ``supabase-py`` query-builder chain.

Real code: ``client.table(name).select(cols).eq(col, val).order(col, desc=..).execute()``
returning an object with a ``.data`` list. This fake reproduces exactly that
surface over canned in-memory rows, so ``MissionControlReader`` is exercised
against the real call shape with no network and no live database.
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
        self._rows = sorted(self._rows, key=lambda r: r.get(column) or "", reverse=desc)
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=list(self._rows))


class FakeSupabaseClient:
    """Holds canned rows per table name; ``.table(name)`` starts a FakeQuery."""

    def __init__(self, tables: "dict[str, list[dict]]") -> None:
        self._tables = tables

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self._tables.get(name, []))


class FakeRealtimeChannel:
    """Replicates the ``supabase-py`` realtime channel chain: ``.on(...).subscribe()``.

    Records every ``(event, filter, callback)`` registration and whether
    ``.subscribe()``/``.unsubscribe()`` were called, and exposes
    :meth:`fire` so a test can simulate the server pushing a change event —
    no websocket, no network.
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self.subscribed = False
        self.unsubscribed = False
        self._listeners: "list[tuple[str, dict, Any]]" = []

    def on(self, event: str, filter_: dict, callback: Any) -> "FakeRealtimeChannel":
        self._listeners.append((event, filter_, callback))
        return self

    def subscribe(self) -> "FakeRealtimeChannel":
        self.subscribed = True
        return self

    def unsubscribe(self) -> None:
        self.unsubscribed = True

    def fire(self, payload: dict) -> None:
        """Simulate the server pushing ``payload`` on every registered listener."""
        for _event, _filter, callback in self._listeners:
            callback(payload)


class FakeRealtimeClient:
    """Holds one :class:`FakeRealtimeChannel` per name; mirrors ``.channel(name)``."""

    def __init__(self) -> None:
        self.channels: "dict[str, FakeRealtimeChannel]" = {}

    def channel(self, name: str) -> FakeRealtimeChannel:
        channel = FakeRealtimeChannel(name)
        self.channels[name] = channel
        return channel
