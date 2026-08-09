"""MissionControlReader.trials() — the additive read helper backing the
Arena leaderboard's global trial counter (mission_control/pages/arena_leaderboard.py)."""
from __future__ import annotations

from mission_control.data import MissionControlReader
from tests.mission_control.fakes import FakeSupabaseClient

TRIALS = [
    {"mlflow_run_id": "run-1", "tribute_id": "T-0001", "created_at": "2026-08-01"},
    {"mlflow_run_id": "run-2", "tribute_id": "T-0002", "created_at": "2026-08-02"},
    {"mlflow_run_id": "run-3", "tribute_id": "T-0002", "created_at": "2026-08-03"},
]


def _reader() -> MissionControlReader:
    return MissionControlReader(FakeSupabaseClient({"trials": TRIALS}))


def test_trials_returns_all_rows_unfiltered():
    rows = _reader().trials()
    assert {r["mlflow_run_id"] for r in rows} == {"run-1", "run-2", "run-3"}


def test_trials_filters_by_tribute_id():
    rows = _reader().trials(tribute_id="T-0002")
    assert {r["mlflow_run_id"] for r in rows} == {"run-2", "run-3"}


def test_trials_empty_table_returns_empty_list():
    reader = MissionControlReader(FakeSupabaseClient({}))
    assert reader.trials() == []
