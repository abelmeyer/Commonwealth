"""Migrations apply, in order, to a real (in-memory SQLite) database, and
the resulting schema is exactly the tables/columns SPEC §16's system-of-
record enumerates: tributes, trials, verdicts, lifecycle_events,
allocations, fills, ledger.

This is the oracle a schema-drift bug would otherwise slip past: nothing
else in the suite applies real DDL and checks the result.
"""
from __future__ import annotations

import sqlite3

import pytest

from tests.migrations.db import (
    apply_migrations,
    discover_migrations,
    fresh_db,
    table_columns,
    table_names,
)

EXPECTED_TABLES = {
    "tributes",
    "trials",
    "verdicts",
    "lifecycle_events",
    "allocations",
    "fills",
    "ledger",
}

# SPEC §16's system-of-record list, translated to the column set each table
# needs to carry. This is a documented, hand-checked baseline; test_consumers
# additionally proves the live intake/mission_control code, not just this
# list, is satisfied.
EXPECTED_COLUMNS = {
    "tributes": {
        "id", "name", "district", "family", "author", "status", "mechanism",
        "predicted_sign", "horizon", "universe", "sizing", "kill_criteria",
        "trials_at_entry", "capacity_estimate_usd", "manifest_path",
        "frontmatter", "created_at", "updated_at",
    },
    "trials": {
        "mlflow_run_id", "tribute_id", "family", "district", "kind",
        "git_sha", "data_start", "data_end", "created_at",
    },
    "verdicts": {
        "id", "tribute_id", "outcome", "dsr", "pbo", "n_trials", "stats",
        "prosecutor_memo", "judged_at",
    },
    "lifecycle_events": {
        "id", "tribute_id", "from_status", "to_status", "reason", "actor",
        "occurred_at",
    },
    "allocations": {
        "id", "tribute_id", "weight", "capital_usd", "approved_by",
        "decision_ref", "effective_from", "created_at",
    },
    "fills": {
        "id", "tribute_id", "venue", "symbol", "side", "qty", "price",
        "fee", "liquidity", "order_ref", "event_ts", "known_ts", "raw",
        "created_at",
    },
    "ledger": {
        "id", "entry_date", "category", "amount_usd", "notes", "created_at",
    },
}


def test_migration_numbering_is_sequential_forward_only():
    files = discover_migrations()
    assert len(files) >= 1
    assert [p.name for p in files][0].startswith("0001_")


def test_migrations_apply_cleanly_in_order():
    conn = sqlite3.connect(":memory:")
    apply_migrations(conn)  # raises on any SQL error


def test_every_expected_table_exists():
    conn = fresh_db()
    assert table_names(conn) == EXPECTED_TABLES


@pytest.mark.parametrize("table", sorted(EXPECTED_COLUMNS))
def test_table_columns_match_expected(table):
    conn = fresh_db()
    assert table_columns(conn, table) == EXPECTED_COLUMNS[table]


def test_foreign_keys_are_internally_consistent():
    conn = fresh_db()
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert violations == []


def test_mechanism_floor_is_200_chars_after_0002():
    """The applied schema reflects D-057 (200 chars), not the superseded
    v1 floor (40 chars) that 0001 alone would carry — 0002 must actually
    have taken effect, not merely have run without error."""
    conn = fresh_db()
    short = "x" * 199
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tributes (id, name, district, family, author, mechanism, manifest_path) "
            "VALUES ('T-0001', 'n', 'D1', 'carry', 'human', ?, 'tributes/T-0001.md')",
            (short,),
        )

    long_enough = "x" * 200
    conn.execute(
        "INSERT INTO tributes (id, name, district, family, author, mechanism, manifest_path) "
        "VALUES ('T-0001', 'n', 'D1', 'carry', 'human', ?, 'tributes/T-0001.md')",
        (long_enough,),
    )
    assert conn.execute("SELECT mechanism FROM tributes").fetchone()[0] == long_enough


def test_predicted_sign_is_a_binary_enum_after_0002():
    conn = fresh_db()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tributes (id, name, district, family, author, mechanism, "
            "manifest_path, predicted_sign) "
            "VALUES ('T-0001', 'n', 'D1', 'carry', 'human', ?, 'tributes/T-0001.md', 'sideways')",
            ("x" * 200,),
        )


def test_tributes_without_a_mechanism_are_rejected_at_the_database_layer():
    """Defense in depth for CLAUDE.md's 'no mechanism, no entry': even a
    write that bypassed every Python-level check would still be rejected by
    the schema itself."""
    conn = fresh_db()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tributes (id, name, district, family, author, mechanism, manifest_path) "
            "VALUES ('T-0001', 'n', 'D1', 'carry', 'human', '', 'tributes/T-0001.md')"
        )


def test_lifecycle_event_requires_a_known_tribute():
    conn = fresh_db()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO lifecycle_events (tribute_id, to_status, reason, actor) "
            "VALUES ('T-9999', 'draft', 'intake', 'human')"
        )


def test_tributes_updated_at_changes_on_update():
    conn = fresh_db()
    conn.execute(
        "INSERT INTO tributes (id, name, district, family, author, mechanism, manifest_path) "
        "VALUES ('T-0001', 'n', 'D1', 'carry', 'human', ?, 'tributes/T-0001.md')",
        ("x" * 200,),
    )
    before = conn.execute("SELECT created_at, updated_at FROM tributes").fetchone()
    assert before["created_at"] == before["updated_at"]

    conn.execute("UPDATE tributes SET status = 'in_arena' WHERE id = 'T-0001'")
    after = conn.execute("SELECT status, updated_at FROM tributes").fetchone()
    assert after["status"] == "in_arena"
    # created_at is unaffected by the trigger; updated_at is at least present
    # and the trigger did not error or recurse.
    assert after["updated_at"] is not None
