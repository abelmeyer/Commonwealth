"""``dsr.json`` — RULES §2's standing DSR re-check (D-137's C22).

File-fed, not Supabase-fed: the source is the latest
``flows.dsr_recheck_flow`` artifact under ``data/flows/dsr_recheck/`` — the
same directory bench/reconcile persist theirs in. A missing ``data/flows/``
tree ("this machine has never run a standing loop") is ``unavailable``,
mirroring how ``build_tributes`` treats a missing ``tributes/`` directory; a
``data/flows/`` tree with no ``dsr_recheck`` artifact yet is honestly
``empty``.
"""
from __future__ import annotations

import json

from capitol.export.snapshots import ExportContext, build_dsr
from tests.capitol import _schema


def _ctx(root):
    return ExportContext(repo_root=root, offline=True)


def _schema_check(snapshot, schemas_dir):
    _schema.assert_valid(
        snapshot.to_object({"generated_at_utc": "2026-09-22T00:00:00Z", "git_sha": "abc", "git_dirty": False}),
        _schema.load_schema(schemas_dir, "dsr"),
        "dsr.json",
    )


def _write_artifact(root, *, status="live", note=None, rows=None):
    directory = root / "data" / "flows" / "dsr_recheck"
    directory.mkdir(parents=True)
    provenance = {"generated_at_utc": "2026-09-22T04:30:00Z", "source": "test", "status": status}
    if note:
        provenance["note"] = note
    envelope = {
        "schema_version": 1,
        "name": "dsr_recheck",
        "provenance": provenance,
        "data": {"rows": rows or []},
    }
    (directory / "2026-09-22T043000Z.json").write_text(json.dumps(envelope), encoding="utf-8")


def test_no_data_flows_directory_is_unavailable_not_empty(tmp_path, schemas_dir):
    """Never run here at all — 'we could not look', same as a missing
    tributes/ directory elsewhere in this exporter."""
    snapshot = build_dsr(_ctx(tmp_path))
    assert snapshot.status == "unavailable"
    assert snapshot.data == {"rows": []}
    assert "never run" in snapshot.note.lower()
    _schema_check(snapshot, schemas_dir)


def test_flows_directory_present_but_no_dsr_recheck_artifact_yet_is_empty(tmp_path, schemas_dir):
    (tmp_path / "data" / "flows").mkdir(parents=True)
    snapshot = build_dsr(_ctx(tmp_path))
    assert snapshot.status == "empty"
    assert snapshot.data == {"rows": []}
    assert "no dsr standing re-check has ever run" in snapshot.note.lower()
    _schema_check(snapshot, schemas_dir)


def test_an_artifact_with_no_rows_is_empty_with_its_own_note(tmp_path, schemas_dir):
    _write_artifact(tmp_path, status="empty", note="no tribute is currently judged/ALIVE")
    snapshot = build_dsr(_ctx(tmp_path))
    assert snapshot.status == "empty"
    assert snapshot.data == {"rows": []}
    _schema_check(snapshot, schemas_dir)


def test_an_unavailable_artifact_stays_unavailable(tmp_path, schemas_dir):
    _write_artifact(tmp_path, status="unavailable", note="trial counter unreachable")
    snapshot = build_dsr(_ctx(tmp_path))
    assert snapshot.status == "unavailable"
    assert snapshot.data == {"rows": []}
    _schema_check(snapshot, schemas_dir)


def test_a_live_artifact_projects_its_rows(tmp_path, schemas_dir):
    rows = [
        {
            "tribute_id": "T-0002",
            "status": "decayed",
            "family": "carry",
            "district": "D1",
            "n_at_judgment": 3,
            "dsr_at_judgment": 0.9101,
            "n_today": 40,
            "dsr_today": 0.6082,
            "still_clears": False,
            "frozen": True,
            "detail": "DSR decayed below 0.8 at N=40",
        }
    ]
    _write_artifact(tmp_path, status="live", rows=rows)

    snapshot = build_dsr(_ctx(tmp_path))

    assert snapshot.status == "live"
    assert snapshot.data == {"rows": rows}
    _schema_check(snapshot, schemas_dir)


def test_a_row_with_no_recompute_yet_omits_the_numeric_keys_never_nulls(tmp_path, schemas_dir):
    rows = [{"tribute_id": "T-0004", "status": "unreadable", "family": "momentum", "district": "D2"}]
    _write_artifact(tmp_path, status="live", rows=rows)

    snapshot = build_dsr(_ctx(tmp_path))

    row = snapshot.data["rows"][0]
    assert "dsr_today" not in row
    assert "still_clears" not in row
    _schema_check(snapshot, schemas_dir)


def test_a_corrupt_artifact_directory_is_unavailable_not_a_crash(tmp_path, schemas_dir, monkeypatch):
    (tmp_path / "data" / "flows").mkdir(parents=True)

    class _Boom:
        def __init__(self, root=None):
            raise RuntimeError("disk error")

    monkeypatch.setattr("flows.artifacts.ArtifactStore", _Boom)
    snapshot = build_dsr(_ctx(tmp_path))
    assert snapshot.status == "unavailable"
    _schema_check(snapshot, schemas_dir)
