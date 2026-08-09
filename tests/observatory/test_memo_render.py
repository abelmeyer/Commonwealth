"""observatory.memo_render: pure Markdown sections, zero-history included.

Every render_* function is exercised both empty (the first-quarter case,
which must render a valid, non-broken section rather than nothing) and
populated (where the honesty property matters: nothing handed in may be
silently dropped — mirrors tests/chronicle/test_render.py).
"""
from __future__ import annotations

import math

import pandas as pd
import pytest

from observatory.engine import RegimeReading
from observatory.memo_records import PredicateGauge, TiltProposal
from observatory.memo_render import (
    render_cryo_predicates,
    render_regime_history,
    render_spend,
    render_tilt_history,
    render_world_thesis_stub,
)

AS_OF = pd.Timestamp("2026-07-01T00:00:00", tz="UTC")


def _reading(label="calm", confidence=0.2, as_of=AS_OF):
    return RegimeReading(
        as_of=as_of,
        label=label,
        confidence=confidence,
        features={"observatory.realized_vol": 0.01, "observatory.funding_stress": float("nan")},
        thresholds={"observatory.realized_vol": 0.05, "observatory.funding_stress": -0.0005},
        explanation=f"{label}: confidence={confidence:.3f}",
    )


# --------------------------------------------------------------------------
# render_world_thesis_stub
# --------------------------------------------------------------------------


def test_world_thesis_stub_is_present_and_explains_why_it_is_empty():
    text = render_world_thesis_stub()
    assert "## World thesis & falsification milestones" in text
    assert "## Thesis-layer mapping" in text
    assert "no LLM" in text.lower() or "not generated" in text.lower()


# --------------------------------------------------------------------------
# render_regime_history
# --------------------------------------------------------------------------


def test_regime_history_zero_readings_renders_explanatory_stub_not_a_blank_section():
    text = render_regime_history([])
    assert "## Regime history" in text
    assert "No regime readings on record yet" in text


def test_regime_history_includes_every_reading_and_every_feature():
    readings = [_reading(label="calm"), _reading(label="vol_spike", confidence=0.9)]
    text = render_regime_history(readings)
    assert "calm" in text
    assert "vol_spike" in text
    assert "observatory.realized_vol" in text
    # NaN features must appear explicitly, not be silently omitted.
    assert "observatory.funding_stress" in text
    assert "NaN" in text


def test_regime_history_table_and_evidence_blocks_cover_all_readings():
    readings = [_reading(as_of=AS_OF + pd.Timedelta(hours=h)) for h in range(3)]
    text = render_regime_history(readings)
    assert text.count("| calm |") == 3
    assert text.count("**") >= 6  # one bold evidence header per reading, opened+closed


# --------------------------------------------------------------------------
# render_tilt_history
# --------------------------------------------------------------------------


def test_tilt_history_zero_proposals_renders_neutral_default_explanation():
    text = render_tilt_history([])
    assert "## Allocator tilt history" in text
    assert "No tilt proposals on record yet" in text
    assert "neutral" in text.lower()


def test_tilt_history_always_states_proposals_only():
    text = render_tilt_history([])
    assert "PROPOSAL" in text
    populated = render_tilt_history(
        [
            TiltProposal(
                as_of="2026-06-01", effective_regime="calm", candidate_regime="calm",
                rotated=False, reason="unchanged", preregistration_ref="none",
                tilt_weights={"pod-a": 1.0},
            )
        ]
    )
    assert "PROPOSAL" in populated
    assert "never apply automatically" in populated


def test_tilt_history_includes_every_proposal_and_its_weights():
    proposals = [
        TiltProposal(
            as_of=f"2026-0{i}-01", effective_regime="calm", candidate_regime="calm",
            rotated=(i == 2), reason=f"reason-{i}", preregistration_ref="RULES Amendment 1",
            tilt_weights={"pod-a": 0.1 * i, "pod-b": 1 - 0.1 * i},
        )
        for i in range(1, 4)
    ]
    text = render_tilt_history(proposals)
    for p in proposals:
        assert p.as_of in text
        assert p.reason in text
    assert "pod-a=0.2000" in text  # i=2 row


