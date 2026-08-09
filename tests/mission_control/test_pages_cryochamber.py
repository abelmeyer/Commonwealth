"""Cryochamber page: frozen tributes with live gauges of predicate proximity."""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.data import MissionControlReader  # noqa: E402
from mission_control.pages.cryochamber import (  # noqa: E402
    current_value,
    predicate_proximity,
    render,
    revival_predicates,
)
from tests.mission_control.fakes import FakeSupabaseClient  # noqa: E402

TRIBUTES = [
    {"id": "T-0003", "name": "Reversal Three", "district": "D1", "family": "reversal",
     "status": "cryo", "updated_at": "2026-08-02",
     "frontmatter": {"cryo": {
         "frozen": "2026-11-02",
         "reasons": ["fees_exceed_edge"],
         "revival_predicates": [
             {"metric": "maker_fee_tier", "op": "<=", "value": 0.0},
             {"metric": "median_spread_bps_30d", "op": "<", "value": 4.0},
         ],
         "current_values": {"maker_fee_tier": 0.01, "median_spread_bps_30d": 4.0},
     }}},
    {"id": "T-0005", "name": "No Predicate Five", "district": "D2", "family": "vol",
     "status": "cryo", "updated_at": "2026-08-06"},  # nothing recorded yet
    {"id": "T-0006", "name": "Unwired Six", "district": "D1", "family": "carry",
     "status": "cryo", "updated_at": "2026-08-07",
     "frontmatter": {"cryo": {"revival_predicates": [
         {"metric": "funding_sign_flip", "op": ">=", "value": 1.0},
     ]}}},  # predicate exists, Warden hasn't reported a reading yet
]


def _reader() -> MissionControlReader:
    return MissionControlReader(FakeSupabaseClient({"tributes": TRIBUTES}))


def test_revival_predicates_reads_frontmatter():
    predicates = revival_predicates(TRIBUTES[0])
    assert len(predicates) == 2
    assert predicates[0]["metric"] == "maker_fee_tier"


def test_revival_predicates_empty_when_not_recorded():
    assert revival_predicates(TRIBUTES[1]) == []


def test_current_value_reads_optional_map():
    assert current_value(TRIBUTES[0], "maker_fee_tier") == 0.01
    assert current_value(TRIBUTES[1], "maker_fee_tier") is None


def test_predicate_proximity_returns_none_without_a_current_reading():
    assert predicate_proximity("<=", 0.0, None) is None


def test_predicate_proximity_full_when_already_tripped():
    assert predicate_proximity("<=", 0.0, -0.5) == 1.0


def test_predicate_proximity_never_reports_1_0_unless_actually_tripped():
    # current == threshold under a strict `<` sits on the boundary but does
    # not trip it — the gauge must not claim 100% for a still-frozen tribute.
    assert predicate_proximity("<", 4.0, 4.0) < 1.0


def test_predicate_proximity_partial_when_close_but_not_tripped():
    proximity = predicate_proximity("<=", 0.0, 0.01)
    assert 0.0 < proximity < 1.0


def test_predicate_proximity_ignores_unknown_operator():
    assert predicate_proximity("!=", 1.0, 2.0) is None


def test_render_smoke(monkeypatch):
    import streamlit as st

    calls = []
    monkeypatch.setattr(st, "subheader", lambda *a, **k: calls.append("subheader"))
    monkeypatch.setattr(st, "caption", lambda *a, **k: calls.append(("caption", a)))
    monkeypatch.setattr(st, "markdown", lambda *a, **k: calls.append("markdown"))
    monkeypatch.setattr(st, "progress", lambda *a, **k: calls.append("progress"))

    class _Container:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(st, "container", lambda *a, **k: _Container())

    render(_reader())
    assert "subheader" in calls
    assert "progress" in calls  # T-0003's maker_fee_tier has a current reading
    not_live_wired = [
        entry[1][0] for entry in calls
        if isinstance(entry, tuple) and entry[0] == "caption" and "not live-wired" in entry[1][0]
    ]
    assert not_live_wired  # T-0005 has no predicates at all -> falls into the "no predicates" caption instead
