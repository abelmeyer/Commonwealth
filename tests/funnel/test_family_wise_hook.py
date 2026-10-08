"""D-186/D-199, pinned: the family-wise report is filed with every verdict and
can never change one.

White's Reality Check, Hansen's SPA and the Model Confidence Set are a second
answer to "is the best cell better than noise?" beside DSR/PBO. RULES §2's
bars stay the only gate (a binding use needs an amendment, D-133), so the
funnel files the report under the GAUNTLET stage that already ran — exactly
like D-177's attribution — and nothing it computes, or fails to compute, may
reach the verdict, the disposition or ``run()``.
"""
from __future__ import annotations

import json

import pytest

import funnel.runner as runner_module
from funnel.rehearsal import honest_sweep, overfit_sweep
from funnel.stages import StageName
from gamemaker.family_wise import FamilyWiseResult
from tests.funnel.fakes import build_rig

KEY = runner_module.FAMILY_WISE_ARTIFACT_KEY


def _run(tmp_path, tribute_id, *, sweep=None, with_store=False):
    rig = build_rig(
        tmp_path, sweep=sweep or honest_sweep(), tribute_id=tribute_id, with_store=with_store
    )
    return rig, rig.run()


def _decision(record):
    gauntlet = record.stage(StageName.GAUNTLET)
    return (
        record.disposition.to_dict(),
        record.final_status,
        record.graduation_blockers,
        record.holdout_status,
        gauntlet.outcome,
        gauntlet.summary,
        gauntlet.detail,
        record.artifact("gamemaker.verdict").payload,
    )


def test_the_report_is_filed_under_the_gauntlet_stage_not_as_a_stage(tmp_path):
    _, record = _run(tmp_path, "T-0991")
    artifact = record.artifact(KEY)
    assert artifact.stage is StageName.GAUNTLET
    assert KEY in record.stage(StageName.GAUNTLET).artifact_keys
    assert "FAMILY_WISE" not in StageName.__members__
    payload = artifact.payload
    assert payload["gate"] is False
    assert payload["tribute_id"] == "T-0991"
    assert "report-only, not a gate" in payload["rendered"]
    # Either real numbers, or an honest reason — never a silent blank.
    assert payload["available"] or payload["reason"]
    json.dumps(payload)  # storable as-is


def test_without_arch_the_artifact_says_not_available_and_why(tmp_path, monkeypatch):
    def _no_arch(sweep, **_):
        return FamilyWiseResult(
            tribute_id=sweep.tribute_id, available=False, reason="arch is not importable (test)"
        )

    monkeypatch.setattr(runner_module, "family_wise_report", _no_arch)
    _, record = _run(tmp_path, "T-0992")
    payload = record.artifact(KEY).payload
    assert payload["available"] is False
    assert "arch is not importable" in payload["reason"]
    assert "[NOT AVAILABLE]" in payload["rendered"]


@pytest.mark.parametrize("sweep_factory", [honest_sweep, overfit_sweep])
def test_a_failing_report_changes_nothing_about_the_verdict(tmp_path, monkeypatch, sweep_factory):
    _, clean = _run(tmp_path / "clean", "T-0993", sweep=sweep_factory())

    def _boom(*_a, **_k):
        raise RuntimeError("planted family-wise failure — must never surface")

    monkeypatch.setattr(runner_module, "family_wise_report", _boom)
    _, broken = _run(tmp_path / "broken", "T-0993", sweep=sweep_factory())

    assert _decision(broken) == _decision(clean)
    with pytest.raises(KeyError):
        broken.artifact(KEY)
    assert KEY not in broken.stage(StageName.GAUNTLET).artifact_keys


def test_a_report_that_would_reject_everything_still_changes_nothing(tmp_path, monkeypatch):
    """Report-only means report-only even when the report is damning."""
    _, clean = _run(tmp_path / "clean", "T-0994")

    def _damning(sweep, **_):
        return FamilyWiseResult(
            tribute_id=sweep.tribute_id, available=True, n_configs=5,
            reality_check_pvalue=1.0, spa_pvalue_lower=1.0, spa_pvalue_consistent=1.0,
            spa_pvalue_upper=1.0, mcs_90=(), mcs_95=(), n_bootstrap=10, seed=0,
        )

    monkeypatch.setattr(runner_module, "family_wise_report", _damning)
    _, damned = _run(tmp_path / "damned", "T-0994")
    assert _decision(damned) == _decision(clean)
    assert damned.artifact(KEY).payload["reality_check_pvalue"] == 1.0


def test_the_report_rides_in_the_filed_verdict_stats(tmp_path):
    rig, record = _run(tmp_path, "T-0995", with_store=True)
    rows = rig.supabase.rows("verdicts")
    assert len(rows) == 1
    assert rows[0]["stats"]["family_wise"] == record.artifact(KEY).payload


def test_with_arch_installed_the_report_carries_real_pvalues(tmp_path):
    pytest.importorskip("arch")
    _, record = _run(tmp_path, "T-0996")
    payload = record.artifact(KEY).payload
    assert payload["available"] is True, payload["reason"]
    for key in ("reality_check_pvalue", "spa_pvalue_lower", "spa_pvalue_consistent"):
        assert 0.0 <= payload[key] <= 1.0