def test_tilt_history_reason_with_pipe_does_not_break_the_table():
    proposal = TiltProposal(
        as_of="2026-06-01", effective_regime="calm", candidate_regime="calm", rotated=False,
        reason="a | b", preregistration_ref="none", tilt_weights={},
    )
    text = render_tilt_history([proposal])
    assert "a \\| b" in text


# --------------------------------------------------------------------------
# render_spend
# --------------------------------------------------------------------------


def test_spend_zero_rows_renders_stub_but_still_states_the_gate():
    summary = {"rows": [], "gate": {"gate_tripped": False, "latest_month": None}, "errors": []}
    text = render_spend(summary)
    assert "No ledger entries on record yet" in text
    assert "not tripped" in text


def test_spend_includes_every_row_and_the_gate_verdict():
    summary = {
        "rows": [
            {"month": "2026-06", "category": "llm_api", "total_usd": "150", "row_count": 2, "has_estimate": True},
            {"month": "2026-07", "category": "infra", "total_usd": "6", "row_count": 1, "has_estimate": False},
        ],
        "gate": {
            "latest_month": "2026-07", "monthly_run_rate_usd": "150", "threshold_usd": "100",
            "consecutive_months_over_threshold": 3, "consecutive_months_required": 3, "gate_tripped": True,
        },
        "errors": [],
    }
    text = render_spend(summary)
    assert "2026-06" in text and "llm_api" in text and "150" in text
    assert "2026-07" in text and "infra" in text and "6" in text
    assert "TRIPPED" in text


def test_spend_never_drops_a_malformed_row_error():
    summary = {
        "rows": [],
        "gate": {"gate_tripped": False},
        "errors": [{"source_file": "ledger/2026-08.md", "line_no": 4, "reason": "unknown category 'x'"}],
    }
    text = render_spend(summary)
    assert "ledger/2026-08.md" in text
    assert "unknown category" in text


# --------------------------------------------------------------------------
# render_cryo_predicates
# --------------------------------------------------------------------------


def test_cryo_predicates_zero_gauges_renders_stub():
    text = render_cryo_predicates([])
    assert "## Cryochamber" in text
    assert "No Cryochamber predicates on record" in text


def test_cryo_predicates_groups_by_tribute_and_shows_satisfied_count():
    gauges = [
        PredicateGauge(tribute_id="T-0002", metric="maker_fee_tier", op="<=", threshold=0.0,
                        current=-0.001, proximity=1.0, tripped=True),
        PredicateGauge(tribute_id="T-0002", metric="spread_bps", op="<=", threshold=5.0,
                        current=6.0, proximity=0.8, tripped=False),
    ]
    text = render_cryo_predicates(gauges)
    assert "T-0002" in text
    assert "1/2 predicates satisfied" in text
    assert "TRIPPED" in text
    assert "near tripping" in text


def test_cryo_predicates_never_drops_a_far_from_tripping_row():
    gauges = [
        PredicateGauge(tribute_id="T-0002", metric="spread_bps", op="<=", threshold=5.0,
                        current=500.0, proximity=0.0, tripped=False),
    ]
    text = render_cryo_predicates(gauges, near_threshold=0.75)
    assert "spread_bps" in text
    assert "tracking" in text


def test_cryo_predicates_no_data_reading_is_rendered_not_hidden():
    gauges = [
        PredicateGauge(tribute_id="T-0002", metric="spread_bps", op="<=", threshold=5.0,
                        current=None, proximity=None, tripped=False),
    ]
    text = render_cryo_predicates(gauges)
    assert "spread_bps" in text
    assert "no data" in text


def test_cryo_predicates_covers_multiple_tributes():
    gauges = [
        PredicateGauge(tribute_id="T-0002", metric="m1", op="<=", threshold=0.0,
                        current=0.0, proximity=1.0, tripped=True),
        PredicateGauge(tribute_id="T-0009", metric="m2", op=">=", threshold=1.0,
                        current=0.5, proximity=0.5, tripped=False),
    ]
    text = render_cryo_predicates(gauges)
    assert "T-0002" in text
    assert "T-0009" in text
