"""Tests for tools/lint_manifests.py (SPEC §7 tribute manifest schema)."""
from __future__ import annotations

import sys
from pathlib import Path
from textwrap import dedent

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools import lint_manifests as L  # noqa: E402

# A mechanism that actually answers SPEC §7's two questions — WHO pays us and
# WHY they keep doing it. The earlier fixture stopped at 191 chars and answered
# only the first, which is exactly what the D-057 floor is meant to catch.
VALID_MECHANISM = (
    "Funding-rate carry: levered long speculators dominate perp open interest, "
    "so shorts are paid to absorb that imbalance. They keep paying because "
    "leveraged directional exposure is worth more to them than the funding "
    "cost, and the structural demand for leverage does not mean-revert on the "
    "horizon we trade. We are the counterparty supplying that leverage."
)


def _manifest_dict(**overrides) -> dict:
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


def _write_manifest(tmp_path: Path, data: dict, filename: str = "T-0042.md") -> Path:
    import yaml as _yaml

    frontmatter = _yaml.safe_dump(data, default_flow_style=False, sort_keys=False)
    body = f"---\n{frontmatter}---\n\n(Free-form research notes.)\n"
    path = tmp_path / filename
    path.write_text(body, encoding="utf-8")
    return path


def test_valid_manifest_passes(tmp_path):
    path = _write_manifest(tmp_path, _manifest_dict())
    assert L.lint_file(path) == []


def test_missing_mechanism_rejected(tmp_path):
    data = _manifest_dict(mechanism="")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("mechanism" in e for e in errors)


def test_template_placeholder_mechanism_rejected(tmp_path):
    data = _manifest_dict(
        mechanism="One-paragraph economic mechanism: who pays us and why they "
        "keep doing it. REQUIRED. No mechanism, no entry."
    )
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("template placeholder" in e for e in errors)


def test_missing_kill_criteria_rejected(tmp_path):
    data = _manifest_dict(kill_criteria=[])
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("kill_criteria" in e for e in errors)


def test_bad_district_enum_rejected(tmp_path):
    data = _manifest_dict(district="D9")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("district" in e for e in errors)


def test_bad_family_enum_rejected(tmp_path):
    data = _manifest_dict(family="astrology")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("family" in e for e in errors)


def test_bad_status_enum_rejected(tmp_path):
    data = _manifest_dict(status="winning")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("status" in e for e in errors)


def test_bad_author_rejected(tmp_path):
    data = _manifest_dict(author="robot")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("author" in e for e in errors)


def test_mentor_author_accepted(tmp_path):
    data = _manifest_dict(author="mentor:mirofish")
    path = _write_manifest(tmp_path, data)
    assert L.lint_file(path) == []


def test_wrong_holdout_period_rejected(tmp_path):
    data = _manifest_dict(holdout_period="UNLOCKED")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("holdout_period" in e for e in errors)


def test_missing_required_field_rejected(tmp_path):
    data = _manifest_dict()
    del data["sizing"]
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("sizing" in e for e in errors)


def test_missing_frontmatter_rejected(tmp_path):
    path = tmp_path / "bad.md"
    path.write_text("no frontmatter here\n", encoding="utf-8")
    errors = L.lint_file(path)
    assert any("frontmatter" in e for e in errors)


def test_unclosed_frontmatter_rejected(tmp_path):
    path = tmp_path / "bad.md"
    path.write_text("---\nid: T-0001\n", encoding="utf-8")
    errors = L.lint_file(path)
    assert any("closed" in e for e in errors)


def test_cryo_status_requires_cryo_block(tmp_path):
    data = _manifest_dict(status="cryo")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("cryo" in e for e in errors)


def test_cryo_status_with_valid_block_passes(tmp_path):
    data = _manifest_dict(
        status="cryo",
        cryo={
            "frozen": "2026-11-02",
            "reasons": ["fees_exceed_edge"],
            "revival_predicates": [
                {"metric": "maker_fee_tier", "op": "<=", "value": 0.0},
            ],
        },
    )
    path = _write_manifest(tmp_path, data)
    assert L.lint_file(path) == []


def test_cryo_block_without_cryo_status_rejected(tmp_path):
    data = _manifest_dict(
        cryo={
            "frozen": "2026-11-02",
            "reasons": ["fees_exceed_edge"],
            "revival_predicates": [{"metric": "x", "op": "<", "value": 1}],
        }
    )
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("cryo" in e and "status" in e for e in errors)


def test_graveyard_requires_death_block_with_valid_cause(tmp_path):
    data = _manifest_dict(status="graveyard")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("death" in e for e in errors)


def test_graveyard_with_valid_death_block_passes(tmp_path):
    data = _manifest_dict(
        status="graveyard",
        death={"date": "2026-09-01", "cause": "pbo", "prosecutor_memo": "link://memo"},
    )
    path = _write_manifest(tmp_path, data)
    assert L.lint_file(path) == []


def test_graveyard_with_bad_cause_rejected(tmp_path):
    data = _manifest_dict(
        status="graveyard",
        death={"date": "2026-09-01", "cause": "bad_luck", "prosecutor_memo": "link://memo"},
    )
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("cause" in e for e in errors)


def test_bad_id_pattern_rejected(tmp_path):
    data = _manifest_dict(id="tribute-1")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("id" in e for e in errors)


def test_capacity_estimate_accepts_number(tmp_path):
    data = _manifest_dict(capacity_estimate_usd=50_000)
    path = _write_manifest(tmp_path, data)
    assert L.lint_file(path) == []


def test_capacity_estimate_rejects_string(tmp_path):
    data = _manifest_dict(capacity_estimate_usd="a lot")
    path = _write_manifest(tmp_path, data)
    errors = L.lint_file(path)
    assert any("capacity_estimate_usd" in e for e in errors)


def test_discover_manifests_explicit_paths(tmp_path):
    p1 = _write_manifest(tmp_path, _manifest_dict(), filename="a.md")
    result = L.discover_manifests([str(p1)])
    assert result == [p1]


def test_discover_manifests_defaults_to_empty_when_no_tributes_dir():
    # DEFAULT_GLOB_ROOT points at the repo's tributes/ dir; this worker's
    # charter never creates that directory, so absence must not be an error.
    result = L.discover_manifests([])
    assert result == [] or all(p.suffix == ".md" for p in result)


def test_main_exit_code_zero_when_no_manifests_found(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(L, "DEFAULT_GLOB_ROOT", tmp_path / "nonexistent")
    assert L.main([]) == 0


def test_main_exit_code_zero_for_valid_manifest(tmp_path):
    path = _write_manifest(tmp_path, _manifest_dict())
    assert L.main([str(path)]) == 0


def test_main_exit_code_one_for_invalid_manifest(tmp_path):
    path = _write_manifest(tmp_path, _manifest_dict(district="D9"))
    assert L.main([str(path)]) == 1


def test_main_exit_code_one_for_missing_file(tmp_path):
    assert L.main([str(tmp_path / "does-not-exist.md")]) == 1
