"""Canned tribute/verdict rows: one victor, one cryo, one graveyard tribute.

Shapes match ``intake.registrar._row_from_validated`` (tributes) and
``gamemaker.verdict.Verdict.to_dict`` (verdicts) exactly, so these fixtures
double as documentation of the real payload this package consumes.
"""
from __future__ import annotations


def _dsr_gate(status: str, value: float, sharpe: float) -> dict:
    return {
        "gate": "dsr",
        "spec_step": 3,
        "status": status,
        "value": value,
        "comparison": f"DSR {value:.4f} vs bar 0.80",
        "reason": "",
        "threshold": {"statistic": "Deflated Sharpe Ratio", "rule": "DSR >= 0.80"},
        "detail": {"dsr": value, "sharpe": sharpe, "n_trials": 40},
    }


def _pbo_gate(status: str, value: float) -> dict:
    return {
        "gate": "pbo",
        "spec_step": 4,
        "status": status,
        "value": value,
        "comparison": f"PBO {value:.2f}",
        "reason": "",
        "threshold": {"statistic": "PBO", "rule": "PBO < 0.20"},
        "detail": {"pbo": value},
    }


VICTOR_TRIBUTE = {
    "id": "T-0001",
    "name": "funding_carry_xs_v2",
    "district": "D1",
    "family": "carry",
    "author": "human",
    "status": "victor",
    "mechanism": "Perp longs pay funding to shorts in persistent contango; we collect it.",
    "trials_at_entry": 12,
    "manifest_path": "tributes/T-0001.md",
    "frontmatter": {},
}

VICTOR_VERDICT = {
    "tribute_id": "T-0001",
    "status": "PASS",
    "disposition": "continues to SPEC §8 step 7 (Prosecutor)",
    "n_trials": 40,
    "holdout": "not run — locked until graduation",
    "graduation_blocked_by": ["SPEC §8 step 7 — Prosecutor"],
    "gates": [_dsr_gate("PASS", 0.91, 1.55), _pbo_gate("PASS", 0.11)],
    "judged_at": "2026-08-01T00:00:00Z",
}

CRYO_TRIBUTE = {
    "id": "T-0002",
    "name": "ofi_microstructure_d1",
    "district": "D1",
    "family": "microstructure",
    "author": "mentor:sonnet",
    "status": "cryo",
    "mechanism": "Order-flow imbalance predicts short-horizon drift before it is arbed away.",
    "trials_at_entry": 18,
    "manifest_path": "tributes/T-0002.md",
    "frontmatter": {
        "cryo": {
            "frozen": "2026-07-15",
            "reasons": ["costs_exceed_edge"],
            "revival_predicates": [
                {"metric": "maker_fee_tier", "op": "<=", "value": 0.0},
            ],
        }
    },
}

CRYO_VERDICT = {
    "tribute_id": "T-0002",
    "status": "FAIL",
    "disposition": "cryochamber — statistical failure at SPEC §8 steps 2-6",
    "n_trials": 40,
    "holdout": "not run — locked until graduation",
    "graduation_blocked_by": ["SPEC §8 step 7 — Prosecutor"],
    "gates": [_dsr_gate("FAIL", 0.42, 0.9), _pbo_gate("CONDITIONAL", 0.35)],
    "judged_at": "2026-07-15T00:00:00Z",
}

GRAVEYARD_TRIBUTE = {
    "id": "T-0003",
    "name": "residual_momentum_d2",
    "district": "D2",
    "family": "momentum",
    "author": "human",
    "status": "graveyard",
    "mechanism": "Cross-sectional residual momentum after factor-neutralization persists.",
    "trials_at_entry": 25,
    "manifest_path": "tributes/T-0003.md",
    "frontmatter": {
        "death": {
            "date": "2026-07-20",
            "cause": "pbo",
            "prosecutor_memo": "prosecutor/memos/T-0003.md",
        }
    },
}

GRAVEYARD_VERDICT = {
    "tribute_id": "T-0003",
    "status": "FAIL",
    "disposition": "graveyard — PBO > 0.5 is permanent death (SPEC §9), no revival",
    "n_trials": 40,
    "holdout": "not run — locked until graduation",
    "graduation_blocked_by": ["SPEC §8 step 7 — Prosecutor"],
    "gates": [_dsr_gate("FAIL", 0.10, 0.3), _pbo_gate("FAIL", 0.63)],
    "judged_at": "2026-07-20T00:00:00Z",
}

ALL_TRIBUTES = [VICTOR_TRIBUTE, CRYO_TRIBUTE, GRAVEYARD_TRIBUTE]
ALL_VERDICTS = [VICTOR_VERDICT, CRYO_VERDICT, GRAVEYARD_VERDICT]
