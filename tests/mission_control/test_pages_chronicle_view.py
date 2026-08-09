"""Chronicle view page: the public research log, rendered live off real rows."""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.data import MissionControlReader  # noqa: E402
from mission_control.pages.chronicle_view import render  # noqa: E402
from tests.mission_control.fakes import FakeSupabaseClient  # noqa: E402


def test_render_smoke_covers_dead_and_undead_tributes():
    client = FakeSupabaseClient({
        "tributes": [
            {"id": "t-1", "name": "Alpha", "status": "graveyard", "district": "d1", "family": "f1",
             "death": {"cause": "leakage"}},
            {"id": "t-2", "name": "Beta", "status": "in_arena", "district": "d1", "family": "f1"},
        ],
        "verdicts": [{
            "tribute_id": "t-1",
            "disposition": "graveyard",
            "n_trials": 12,
            "holdout": "not run",
            "graduation_blocked_by": ["holdout"],
            "gates": [{"gate": "dsr", "status": "FAIL", "value": 0.1, "reason": "below threshold"}],
            "judged_at": "2026-08-01T00:00:00Z",
        }],
    })
    reader_ = MissionControlReader(client)

    render(reader_)  # must not raise, and must not skip the dead tribute
