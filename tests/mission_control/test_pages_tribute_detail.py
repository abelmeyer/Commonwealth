"""Tribute detail page: manifest, verdict, gate table, prosecution and defense."""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.data import MissionControlReader  # noqa: E402
from mission_control.pages.tribute_detail import (  # noqa: E402
    gate_rows,
    latest_verdict,
    prosecution_and_defense,
    render,
)
from tests.mission_control.fakes import FakeSupabaseClient  # noqa: E402

TRIBUTES = [
    {"id": "T-0001", "name": "Carry One", "district": "D1", "family": "carry", "author": "human",
     "status": "judged", "mechanism": "Funding payers subsidize the carry side.",
     "predicted_sign": "positive", "horizon": "8h", "universe": "top100_perps",
     "sizing": "vol_target_10pct", "kill_criteria": {"dsr_below": 0.0}, "trials_at_entry": 12,
     "updated_at": "2026-08-01"},
]

VERDICTS = [
    {"id": 1, "tribute_id": "T-0001", "outcome": "victor", "dsr": 0.96, "pbo": 0.1,
     "n_trials": 42, "judged_at": "2026-08-01",
     "prosecutor_memo": "docs/prosecutor/T-0001.md",
     "stats": {
         "raw_sharpe": 2.4,
         "defense_memo": "docs/defense/T-0001.md",
         "gates": {
             "llm_audit": {"result": "PASS", "detail": "no lookahead flagged"},
             "regime_splits": {"result": "CONDITIONAL", "detail": "weak in 2022 deleveraging"},
         },
     }},
]


def _reader() -> MissionControlReader:
    client = FakeSupabaseClient({"tributes": TRIBUTES, "verdicts": VERDICTS})
    return MissionControlReader(client)


def test_latest_verdict_returns_none_when_unjudged():
    assert latest_verdict([]) is None


def test_latest_verdict_picks_most_recent():
    assert latest_verdict(VERDICTS)["dsr"] == 0.96


def test_gate_rows_covers_all_eight_spec_gates_in_order():
    rows = gate_rows(VERDICTS[0])
    assert [r["gate"] for r in rows] == [
        "LLM audit checklist", "Purged K-fold CV with embargo", "Deflated Sharpe Ratio",
        "Probability of Backtest Overfitting", "Regime splits", "Sensitivity surface (plateau)",
        "The Prosecutor", "Final holdout",
    ]


def test_gate_rows_uses_explicit_gate_result_when_present():
    rows = gate_rows(VERDICTS[0])
    llm_audit = next(r for r in rows if r["gate"] == "LLM audit checklist")
    assert llm_audit["result"] == "PASS"
    assert "lookahead" in llm_audit["detail"]


def test_gate_rows_falls_back_to_typed_dsr_pbo_when_gates_map_missing_them():
    rows = gate_rows(VERDICTS[0])
    dsr_row = next(r for r in rows if r["gate"] == "Deflated Sharpe Ratio")
    assert "0.96" in dsr_row["detail"]


def test_gate_rows_never_fabricates_a_result_for_missing_gate_data():
    rows = gate_rows(None)
    assert all(r["result"] == "—" for r in rows)
    assert all(r["detail"] == "—" for r in rows)


def test_prosecution_and_defense_reads_memo_and_stats():
    memos = prosecution_and_defense(VERDICTS[0])
    assert memos["prosecutor_memo"] == "docs/prosecutor/T-0001.md"
    assert memos["defense_memo"] == "docs/defense/T-0001.md"


def test_prosecution_and_defense_none_when_unjudged():
    memos = prosecution_and_defense(None)
    assert memos == {"prosecutor_memo": None, "defense_memo": None}


def test_render_smoke_known_and_unknown_tribute(monkeypatch):
    import streamlit as st

    calls = []
    for name in ("subheader", "caption", "markdown", "json", "warning"):
        monkeypatch.setattr(st, name, lambda *a, _n=name, **k: calls.append(_n))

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

    render(_reader(), "T-0001")
    assert "subheader" in calls

    calls.clear()
    render(_reader(), "T-9999")
    assert calls == ["warning"]
