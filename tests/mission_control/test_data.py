"""MissionControlReader against a fake Supabase client — no live database.

Also enforces the read-only invariant (D-045/D-019/D-030): scans
``mission_control/data.py`` source for any write-capable Supabase method name
and fails if one appears anywhere in the file.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from mission_control.config import CredentialsNotConfigured, MissionControlConfig
from mission_control.data import MissionControlReader, build_client
from tests.mission_control.fakes import FakeSupabaseClient

TRIBUTES = [
    {"id": "T-0001", "name": "Carry One", "district": "D1", "family": "carry",
     "status": "victor", "updated_at": "2026-08-01"},
    {"id": "T-0002", "name": "Momentum Two", "district": "D2", "family": "momentum",
     "status": "graveyard", "updated_at": "2026-08-03"},
    {"id": "T-0003", "name": "Reversal Three", "district": "D1", "family": "reversal",
     "status": "cryo", "updated_at": "2026-08-02"},
]

VERDICTS = [
    {"id": 1, "tribute_id": "T-0001", "outcome": "victor", "dsr": 0.8, "pbo": 0.1,
     "n_trials": 42, "judged_at": "2026-08-01"},
    {"id": 2, "tribute_id": "T-0002", "outcome": "graveyard", "dsr": -0.2, "pbo": 0.7,
     "n_trials": 42, "judged_at": "2026-08-02"},
]

LIFECYCLE = [
    {"id": 1, "tribute_id": "T-0001", "from_status": "in_arena", "to_status": "victor",
     "reason": "beat deflated hurdle", "actor": "gamemaker", "occurred_at": "2026-08-01"},
    {"id": 2, "tribute_id": "T-0002", "from_status": "judged", "to_status": "graveyard",
     "reason": "DSR ~0", "actor": "gamemaker", "occurred_at": "2026-08-02"},
]

LEDGER = [
    {"id": 1, "entry_date": "2026-08-01", "category": "llm_api", "amount_usd": 12.5, "notes": None},
    {"id": 2, "entry_date": "2026-08-02", "category": "infra", "amount_usd": 8.0, "notes": "VPS"},
]


def _reader() -> MissionControlReader:
    client = FakeSupabaseClient({
        "tributes": TRIBUTES,
        "verdicts": VERDICTS,
        "lifecycle_events": LIFECYCLE,
        "ledger": LEDGER,
    })
    return MissionControlReader(client)


def test_tributes_returns_all_rows_unfiltered():
    rows = _reader().tributes()
    assert {r["id"] for r in rows} == {"T-0001", "T-0002", "T-0003"}


def test_tributes_filters_by_status():
    rows = _reader().tributes(status="graveyard")
    assert [r["id"] for r in rows] == ["T-0002"]


def test_tribute_returns_single_row_or_none():
    reader = _reader()
    assert reader.tribute("T-0001")["name"] == "Carry One"
    assert reader.tribute("T-9999") is None


def test_verdicts_filters_by_tribute_id():
    rows = _reader().verdicts(tribute_id="T-0002")
    assert len(rows) == 1
    assert rows[0]["outcome"] == "graveyard"
    assert rows[0]["n_trials"] == 42


def test_verdicts_all_carry_dsr_pbo_n_trials():
    rows = _reader().verdicts()
    for row in rows:
        assert "dsr" in row and "pbo" in row and "n_trials" in row


def test_lifecycle_events_filters_by_tribute_id():
    rows = _reader().lifecycle_events(tribute_id="T-0001")
    assert len(rows) == 1
    assert rows[0]["to_status"] == "victor"


def test_lifecycle_events_unfiltered_returns_all():
    assert len(_reader().lifecycle_events()) == 2


def test_graveyard_returns_only_graveyard_status():
    rows = _reader().graveyard()
    assert [r["id"] for r in rows] == ["T-0002"]
    assert all(r["status"] == "graveyard" for r in rows)


def test_cryochamber_returns_only_cryo_status():
    rows = _reader().cryochamber()
    assert [r["id"] for r in rows] == ["T-0003"]
    assert all(r["status"] == "cryo" for r in rows)


def test_ledger_returns_all_entries():
    rows = _reader().ledger()
    assert {r["id"] for r in rows} == {1, 2}


def test_empty_tables_return_empty_lists_not_errors():
    reader = MissionControlReader(FakeSupabaseClient({}))
    assert reader.tributes() == []
    assert reader.verdicts() == []
    assert reader.lifecycle_events() == []
    assert reader.graveyard() == []
    assert reader.cryochamber() == []
    assert reader.ledger() == []


def test_build_client_raises_before_importing_supabase_when_unconfigured(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_KEY", raising=False)
    with pytest.raises(CredentialsNotConfigured):
        build_client(MissionControlConfig(_env_file=None))


def test_config_reads_exact_supabase_env_var_names(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "service-role-key")
    config = MissionControlConfig(_env_file=None)
    assert config.supabase_url == "https://example.supabase.co"
    assert config.supabase_service_key == "service-role-key"


WRITE_METHOD_NAMES = ("insert", "update", "delete", "upsert", "rpc")


def test_data_module_contains_no_write_capable_supabase_calls():
    """The read-only invariant (D-045/D-019/D-030), enforced by inspecting the source.

    A structural regression here — someone adding a Supabase write call to
    this module — is exactly the failure mode D-045 rejects. This test makes
    that failure mode fail CI, not just code review.
    """
    source = Path("mission_control/data.py").read_text()
    for name in WRITE_METHOD_NAMES:
        assert f".{name}(" not in source, f"mission_control/data.py must never call .{name}()"
