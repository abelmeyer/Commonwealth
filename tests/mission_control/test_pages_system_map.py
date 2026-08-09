"""System map (SPEC §15 landing page): near-tripping predicates and rendering.

Reuses ``tests/mission_control/fakes.py`` (the ``supabase-py`` chain fake)
so the page is exercised through the same
:class:`mission_control.data.MissionControlReader` every other page uses —
no bespoke double for this test.
"""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.data import MissionControlReader  # noqa: E402
from mission_control.pages.system_map import near_tripping_predicates, render  # noqa: E402
from tests.mission_control.fakes import FakeSupabaseClient  # noqa: E402


def test_near_tripping_predicates_filters_by_threshold():
    cryo_rows = [{
        "id": "t-1",
        "name": "Alpha",
        "frontmatter": {
            "cryo": {
                "revival_predicates": [
                    {"metric": "maker_fee_tier", "op": "<=", "value": 0.0},
                    {"metric": "spread_bps", "op": "<", "value": 5.0},
                ],
                "current_values": {"maker_fee_tier": -0.01, "spread_bps": 20.0},
            }
        },
    }]

    near = near_tripping_predicates(cryo_rows)

    assert len(near) == 1
    assert near[0]["metric"] == "maker_fee_tier"
    assert near[0]["proximity"] == 1.0


def test_near_tripping_predicates_excludes_unwired_metrics():
    """A predicate with no ``current_values`` entry must never appear —
    unknown is not a near-miss (mirrors the Cryochamber page's own rule)."""
    cryo_rows = [{
        "id": "t-1",
        "name": "Alpha",
        "frontmatter": {"cryo": {"revival_predicates": [{"metric": "spread_bps", "op": "<", "value": 5.0}]}},
    }]

    assert near_tripping_predicates(cryo_rows) == []


def test_near_tripping_predicates_sorted_descending():
    cryo_rows = [{
        "id": "t-1",
        "name": "Alpha",
        "frontmatter": {
            "cryo": {
                "revival_predicates": [
                    {"metric": "far", "op": "<=", "value": 100.0},
                    {"metric": "close", "op": "<=", "value": 0.0},
                ],
                "current_values": {"far": 105.0, "close": 0.01},
            }
        },
    }]

    near = near_tripping_predicates(cryo_rows)

    assert [p["metric"] for p in near] == ["close", "far"]


def test_render_smoke_over_a_fake_reader():
    client = FakeSupabaseClient({
        "tributes": [
            {"id": "t-1", "name": "Alpha", "status": "in_arena", "district": "d1", "family": "f1"},
            {
                "id": "t-2",
                "name": "Beta",
                "status": "cryo",
                "district": "d1",
                "family": "f1",
                "frontmatter": {
                    "cryo": {
                        "revival_predicates": [{"metric": "m", "op": "<=", "value": 0.0}],
                        "current_values": {"m": -0.01},
                    }
                },
            },
        ],
        "verdicts": [{
            "tribute_id": "t-1",
            "judged_at": "2026-08-01T00:00:00Z",
            "gates": [{"gate": "regimes", "status": "PASS", "detail": {"regimes": [{"regime": "calm", "sharpe": 1.0, "n_obs": 100}]}}],
        }],
        "trials": [{"id": "trial-1"}, {"id": "trial-2"}],
    })
    reader_ = MissionControlReader(client)

    render(reader_)  # must not raise
