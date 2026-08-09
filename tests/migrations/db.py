"""Apply migrations/*.sql to a real SQLite database, and a minimal adapter
that gives that database the same ``supabase-py`` query-builder surface
``intake.registrar`` and ``mission_control.data`` call against — so those
modules can be exercised, unmodified, against the actual schema rather than
a hand-maintained fake.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"

_FILENAME_RE = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")

# Columns that carry JSON-encoded text in this SQLite mirror (jsonb in the
# Postgres original) — serialized on write, deserialized on read, matching
# supabase-py's transparent jsonb<->dict/list behavior against the real
# Postgres schema.
_JSON_COLUMNS = {
    "tributes": {"kill_criteria", "frontmatter"},
    "verdicts": {"stats"},
    "fills": {"raw"},
}


def discover_migrations() -> "list[Path]":
    """Every migration file, sorted by its numeric prefix.

    Asserts the numbering is sequential and forward-only starting at 0001 —
    no gaps, no duplicates, no out-of-sequence file — since that ordering
    property is the entire point of numbering them.
    """
    files = sorted(p for p in MIGRATIONS_DIR.glob("*.sql"))
    numbered = []
    for path in files:
        match = _FILENAME_RE.match(path.name)
        if not match:
            raise AssertionError(f"migration filename does not match NNNN_description.sql: {path.name}")
        numbered.append((int(match.group(1)), path))
    numbered.sort(key=lambda pair: pair[0])

    numbers = [n for n, _ in numbered]
    expected = list(range(1, len(numbers) + 1))
    if numbers != expected:
        raise AssertionError(
            f"migration numbering is not sequential/forward-only starting at 0001: got {numbers}"
        )
    return [path for _, path in numbered]


def apply_migrations(conn: sqlite3.Connection) -> None:
    """Apply every migration in order to an already-open connection."""
    conn.execute("PRAGMA foreign_keys = ON")
    for path in discover_migrations():
        conn.executescript(path.read_text(encoding="utf-8"))


def fresh_db() -> sqlite3.Connection:
    """An in-memory SQLite database with every migration applied."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    apply_migrations(conn)
    return conn


def table_columns(conn: sqlite3.Connection, table: str) -> "set[str]":
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def table_names(conn: sqlite3.Connection) -> "set[str]":
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return {row[0] for row in rows}


def _encode(table: str, row: dict) -> dict:
    json_cols = _JSON_COLUMNS.get(table, set())
    encoded = {}
    for key, value in row.items():
        if key in json_cols and value is not None and not isinstance(value, str):
            encoded[key] = json.dumps(value)
        else:
            encoded[key] = value
    return encoded


def _decode(table: str, row: dict) -> dict:
    json_cols = _JSON_COLUMNS.get(table, set())
    decoded = dict(row)
    for key in json_cols:
        value = decoded.get(key)
        if isinstance(value, str):
            decoded[key] = json.loads(value)
    return decoded


class _FakeQueryBuilder:
    """Reproduces the slice of the ``supabase-py`` chain that
    ``intake.registrar`` and ``mission_control.data`` call:
    ``.table(name).select(...).eq(col, val).order(col, desc=...).execute()``
    and ``.table(name).upsert(row, on_conflict=...).execute()`` — backed by
    real SQL against the migrated schema instead of an in-memory list.
    """

    def __init__(self, conn: sqlite3.Connection, table: str) -> None:
        self._conn = conn
        self._table = table
        self._filters: "list[tuple[str, Any]]" = []
        self._order: "Optional[tuple[str, bool]]" = None
        self._pending_write: "Optional[tuple[str, dict, str]]" = None

    def select(self, *_args: Any, **_kwargs: Any) -> "_FakeQueryBuilder":
        return self

    def eq(self, column: str, value: Any) -> "_FakeQueryBuilder":
        self._filters.append((column, value))
        return self

    def order(self, column: str, desc: bool = False) -> "_FakeQueryBuilder":
        self._order = (column, desc)
        return self

    def upsert(self, row: dict, on_conflict: str = "id") -> "_FakeQueryBuilder":
        self._pending_write = ("upsert", dict(row), on_conflict)
        return self

    def insert(self, row: dict) -> "_FakeQueryBuilder":
        self._pending_write = ("insert", dict(row), "id")
        return self

    def execute(self) -> SimpleNamespace:
        if self._pending_write is not None:
            return self._execute_write()
        return self._execute_read()

    def _execute_read(self) -> SimpleNamespace:
        sql = f"SELECT * FROM {self._table}"
        params: "list[Any]" = []
        if self._filters:
            clauses = []
            for column, value in self._filters:
                clauses.append(f"{column} = ?")
                params.append(value)
            sql += " WHERE " + " AND ".join(clauses)
        if self._order:
            column, desc = self._order
            sql += f" ORDER BY {column} {'DESC' if desc else 'ASC'}"
        rows = self._conn.execute(sql, params).fetchall()
        data = [_decode(self._table, dict(r)) for r in rows]
        return SimpleNamespace(data=data)

    def _execute_write(self) -> SimpleNamespace:
        kind, row, conflict_key = self._pending_write
        encoded = _encode(self._table, row)
        columns = list(encoded.keys())
        placeholders = ", ".join("?" for _ in columns)
        column_list = ", ".join(columns)

        if kind == "upsert":
            update_cols = [c for c in columns if c != conflict_key]
            if update_cols:
                update_clause = ", ".join(f"{c} = excluded.{c}" for c in update_cols)
                sql = (
                    f"INSERT INTO {self._table} ({column_list}) VALUES ({placeholders}) "
                    f"ON CONFLICT({conflict_key}) DO UPDATE SET {update_clause}"
                )
            else:
                sql = (
                    f"INSERT INTO {self._table} ({column_list}) VALUES ({placeholders}) "
                    f"ON CONFLICT({conflict_key}) DO NOTHING"
                )
        else:
            sql = f"INSERT INTO {self._table} ({column_list}) VALUES ({placeholders})"

        cursor = self._conn.execute(sql, [encoded[c] for c in columns])
        self._conn.commit()

        if conflict_key in row:
            # upsert (or an insert that supplies its own key, e.g. tributes.id):
            # the caller told us how to find the row again.
            stored = self._conn.execute(
                f"SELECT * FROM {self._table} WHERE {conflict_key} = ?", [row[conflict_key]]
            ).fetchone()
        else:
            # a plain insert into a table with a server-generated integer
            # primary key (verdicts, lifecycle_events, allocations, fills,
            # ledger all use `id integer primary key autoincrement`, which
            # SQLite aliases to the implicit `rowid`).
            stored = self._conn.execute(
                f"SELECT * FROM {self._table} WHERE rowid = ?", [cursor.lastrowid]
            ).fetchone()
        data = [_decode(self._table, dict(stored))] if stored else []
        return SimpleNamespace(data=data)


class SQLiteSupabaseClient:
    """A ``supabase-py``-shaped client backed by a real migrated SQLite
    database — the same call surface ``FakeSupabaseClient`` in
    ``tests/intake/fakes.py`` and ``tests/mission_control/fakes.py``
    provides, but every read/write actually round-trips through the schema
    in ``migrations/``.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def table(self, name: str) -> _FakeQueryBuilder:
        return _FakeQueryBuilder(self._conn, name)
