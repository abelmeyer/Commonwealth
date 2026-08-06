"""Shared manifest fixtures for the intake test suite."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

# Answers SPEC §7's two questions (who pays us, why they keep doing it) and
# clears the 200-char D-057 floor — same fixture shape as
# tests/tools/test_lint_manifests.py's VALID_MECHANISM.
VALID_MECHANISM = (
    "Funding-rate carry: levered long speculators dominate perp open interest, "
    "so shorts are paid to absorb that imbalance. They keep paying because "
    "leveraged directional exposure is worth more to them than the funding "
    "cost, and the structural demand for leverage does not mean-revert on the "
    "horizon we trade. We are the counterparty supplying that leverage."
)


def manifest_dict(**overrides: Any) -> "dict[str, Any]":
    base = {
        "id": "T-0042",
        "name": "funding_carry_xs_v2",
        "district": "D1",
        "family": "carry",
        "author": "human",
        "status": "draft",
        "created": "2026-08-14",
        "mechanism": VALID_MECHANISM,
        "predicted_sign": "positive",
        "horizon": "8h",
        "universe": "top100_perps",
        "entry_rules": "funding_rate > 90th pctile of trailing 30d",
        "exit_rules": "funding_rate < 50th pctile OR 8h elapsed",
        "sizing": "vol_target_10pct",
        "kill_criteria": [{"dsr_below": 0.0}, {"pbo_above": 0.5}, {"live_dd_pct": 8}],
        "holdout_period": "LOCKED",
        "trials_at_entry": 12,
        "capacity_estimate_usd": None,
    }
    base.update(overrides)
    return base


def write_manifest(tmp_path: Path, data: dict, filename: str = "T-0042.md") -> Path:
    frontmatter = yaml.safe_dump(data, default_flow_style=False, sort_keys=False)
    body = f"---\n{frontmatter}---\n\n(Free-form research notes.)\n"
    path = tmp_path / filename
    path.write_text(body, encoding="utf-8")
    return path
