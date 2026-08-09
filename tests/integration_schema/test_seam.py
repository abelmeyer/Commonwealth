"""The AO charter: prove — mechanically, not by a hand-maintained column list
that can silently drift — that ``intake``'s writes fit the REAL migrated
schema (``migrations/*.sql`` applied to SQLite) exactly.

``tests/migrations/test_consumers.py`` (Track AC) already proves
``intake.registrar.register_manifest`` round-trips a few example fields
through the real schema. This module proves something narrower and more
exhaustive that AC's example-based tests do not: for the ROW ``intake``
actually builds (``intake.registrar._row_from_validated`` — the exact
production code path, not a reimplementation of it),

1. every column it writes exists in the migrated ``tributes`` table,
2. every value's Python type is compatible with that column's declared
   SQLite type affinity, and
3. every column the schema demands without a default (NOT NULL, or the
   primary key — see the note on ``id`` below) is one ``intake`` actually
   supplies —

by introspecting ``PRAGMA table_info`` at test time rather than hardcoding a
second copy of the schema that could itself drift from ``migrations/``.
Idempotent re-registration is proved separately, against the same real
schema, since a fresh ``fresh_db()`` per test would otherwise hide it.

Reuses ``tests.migrations.db`` (Track AC's real-schema/adapter machinery)
rather than re-deriving a second SQLite shim — CLAUDE.md's "one shared
... package" rule applies to test infrastructure that proves a shared
invariant just as much as to production code.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from intake.registrar import _row_from_validated, register_manifest  # noqa: E402
from intake.manifest import load_and_validate  # noqa: E402
from tests.intake.manifest_fixtures import manifest_dict, write_manifest  # noqa: E402
from tests.migrations.db import SQLiteSupabaseClient, fresh_db  # noqa: E402

TABLE = "tributes"


def column_info(conn: sqlite3.Connection, table: str) -> "dict[str, dict[str, Any]]":
    """``PRAGMA table_info`` as a dict keyed by column name.

    Read directly from the applied schema every time a test needs it — never
    cached into a second hardcoded list, which is exactly the kind of drift
    this track exists to catch.
    """
    info: "dict[str, dict[str, Any]]" = {}
    for row in conn.execute(f"PRAGMA table_info({table})"):
        info[row["name"]] = {
            "type": (row["type"] or "").upper(),
            "notnull": bool(row["notnull"]),
            "pk": bool(row["pk"]),
            "has_default": row["dflt_value"] is not None,
        }
    return info


def mandatory_columns(info: "dict[str, dict[str, Any]]") -> "set[str]":
    """Columns the schema demands a value for, with no default to fall back on.

    This is NOT simply ``notnull`` columns: SQLite only treats
    ``PRIMARY KEY`` as implying ``NOT NULL`` for the ``INTEGER PRIMARY KEY``
    special case (the rowid alias) — a ``TEXT PRIMARY KEY`` column, like
    ``tributes.id``, accepts NULL unless ``NOT NULL`` is also written
    explicitly (migrations/0003_tributes_id_not_null.sql fixes exactly this
    for ``id``). Either way, a primary key column with no default is
    functionally mandatory, so both ``notnull`` and ``pk`` columns (minus any
    that carry a default) count here.
    """
    return {
        name
        for name, meta in info.items()
        if not meta["has_default"] and (meta["notnull"] or meta["pk"])
    }


def _value_matches_affinity(value: Any, declared_type: str) -> bool:
    """Is ``value`` an acceptable Python type for ``declared_type``'s affinity?

    Mirrors how both the real ``supabase-py`` client and the
    ``SQLiteSupabaseClient`` adapter actually write a value: JSON-serializable
    structures (``dict``/``list``) are valid for a TEXT/jsonb column because
    they are JSON-encoded on write, not because the raw Python type matches
    the declared SQL type. ``bool`` is checked before ``int`` because
    ``isinstance(True, int)`` is true in Python and would otherwise let a
    boolean masquerade as a valid INTEGER value.
    """
    if value is None:
        return True  # nullability is a separate check (mandatory_columns)
    if isinstance(value, bool):
        return "INT" in declared_type
    if "INT" in declared_type:
        return isinstance(value, int)
    if "REAL" in declared_type or "FLOA" in declared_type or "DOUB" in declared_type:
        return isinstance(value, (int, float))
    if "TEXT" in declared_type or "CHAR" in declared_type or "CLOB" in declared_type:
        return isinstance(value, (str, dict, list))
    return True  # no declared affinity (e.g. BLOB) — nothing to check here


@pytest.fixture
def conn():
    return fresh_db()


@pytest.fixture
def schema(conn):
    return column_info(conn, TABLE)


def _intake_row(tmp_path: Path, **overrides: Any) -> "dict[str, Any]":
    """The exact row ``intake.registrar`` builds for a write, via the real
    production function — not a reimplementation of its field mapping."""
    path = write_manifest(tmp_path, manifest_dict(**overrides))
    validated = load_and_validate(path)
    return _row_from_validated(validated)


def test_every_column_intake_writes_exists_in_the_migrated_schema(tmp_path, schema):
    row = _intake_row(tmp_path)
    unknown = set(row) - set(schema)
    assert not unknown, f"intake writes columns the migrated schema does not have: {unknown}"


def test_intake_supplies_every_mandatory_column(tmp_path, schema):
    row = _intake_row(tmp_path)
    required = mandatory_columns(schema)
    missing = {c for c in required if c not in row or row[c] is None}
    assert not missing, (
        f"schema demands a value for {missing} (NOT NULL or primary key, no default) "
        "but intake's row does not supply one"
    )


def test_intake_column_values_are_type_compatible_with_the_schema(tmp_path, schema):
    # capacity_estimate_usd defaults to None in the shared fixture; also
    # exercise the REAL numeric case so the REAL-affinity branch is proven,
    # not just its None-is-always-fine escape hatch.
    for row in (_intake_row(tmp_path), _intake_row(tmp_path, capacity_estimate_usd=125000.5)):
        for column, value in row.items():
            declared = schema[column]["type"]
            assert _value_matches_affinity(value, declared), (
                f"{column}={value!r} ({type(value).__name__}) is not compatible with "
                f"the schema's declared type {declared!r}"
            )


def test_idempotent_reregistration_holds_against_the_real_schema(tmp_path):
    path = write_manifest(tmp_path, manifest_dict())
    client = SQLiteSupabaseClient(fresh_db())

    first = register_manifest(path, client)
    second = register_manifest(path, client)
    third = register_manifest(path, client)

    rows = client.table("tributes").select("*").execute().data
    assert len(rows) == 1
    assert first["id"] == second["id"] == third["id"] == rows[0]["id"]


def test_tributes_id_cannot_be_null_on_the_migrated_schema(conn):
    """Proves the migrations/0003 fix: before it, a TEXT PRIMARY KEY in
    SQLite silently accepted NULL (unlike Postgres, where PRIMARY KEY always
    implies NOT NULL) — this asserts the SQLite mirror is no longer looser
    than the live Postgres schema it mirrors."""
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "insert into tributes (name, district, family, author, mechanism, manifest_path) "
            "values ('n', 'D1', 'carry', 'human', ?, 'tributes/x.md')",
            ("x" * 200,),
        )
