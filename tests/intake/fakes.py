"""A minimal fake replicating the ``supabase-py`` query-builder chain,
extended (over ``tests/mission_control/fakes.py``'s read-only version) with
``insert``/``upsert`` so :mod:`intake.registrar` can be exercised with no
network and no live database.

Real code: ``client.table(name).upsert(row, on_conflict=...).execute()``
returning an object with a ``.data`` list — this fake reproduces that shape
over an in-memory dict of tables, keyed by primary key for upsert dedup.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional


class FakeQuery:
    def __init__(self, store: "dict[str, list[dict]]", table_name: str) -> None:
        self._store = store
        self._table_name = table_name
        self._rows = list(store.get(table_name, []))
        self._pending_write: "Optional[tuple[str, dict, str]]" = None

    # --- read chain -------------------------------------------------------
    def select(self, *_args: Any, **_kwargs: Any) -> "FakeQuery":
        return self

    def eq(self, column: str, value: Any) -> "FakeQuery":
        self._rows = [r for r in self._rows if r.get(column) == value]
        return self

    def order(self, column: str, desc: bool = False) -> "FakeQuery":
        self._rows = sorted(self._rows, key=lambda r: r.get(column) or "", reverse=desc)
        return self

    # --- write chain --------------------------------------------------------
    def upsert(self, row: dict, on_conflict: str = "id") -> "FakeQuery":
        self._pending_write = ("upsert", dict(row), on_conflict)
        return self

    def insert(self, row: dict) -> "FakeQuery":
        self._pending_write = ("insert", dict(row), "id")
        return self

    def execute(self) -> SimpleNamespace:
        if self._pending_write is None:
            return SimpleNamespace(data=list(self._rows))

        kind, row, key = self._pending_write
        table = self._store.setdefault(self._table_name, [])
        for i, existing in enumerate(table):
            if existing.get(key) == row.get(key):
                if kind == "insert":
                    raise ValueError(
                        f"duplicate key value violates unique constraint: {key}={row.get(key)!r}"
                    )
                table[i] = row
                return SimpleNamespace(data=[row])
        table.append(row)
        return SimpleNamespace(data=[row])


class FakeSupabaseClient:
    """Holds canned rows per table name; ``.table(name)`` starts a FakeQuery."""

    def __init__(self, tables: "Optional[dict[str, list[dict]]]" = None) -> None:
        self._store = {name: list(rows) for name, rows in (tables or {}).items()}

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self._store, name)

    def rows(self, name: str) -> "list[dict]":
        """Test-only inspection hook — not part of the real supabase-py surface."""
        return list(self._store.get(name, []))
