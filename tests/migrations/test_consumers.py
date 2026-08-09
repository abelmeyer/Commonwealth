"""Prove the migrated schema actually satisfies the real consumers —
``intake.registrar`` (writer) and ``mission_control.data`` (reader) —
unmodified, against a database built from ``migrations/*.sql``, not a copy
of their expectations.

This is the drift check the charter exists for: a hand-maintained fake
client (``tests/intake/fakes.py``, ``tests/mission_control/fakes.py``) can
accept a call shape a real schema would reject, or vice versa. Routing the
same production code through ``SQLiteSupabaseClient`` (backed by the actual
migrated tables) instead closes that gap.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from intake.errors import IntakeRejected  # noqa: E402
from intake.registrar import register_manifest  # noqa: E402
from mission_control.data import MissionControlReader, running_total_series  # noqa: E402
from tests.intake.manifest_fixtures import manifest_dict, write_manifest  # noqa: E402
from tests.migrations.db import SQLiteSupabaseClient, fresh_db  # noqa: E402


@pytest.fixture
def client():
    return SQLiteSupabaseClient(fresh_db())


def test_intake_registers_a_valid_manifest_against_the_real_schema(tmp_path, client):
    path = write_manifest(tmp_path, manifest_dict())

    row = register_manifest(path, client)

    assert row["id"] == "T-0042"
    assert row["mechanism"] == manifest_dict()["mechanism"]
    # frontmatter/kill_criteria round-trip through the JSON-encoded columns
    # and come back as the original Python structures, not JSON strings.
    assert row["frontmatter"]["entry_rules"] == manifest_dict()["entry_rules"]
    assert row["kill_criteria"] == manifest_dict()["kill_criteria"]


def test_intake_registration_is_idempotent_against_the_real_schema(tmp_path, client):
    path = write_manifest(tmp_path, manifest_dict())

    register_manifest(path, client)
    register_manifest(path, client)
    register_manifest(path, client)

    rows = client.table("tributes").select("*").execute().data
    assert len(rows) == 1


def test_manifest_without_mechanism_is_rejected_before_it_reaches_the_schema(tmp_path, client):
    path = write_manifest(tmp_path, manifest_dict(mechanism=""))

    with pytest.raises(IntakeRejected):
        register_manifest(path, client)

    rows = client.table("tributes").select("*").execute().data
    assert rows == []


def test_mission_control_reads_registered_tributes_back(tmp_path, client):
    write_manifest(tmp_path, manifest_dict(status="draft"))
    register_manifest(tmp_path / "T-0042.md", client)

    reader = MissionControlReader(client)

    roster = reader.tributes()
    assert [row["id"] for row in roster] == ["T-0042"]

    draft_only = reader.tributes(status="draft")
    assert len(draft_only) == 1
    assert reader.tributes(status="graveyard") == []

    single = reader.tribute("T-0042")
    assert single["name"] == manifest_dict()["name"]
    assert reader.tribute("T-9999") is None


def test_mission_control_reads_verdicts_lifecycle_and_ledger(tmp_path, client):
    write_manifest(tmp_path, manifest_dict())
    register_manifest(tmp_path / "T-0042.md", client)

    client.table("verdicts").insert(
        {
            "tribute_id": "T-0042",
            "outcome": "victor",
            "dsr": 0.97,
            "pbo": 0.1,
            "n_trials": 12,
            "stats": {"regime_2023": "pass"},
        }
    ).execute()
    client.table("lifecycle_events").insert(
        {
            "tribute_id": "T-0042",
            "to_status": "in_arena",
            "reason": "entered gauntlet",
            "actor": "human",
        }
    ).execute()
    client.table("ledger").insert(
        {"entry_date": "2026-08-01", "category": "llm_api", "amount_usd": 3.5}
    ).execute()
    client.table("ledger").insert(
        {"entry_date": "2026-08-02", "category": "infra", "amount_usd": 1.5}
    ).execute()

    reader = MissionControlReader(client)

    verdicts = reader.verdicts("T-0042")
    assert len(verdicts) == 1
    assert verdicts[0]["outcome"] == "victor"
    assert verdicts[0]["stats"]["regime_2023"] == "pass"

    events = reader.lifecycle_events("T-0042")
    assert len(events) == 1
    assert events[0]["to_status"] == "in_arena"

    ledger_rows = reader.ledger()
    assert len(ledger_rows) == 2
    series = running_total_series(ledger_rows)
    assert [round(point["running_total_usd"], 2) for point in series] == [3.5, 5.0]


def test_graveyard_and_cryochamber_filter_by_status(tmp_path, client):
    write_manifest(
        tmp_path,
        manifest_dict(
            id="T-0001",
            status="graveyard",
            death={"date": "2026-09-01", "cause": "pbo", "prosecutor_memo": "link://memo"},
        ),
        filename="T-0001.md",
    )
    register_manifest(tmp_path / "T-0001.md", client)
    write_manifest(
        tmp_path,
        manifest_dict(
            id="T-0002",
            status="cryo",
            cryo={
                "frozen": "2026-11-02",
                "reasons": ["fees_exceed_edge"],
                "revival_predicates": [{"metric": "maker_fee_tier", "op": "<=", "value": 0.0}],
            },
        ),
        filename="T-0002.md",
    )
    register_manifest(tmp_path / "T-0002.md", client)

    reader = MissionControlReader(client)

    assert [row["id"] for row in reader.graveyard()] == ["T-0001"]
    assert [row["id"] for row in reader.cryochamber()] == ["T-0002"]
