"""D-010, pinned: factor attribution is a REPORT and never a verdict input.

Two things this file exists to catch, if either is ever true again:

1. ``funnel.stages.STAGE_ORDER`` — the funnel's stage list — silently grows
   an ATTRIBUTION stage or otherwise changes shape when this track's report
   is wired in. It must not: attribution is filed under the GAUNTLET stage
   that already ran, not a stage of its own (``funnel.runner
   ._file_attribution_report``).
2. A failing attribution computation reaches the verdict, the disposition,
   the gauntlet's own recorded outcome, or the funnel's `run()` at all. It
   must not, whatever breaks — an undersized D1 universe today, or an
   unrelated bug in this module tomorrow.
"""
from __future__ import annotations

from dataclasses import replace

import pytest

import funnel.runner as runner_module
from funnel.rehearsal import honest_sweep
from funnel.stages import STAGE_ORDER, StageName
from tests.funnel.fakes import build_rig

# ---------------------------------------------------------------------------
# 1. The stage list itself is pinned
# ---------------------------------------------------------------------------

#: The funnel's stage list, exactly as ``funnel.stages`` declares it (SPEC
#: §8 order). Attribution (SPEC §11) is deliberately absent: it has no
#: StageName, casts no stage outcome, and is filed under GAUNTLET instead.
EXPECTED_STAGE_ORDER = (
    StageName.INTAKE,
    StageName.DATA_INTEGRITY,
    StageName.AUDIT,
    StageName.SWEEP,
    StageName.GAUNTLET,
    StageName.PROSECUTION,
    StageName.VERDICT,
    StageName.LIFECYCLE,
)


def test_the_funnel_stage_list_is_unchanged_by_wiring_in_attribution():
    assert STAGE_ORDER == EXPECTED_STAGE_ORDER
    assert "ATTRIBUTION" not in StageName.__members__


# ---------------------------------------------------------------------------
# 2. A failing attribution cannot change what a clean run produces
# ---------------------------------------------------------------------------


def _run(tmp_path, tribute_id, *, monkeypatch=None, break_attribution=False):
    if break_attribution:
        assert monkeypatch is not None

        def _boom(*_args, **_kwargs):
            raise RuntimeError("planted attribution failure — must never surface")

        monkeypatch.setattr(runner_module, "run_after_verdict", _boom)

    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id=tribute_id)
    return rig.run()


def test_a_failing_attribution_leaves_the_verdict_and_disposition_identical(tmp_path, monkeypatch):
    clean = _run(tmp_path / "clean", "T-0701")
    broken = _run(tmp_path / "broken", "T-0702", monkeypatch=monkeypatch, break_attribution=True)

    # Same tribute_id text aside, the disposition, final status and
    # graduation blockers must read identically either way.
    assert broken.disposition.to_dict() == {
        **clean.disposition.to_dict(),
    }
    assert broken.final_status == clean.final_status
    assert broken.graduation_blockers == clean.graduation_blockers
    assert broken.holdout_status == clean.holdout_status


def test_a_failing_attribution_leaves_the_gauntlet_stage_result_identical(tmp_path, monkeypatch):
    clean = _run(tmp_path / "clean", "T-0703")
    broken = _run(tmp_path / "broken", "T-0704", monkeypatch=monkeypatch, break_attribution=True)

    clean_gauntlet = clean.stage(StageName.GAUNTLET)
    broken_gauntlet = broken.stage(StageName.GAUNTLET)

    assert broken_gauntlet.outcome == clean_gauntlet.outcome
    assert broken_gauntlet.summary == clean_gauntlet.summary
    assert broken_gauntlet.detail == clean_gauntlet.detail
    # The one field allowed to differ: the successful run filed one more
    # artifact under this stage than the broken one did.
    # ("gamemaker.dsr_returns" is the gauntlet's own D-198 artifact, filed
    # before attribution runs; "gamemaker.family_wise" is D-199's report,
    # filed after it — both present on the clean and broken runs alike.)
    assert clean_gauntlet.artifact_keys == (
        "gamemaker.verdict", "gamemaker.verdict.memo", "gamemaker.dsr_returns",
        "attribution", "gamemaker.family_wise",
    )
    assert broken_gauntlet.artifact_keys == (
        "gamemaker.verdict", "gamemaker.verdict.memo", "gamemaker.dsr_returns",
        "gamemaker.family_wise",
    )
    )


def test_a_failing_attribution_still_completes_the_run_and_files_no_attribution_artifact(tmp_path, monkeypatch):
    broken = _run(tmp_path, "T-0705", monkeypatch=monkeypatch, break_attribution=True)

    assert "attribution" not in {a.key for a in broken.artifacts}
    # Every other stage still ran to completion — a broken report does not
    # halt the pipeline (it does not even have the power to: it is not a
    # halting stage, and it is not called from anywhere halting reads).
    assert tuple(s.stage for s in broken.stages) == EXPECTED_STAGE_ORDER


def test_a_clean_run_files_the_attribution_artifact_under_the_gauntlet_stage(tmp_path):
    clean = _run(tmp_path, "T-0706")

    artifact = clean.artifact("attribution")
    assert artifact.stage is StageName.GAUNTLET
    assert artifact.ref == "artifacts/T-0706/attribution.json"
    # honest_sweep() runs through MatrixSweepRunner, whose fixture supplies no
    # recorded frames at all — so even a CLEAN run's attribution is expected
    # to report ran=False here (no universe to compute exposures from). The
    # point of this test is that it is filed and honest, not that it succeeds.
    assert artifact.payload["ran"] is False
    assert artifact.payload["error"]
