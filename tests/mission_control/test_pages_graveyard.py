"""Graveyard page: filterable by cause of death, the screenshot page."""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.data import MissionControlReader  # noqa: E402
from mission_control.pages.graveyard import (  # noqa: E402
    cause_of_death,
    causes_present,
    filter_by_cause,
    render,
)
from tests.mission_control.fakes import FakeSupabaseClient  # noqa: E402

TRIBUTES = [
    {"id": "T-0001", "name": "Carry One", "district": "D1", "family": "carry", "status": "victor",
     "updated_at": "2026-08-01"},
    {"id": "T-0002", "name": "Momentum Two", "district": "D2", "family": "momentum",
     "status": "graveyard", "updated_at": "2026-08-03",
     "frontmatter": {"death": {"cause": "pbo", "date": "2026-08-02",
                                "prosecutor_memo": "docs/prosecutor/T-0002.md"}}},
    {"id": "T-0003", "name": "Reversal Three", "district": "D1", "family": "reversal",
     "status": "graveyard", "updated_at": "2026-08-04",
     "frontmatter": {"death": {"cause": "lookahead", "date": "2026-08-03"}}},
    {"id": "T-0004", "name": "No Mechanism Four", "district": "D1", "family": "event",
     "status": "graveyard", "updated_at": "2026-08-05"},  # no frontmatter recorded yet
]


def _reader() -> MissionControlReader:
    return MissionControlReader(FakeSupabaseClient({"tributes": TRIBUTES}))


def test_cause_of_death_reads_frontmatter():
    assert cause_of_death(TRIBUTES[1]) == "pbo"
    assert cause_of_death(TRIBUTES[2]) == "lookahead"


def test_cause_of_death_unknown_when_frontmatter_missing():
    assert cause_of_death(TRIBUTES[3]) == "unknown"


def test_causes_present_deduplicates_and_sorts():
    graveyard_rows = [t for t in TRIBUTES if t["status"] == "graveyard"]
    assert causes_present(graveyard_rows) == ["lookahead", "pbo", "unknown"]


def test_filter_by_cause_none_returns_everything():
    graveyard_rows = [t for t in TRIBUTES if t["status"] == "graveyard"]
    assert filter_by_cause(graveyard_rows, None) == graveyard_rows


def test_filter_by_cause_narrows_to_one_cause():
    graveyard_rows = [t for t in TRIBUTES if t["status"] == "graveyard"]
    filtered = filter_by_cause(graveyard_rows, "pbo")
    assert [t["id"] for t in filtered] == ["T-0002"]


def test_render_shows_all_dead_by_default(monkeypatch):
    import streamlit as st

    calls = []
    monkeypatch.setattr(st, "subheader", lambda *a, **k: calls.append("subheader"))
    monkeypatch.setattr(st, "caption", lambda *a, **k: calls.append(("caption", a)))
    monkeypatch.setattr(st, "markdown", lambda *a, **k: calls.append("markdown"))
    monkeypatch.setattr(st, "selectbox", lambda *a, **k: "all")

    class _Container:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(st, "container", lambda *a, **k: _Container())

    render(_reader())
    assert "subheader" in calls
    captions = [entry[1][0] for entry in calls if isinstance(entry, tuple) and entry[0] == "caption"]
    assert "3 of 3 tribute(s)" in captions
