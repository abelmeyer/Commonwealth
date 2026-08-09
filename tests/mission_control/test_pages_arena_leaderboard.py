"""Arena leaderboard page: raw Sharpe next to DSR, global trial counter, dead visible."""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.data import MissionControlReader  # noqa: E402
from mission_control.pages.arena_leaderboard import (  # noqa: E402
    global_trial_count,
    latest_verdict_by_tribute,
    leaderboard_rows,
    raw_sharpe,
    render,
)
from tests.mission_control.fakes import FakeSupabaseClient  # noqa: E402

TRIBUTES = [
    {"id": "T-0001", "name": "Carry One", "district": "D1", "family": "carry",
     "status": "victor", "updated_at": "2026-08-01"},
    {"id": "T-0002", "name": "Momentum Two", "district": "D2", "family": "momentum",
     "status": "graveyard", "updated_at": "2026-08-03"},
    {"id": "T-0003", "name": "Reversal Three", "district": "D1", "family": "reversal",
     "status": "draft", "updated_at": "2026-08-04"},
]

VERDICTS = [
    {"id": 1, "tribute_id": "T-0001", "outcome": "victor", "dsr": 0.96, "pbo": 0.1,
     "n_trials": 42, "judged_at": "2026-08-01", "stats": {"raw_sharpe": 2.4}},
    {"id": 2, "tribute_id": "T-0002", "outcome": "graveyard", "dsr": 0.1, "pbo": 0.7,
     "n_trials": 50, "judged_at": "2026-08-02", "stats": {"raw_sharpe": 3.1}},
]

TRIALS = [
    {"mlflow_run_id": "run-1", "tribute_id": "T-0001", "created_at": "2026-08-01"},
    {"mlflow_run_id": "run-2", "tribute_id": "T-0002", "created_at": "2026-08-02"},
    {"mlflow_run_id": "run-3", "tribute_id": "T-0002", "created_at": "2026-08-02"},
]


def _reader() -> MissionControlReader:
    client = FakeSupabaseClient({"tributes": TRIBUTES, "verdicts": VERDICTS, "trials": TRIALS})
    return MissionControlReader(client)


def test_latest_verdict_by_tribute_picks_most_recent():
    latest = latest_verdict_by_tribute(VERDICTS)
    assert latest["T-0001"]["dsr"] == 0.96
    assert set(latest) == {"T-0001", "T-0002"}


def test_raw_sharpe_reads_stats_and_handles_missing():
    assert raw_sharpe(VERDICTS[0]) == 2.4
    assert raw_sharpe(None) is None
    assert raw_sharpe({"stats": {}}) is None


def test_leaderboard_rows_include_every_tribute_dead_and_undead_and_unjudged():
    rows = leaderboard_rows(TRIBUTES, VERDICTS)
    assert {r["id"] for r in rows} == {"T-0001", "T-0002", "T-0003"}
    by_id = {r["id"]: r for r in rows}
    assert by_id["T-0002"]["status"] == "graveyard"
    assert by_id["T-0002"]["raw_sharpe"] == 3.1
    assert by_id["T-0003"]["dsr"] is None  # unjudged tribute stays on the board


def test_leaderboard_rows_carry_both_raw_and_deflated_sharpe_together():
    rows = leaderboard_rows(TRIBUTES, VERDICTS)
    judged = [r for r in rows if r["dsr"] is not None]
    assert judged
    for row in judged:
        assert "raw_sharpe" in row
        assert "dsr" in row


def test_leaderboard_sorted_by_dsr_descending_unjudged_last():
    rows = leaderboard_rows(TRIBUTES, VERDICTS)
    assert [r["id"] for r in rows] == ["T-0001", "T-0002", "T-0003"]


def test_global_trial_count_counts_the_mirror_table():
    assert global_trial_count(TRIALS) == 3


def test_render_smoke(monkeypatch):
    """Exercises the Streamlit render path end to end against the fake client."""
    import streamlit as st

    calls = []
    monkeypatch.setattr(st, "subheader", lambda *a, **k: calls.append("subheader"))
    monkeypatch.setattr(st, "caption", lambda *a, **k: calls.append("caption"))
    monkeypatch.setattr(st, "metric", lambda *a, **k: calls.append("metric"))
    monkeypatch.setattr(st, "markdown", lambda *a, **k: calls.append("markdown"))

    class _Container:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class _Col:
        def metric(self, *a, **k):
            calls.append("col_metric")

    monkeypatch.setattr(st, "container", lambda *a, **k: _Container())
    monkeypatch.setattr(st, "columns", lambda n: tuple(_Col() for _ in range(n)))

    render(_reader())
    assert "subheader" in calls
