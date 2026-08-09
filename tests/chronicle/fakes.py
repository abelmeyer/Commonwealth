"""A minimal fake replicating the ``supabase-py`` query-builder chain.

Same shape as ``tests/mission_control/fakes.py`` — reproduced here rather
than imported, since a chronicle worker session owns only ``chronicle/`` and
``tests/chronicle/`` and must not create a dependency on another track's
test helpers.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any


class FakeQuery:
    def __init__(self, rows: "list[dict]") -> None:
        self._rows = list(rows)

    def select(self, *_args: Any, **_kwargs: Any) -> "FakeQuery":
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=list(self._rows))


class FakeSupabaseClient:
    """Holds canned rows per table name; ``.table(name)`` starts a FakeQuery."""

    def __init__(self, tables: "dict[str, list[dict]]") -> None:
        self._tables = tables

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self._tables.get(name, []))
