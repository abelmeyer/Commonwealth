"""The orchestration itself: order, halting, the counter, and the artifacts.

The acceptance suite proves the funnel reaches the right destinations. This
one proves the machinery around that is honest: that a stage which did not run
says so, that nothing is silently omitted from the record, that a Graveyard
entry always links a memo, and — the invariant with the widest blast radius —
that no result can exist which the trial counter did not see.
"""
from __future__ import annotations

import pytest

from funnel.disposition import Destination
from funnel.errors import TrialCounterUnavailable, UncountedTrialsError
from funnel.rehearsal import audit_response, honest_sweep, regime_failure_sweep
from funnel.stages import STAGE_ORDER, StageName, StageOutcome
from intake.errors import IntakeRejected
from tests.funnel.fakes import build_rig, make_registry


# --- order and completeness --------------------------------------------------


def test_every_stage_appears_exactly_once_in_spec_order(tmp_path):
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0601").run()
    assert tuple(s.stage for s in record.stages) == STAGE_ORDER


def test_a_halt_records_the_remaining_stages_as_skipped_with_the_reason(tmp_path):
    """A gauntlet that stopped at step 1 must not read like one that finished."""
    record = build_rig(
        tmp_path,
        sweep=honest_sweep(),
        tribute_id="T-0602",
        audit=audit_response(leakage="FAIL"),
    ).run()

    assert tuple(s.stage for s in record.stages) == STAGE_ORDER
    for stage in (StageName.SWEEP, StageName.GAUNTLET, StageName.PROSECUTION):
        result = record.stage(stage)
        assert result.outcome is StageOutcome.SKIPPED
        assert result.detail["halted_at"] == "audit"
        assert "leakage" in result.detail["halt_reason"]


def test_a_hard_fail_after_the_sweep_does_not_stop_the_pipeline(tmp_path):
    """RULES §7 wants the numbers; SPEC §7 wants a memo on the death record."""
    record = build_rig(tmp_path, sweep=regime_failure_sweep(), tribute_id="T-0603").run()

    assert record.stage(StageName.GAUNTLET).outcome is StageOutcome.FAILED
    assert record.stage(StageName.PROSECUTION).outcome is StageOutcome.FILED
    assert record.artifact("prosecution.memo").payload.startswith("# Prosecution")


def test_every_stage_names_the_binding_document_it_serves(tmp_path):
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0604").run()
    for result in record.stages:
        assert result.source, result.stage


# --- artifacts ---------------------------------------------------------------


def test_a_full_run_files_every_artifact_on_the_record(tmp_path):
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0605").run()
    assert {a.key for a in record.artifacts} == {
        "intake.manifest",
        "audit.checklist",
        "sweep.summary",
        "gamemaker.verdict",
        "gamemaker.verdict.memo",
        "gamemaker.dsr_returns",
        "attribution",
        "gamemaker.family_wise",
        "prosecution.filing",
        "prosecution.memo",
    }
    for artifact in record.artifacts:
        assert artifact.ref.startswith("artifacts/T-0605/")
        assert artifact.key in dict.fromkeys(
            k for s in record.stages for k in s.artifact_keys
        )


def test_a_death_before_the_prosecutor_still_links_a_memo(tmp_path):
    """SPEC §7's ``death.prosecutor_memo`` is required. A death with no
    statement of why is the one kind this project must never file."""
    record = build_rig(
        tmp_path,
        sweep=honest_sweep(),
        tribute_id="T-0606",
        audit=audit_response(lookahead="FAIL"),
    ).run()

    assert record.death.prosecutor_memo == record.artifact("kill.memo").ref
    memo = record.artifact("kill.memo").payload
    assert "graveyard" in memo and "lookahead" in memo
    assert "locked holdout was not read" in memo


# --- the counter -------------------------------------------------------------


def test_every_planned_cell_is_a_registered_trial(tmp_path):
    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0607")
    record = rig.run()

    assert record.n_trials_registered == 5
    assert record.trial_count_after - record.trial_count_before == 5
    assert {t.kind for t in record.trials} == {"sweep_cell"}
    # The counter is the authority for N, and the gauntlet read it from there.
    assert record.artifact("gamemaker.verdict").payload["n_trials"] == 5


def test_the_trial_counter_stamps_every_run_with_the_mandatory_tags(tmp_path):
    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0608")
    rig.run()
    for run in rig.mlflow.runs:
        assert run.data.tags["tribute_id"] == "T-0608"
        assert run.data.tags["kind"] == "sweep_cell"
        assert run.data.tags["family"] == "carry"
        assert run.data.tags["district"] == "D1"
        assert run.data.tags["git_sha"]


def test_an_unreadable_counter_stops_the_run_before_any_experiment(tmp_path):
    """CLAUDE.md: if MLflow is down, do not run experiments — fix MLflow first."""

    class DeadCounter:
        def trial_count(self, family=None, district=None):
            raise ConnectionError("MLflow unreachable")

        def register_trial(self, **_):  # pragma: no cover - must never be reached
            raise AssertionError("a trial was registered with the counter down")

    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0609")
    rig.funnel.registry = DeadCounter()
    with pytest.raises(TrialCounterUnavailable, match="sacred"):
        rig.run()


def test_a_sweep_whose_cells_bypassed_the_counter_is_refused(tmp_path):
    """The check that would catch a runner registering trials somewhere else."""

    class ElsewhereRegistering:
        """Registers into its own counter, so the funnel's never moves."""

        def __init__(self, inner):
            self._inner = inner

        def run(self):
            return self._inner.run()

        frames = None

    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0610")
    other_registry, _ = make_registry()
    rig.funnel.sweep_runner = ElsewhereRegistering(
        honest_sweep().runner(registry=other_registry, tribute_id="T-0610")
    )
    with pytest.raises(UncountedTrialsError, match="N did not see"):
        rig.run()


# --- intake ------------------------------------------------------------------


def test_a_manifest_without_a_mechanism_never_becomes_a_tribute(tmp_path):
    """"No mechanism, no entry" means exactly that — not "enters and dies"."""
    with pytest.raises(IntakeRejected) as excinfo:
        build_rig(
            tmp_path,
            sweep=honest_sweep(),
            tribute_id="T-0611",
            manifest={"mechanism": "Momentum works."},
        ).run()
    assert any("mechanism" in error for error in excinfo.value.errors)


def test_a_draft_transitions_through_in_arena_before_being_judged(tmp_path):
    record = build_rig(
        tmp_path, sweep=honest_sweep(), tribute_id="T-0612", manifest={"status": "draft"}
    ).run()
    assert [(t.from_status, t.to_status) for t in record.transitions] == [
        ("draft", "in_arena"),
        ("in_arena", "judged"),
    ]


# --- the prosecution seam ----------------------------------------------------


def test_a_dead_prosecutor_model_does_not_produce_a_clean_record(tmp_path):
    """A model outage must never quietly look like "a model reviewed this"."""
    from prosecutor.llm import RaisingLlmClient

    record = build_rig(
        tmp_path,
        sweep=regime_failure_sweep(),
        tribute_id="T-0613",
        prosecutor_client=RaisingLlmClient(),
    ).run()

    filing = record.artifact("prosecution.filing").payload
    assert filing["llm_consulted"] is False
    assert filing["llm_error"]
    # The deterministic prosecution still fired, and the tribute still froze.
    assert filing["charges"]
    assert record.disposition.destination is Destination.CRYO
