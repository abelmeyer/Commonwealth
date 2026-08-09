"""observatory.memo_generator: full-memo assembly, zero-history first.

CLAUDE.md / docs/parallel-tracks.md Track BC: "renders correctly with ZERO
history (the first quarter is mostly empty and must not look broken)" is
the acceptance bar for this module, so the empty-everything case is tested
first and most thoroughly, not treated as an afterthought.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from observatory.engine import RegimeReading
from observatory.memo_generator import generate_memo, quarter_label, spend_from_ledger, write_memo
from observatory.memo_records import PredicateGauge, TiltProposal

GENERATED_AT = pd.Timestamp("2026-08-09T00:00:00", tz="UTC")

EMPTY_SPEND = {"rows": [], "gate": {"gate_tripped": False, "latest_month": None}, "errors": []}


# --------------------------------------------------------------------------
# quarter_label
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "month, expected",
    [(1, "Q1"), (2, "Q1"), (3, "Q1"), (4, "Q2"), (6, "Q2"), (7, "Q3"), (9, "Q3"), (10, "Q4"), (12, "Q4")],
)
def test_quarter_label_derives_from_month(month, expected):
    ts = pd.Timestamp(year=2026, month=month, day=15, tz="UTC")
    assert quarter_label(ts) == f"2026-{expected}"


# --------------------------------------------------------------------------
# generate_memo — the zero-history case, front and center
# --------------------------------------------------------------------------


def test_zero_history_memo_is_a_complete_non_broken_document():
    text = generate_memo(generated_at=GENERATED_AT, spend_summary=EMPTY_SPEND)

    # Frontmatter is well-formed: opens and closes with the Dataview delimiter.
    assert text.startswith("---\n")
    assert text.count("---\n") >= 2

    # Every section is present even with nothing to report.
    for heading in (
        "# Quarterly top-down memo",
        "## World thesis & falsification milestones",
        "## Thesis-layer mapping",
        "## Regime history",
        "## Allocator tilt history",
        "## Spend",
        "## Cryochamber",
    ):
        assert heading in text, f"missing section: {heading}"

    # Nothing renders as a raw Python None/empty-object leak.
    assert "None" not in text
    assert "object at 0x" not in text


def test_zero_history_frontmatter_counts_are_all_zero_or_falsy():
    text = generate_memo(generated_at=GENERATED_AT, spend_summary=EMPTY_SPEND)
    fm = text.split("---\n")[1]
    assert "n_regime_readings: 0" in fm
    assert "n_tilt_proposals: 0" in fm
    assert "n_tilt_rotations: 0" in fm
    assert "n_cryo_predicates_tracked: 0" in fm
    assert "n_cryo_tripped: 0" in fm
    assert "n_cryo_near_tripping: 0" in fm
    assert "hardware_gate_tripped: false" in fm
    assert "current_regime: \n" in fm  # None renders empty, never the string "None"


def test_zero_history_memo_notes_no_llm_was_used():
    text = generate_memo(generated_at=GENERATED_AT, spend_summary=EMPTY_SPEND)
    assert "no LLM anywhere in this track" in text


def test_generate_memo_rejects_tz_naive_generated_at():
    with pytest.raises(ValueError, match="tz-aware"):
        generate_memo(generated_at=pd.Timestamp("2026-08-09"), spend_summary=EMPTY_SPEND)


def test_generate_memo_is_deterministic():
    a = generate_memo(generated_at=GENERATED_AT, spend_summary=EMPTY_SPEND)
    b = generate_memo(generated_at=GENERATED_AT, spend_summary=EMPTY_SPEND)
    assert a == b


# --------------------------------------------------------------------------
# generate_memo — populated inputs land in both frontmatter and body
# --------------------------------------------------------------------------


def _reading(label, confidence, as_of):
    return RegimeReading(
        as_of=as_of, label=label, confidence=confidence,
        features={"observatory.realized_vol": 0.06}, thresholds={"observatory.realized_vol": 0.05},
        explanation=f"{label}: confidence={confidence:.3f}",
    )


def test_populated_memo_reflects_every_input_in_frontmatter_and_body():
    regime_history = [
        _reading("calm", 0.1, GENERATED_AT - pd.Timedelta(days=10)),
        _reading("vol_spike", 0.8, GENERATED_AT - pd.Timedelta(days=1)),
    ]
    tilt_history = [
        TiltProposal(
            as_of="2026-08-01", effective_regime="vol_spike", candidate_regime="vol_spike",
            rotated=True, reason="rotating to 'vol_spike'", preregistration_ref="RULES Amendment 9",
            tilt_weights={"pod-a": 0.6, "pod-b": 0.4},
        )
    ]
    cryo_gauges = [
        PredicateGauge(tribute_id="T-0002", metric="maker_fee_tier", op="<=", threshold=0.0,
                        current=-0.001, proximity=1.0, tripped=True),
        PredicateGauge(tribute_id="T-0002", metric="spread_bps", op="<=", threshold=5.0,
                        current=6.0, proximity=0.8, tripped=False),
    ]
    spend_summary = {
        "rows": [
            {"month": "2026-08", "category": "llm_api", "total_usd": "150", "row_count": 4, "has_estimate": True},
        ],
        "gate": {
            "latest_month": "2026-08", "monthly_run_rate_usd": "150", "threshold_usd": "100",
            "consecutive_months_over_threshold": 1, "consecutive_months_required": 3, "gate_tripped": False,
        },
        "errors": [],
    }

    text = generate_memo(
        generated_at=GENERATED_AT,
        spend_summary=spend_summary,
        regime_history=regime_history,
        tilt_history=tilt_history,
        cryo_gauges=cryo_gauges,
    )
    fm = text.split("---\n")[1]

    assert "n_regime_readings: 2" in fm
    assert "current_regime: vol_spike" in fm  # last reading, not first
    assert "n_tilt_proposals: 1" in fm
    assert "n_tilt_rotations: 1" in fm
    assert "n_cryo_predicates_tracked: 2" in fm
    assert "n_cryo_tripped: 1" in fm
    assert "n_cryo_near_tripping: 1" in fm
    assert "spend_latest_month: 2026-08" in fm

    assert "vol_spike" in text
    assert "RULES Amendment 9" in text
    assert "T-0002" in text
    assert "150" in text


# --------------------------------------------------------------------------
# spend_from_ledger — the bursar re-export
# --------------------------------------------------------------------------


def test_spend_from_ledger_on_empty_directory_matches_bursar_empty_shape(tmp_path):
    summary = spend_from_ledger(tmp_path)
    assert summary["rows"] == []
    assert summary["errors"] == []
    assert summary["gate"]["gate_tripped"] is False
    memo_text = generate_memo(generated_at=GENERATED_AT, spend_summary=summary)
    assert "No ledger entries on record yet" in memo_text


def test_spend_from_ledger_on_real_repo_ledger_feeds_a_working_memo():
    ledger_dir = Path(__file__).resolve().parents[2] / "ledger"
    summary = spend_from_ledger(ledger_dir)
    text = generate_memo(generated_at=GENERATED_AT, spend_summary=summary)
    assert "## Spend" in text
    assert isinstance(summary["rows"], list)


# --------------------------------------------------------------------------
# write_memo — the thin I/O wrapper
# --------------------------------------------------------------------------


def test_write_memo_writes_the_rendered_text_to_disk(tmp_path):
    target = tmp_path / "memos" / "2026-Q3.md"
    written = write_memo(target, generated_at=GENERATED_AT, spend_summary=EMPTY_SPEND)
    assert written == target
    assert target.exists()
    on_disk = target.read_text(encoding="utf-8")
    assert on_disk == generate_memo(generated_at=GENERATED_AT, spend_summary=EMPTY_SPEND)
