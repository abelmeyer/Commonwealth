"""The claim this whole track exists to prove, in both directions.

A funnel that cannot kill is worse than none: it launders a bad tribute
through eight stages and hands back a clean-looking record. A funnel that
kills everything is worse still, because "it found the defect" then carries no
information at all. So every kill here has a **control** — the honest tribute,
built by the same generator, run through the same funnel, with the same
clients — and every kill is checked for the *right taxonomy cause*, not just
for being a kill.

Direction 1 — it kills, and names the right cause:

======================== ============================= ==========================
planted defect           where it is caught            SPEC §9 outcome
======================== ============================= ==========================
known_ts < event_ts      the data door, before any     graveyard · ``lookahead``
                         model or trial
audit FAIL on lookahead  SPEC §8 step 1                graveyard · ``lookahead``
IS winner = OOS loser    SPEC §8 step 4 (PBO > 0.5)    graveyard · ``pbo``
catastrophic regime      SPEC §8 step 5                cryo · ``wrong_regime``
audit FIX                SPEC §8 step 1                blocked — no transition
======================== ============================= ==========================

Direction 2 — it acquits, and still refuses to graduate: the honest tribute
ends ``judged`` with ``holdout: not run``, and SPEC §8 steps 1 and 7 are still
listed as graduation blockers on the record, because the artifact that applies
RULES §2 — the gauntlet's own Verdict — does not evaluate them and the funnel
does not edit that list.
"""
from __future__ import annotations

import pytest

from funnel.disposition import Destination
from funnel.rehearsal import (
    audit_response,
    clean_frames,
    honest_sweep,
    leaked_frames,
    overfit_sweep,
    regime_failure_sweep,
)
from funnel.stages import StageName, StageOutcome
from funnel.sweeps import ArenaSweepRunner
from sweep.grid import ParameterGrid
from tests.funnel.fakes import FIXED_DATE, build_rig
from tests.sweep.helpers import flat_cost_model, momentum_factory


def arena_runner_factory(frames):
    """A real Arena sweep over the given frames — the frame-based path."""

    def factory(registry, tribute_id):
        return ArenaSweepRunner(
            grid=ParameterGrid.from_axes({"lookback": [4, 6, 8]}),
            strategy_factory=momentum_factory,
            frames=frames,
            cost_model=flat_cost_model,
            registry=registry,
            tribute_id=tribute_id,
            family="carry",
            district="D1",
            git_sha="deadbee",
            label_horizon_bars=4,
            sweep_id="rehearsal",
        )

    return factory


def _gate(record, name):
    """One gate off the filed verdict artifact, by name rather than position."""
    gates = record.artifact("gamemaker.verdict").payload["gates"]
    return next(g for g in gates if g["gate"] == name)


# ===========================================================================
# Direction 1 — the funnel kills, with the right §9 cause
# ===========================================================================


def test_planted_lookahead_dies_in_the_graveyard(tmp_path):
    """A two-timestamp violation in the data is confirmed lookahead (SPEC §9).

    Caught by arithmetic at the data door: no model is consulted, no sweep
    cell is run, and — the part that matters for N — no trial is registered,
    because nothing was tried.
    """
    rig = build_rig(
        tmp_path,
        runner_factory=arena_runner_factory(leaked_frames()),
        tribute_id="T-0101",
    )
    record = rig.run()

    assert record.disposition.destination is Destination.GRAVEYARD
    assert record.disposition.cause == "lookahead"
    assert record.final_status == "graveyard"
    assert record.death is not None
    assert record.death.cause == "lookahead"
    assert record.death.date == FIXED_DATE
    # SPEC §7 requires a death record to link a memo. It died before the
    # Prosecutor, so the funnel wrote its own rather than leaving it blank.
    assert record.death.prosecutor_memo == "artifacts/T-0101/kill.memo.md"

    assert record.stage(StageName.DATA_INTEGRITY).outcome is StageOutcome.FAILED
    for stage in (StageName.AUDIT, StageName.SWEEP, StageName.GAUNTLET, StageName.PROSECUTION):
        assert record.stage(stage).outcome is StageOutcome.SKIPPED

    assert record.trials == ()
    assert record.trial_count_after == record.trial_count_before == 0
    assert rig.audit_client.prompts == []  # no model was asked anything


def test_clean_frames_clear_the_same_data_door(tmp_path):
    """The control for the check above: the identical generator, no leak.

    Without this, "the data door caught the leak" could just mean the data
    door rejects everything.
    """
    record = build_rig(
        tmp_path,
        runner_factory=arena_runner_factory(clean_frames()),
        tribute_id="T-0102",
    ).run()

    assert record.stage(StageName.DATA_INTEGRITY).outcome is StageOutcome.PASSED
    assert record.disposition.cause != "lookahead"
    assert record.stage(StageName.SWEEP).outcome is StageOutcome.PASSED


def test_audit_fail_on_lookahead_dies_in_the_graveyard(tmp_path):
    """SPEC §8 step 1's own hard fail, mapped through §9's permanent list."""
    record = build_rig(
        tmp_path,
        sweep=honest_sweep(),
        tribute_id="T-0103",
        audit=audit_response(lookahead="FAIL"),
    ).run()

    assert record.disposition.destination is Destination.GRAVEYARD
    assert record.disposition.cause == "lookahead"
    assert record.final_status == "graveyard"
    assert record.stage(StageName.AUDIT).outcome is StageOutcome.FAILED
    assert record.stage(StageName.SWEEP).outcome is StageOutcome.SKIPPED
    assert record.trials == ()


def test_audit_fix_blocks_without_killing(tmp_path):
    """A FIX is an unfinished repair, and §9 has no category for one.

    The tribute keeps the status it entered with: not dead, not judged, not
    quietly passed through either.
    """
    record = build_rig(
        tmp_path,
        sweep=honest_sweep(),
        tribute_id="T-0104",
        audit=audit_response(unrealistic_fills="FIX"),
    ).run()

    assert record.disposition.destination is Destination.BLOCKED
    assert record.disposition.cause is None
    assert record.final_status == record.entered_status == "in_arena"
    assert record.transitions == ()
    assert record.death is None and record.cryo is None
    assert record.stage(StageName.AUDIT).outcome is StageOutcome.BLOCKED


def test_planted_overfit_dies_in_the_graveyard_with_cause_pbo(tmp_path):
    """PBO > 0.5 is SPEC §9's one named permanent statistical death.

    The fixture is profitable in aggregate on purpose (see
    ``funnel.rehearsal.overfit_sweep``), so nothing about the headline number
    gives it away — only the statistic that examines the selection does.
    """
    record = build_rig(tmp_path, sweep=overfit_sweep(), tribute_id="T-0105").run()

    assert record.disposition.destination is Destination.GRAVEYARD
    assert record.disposition.cause == "pbo"
    assert record.final_status == "graveyard"
    assert record.disposition.pre_registered is True
    assert record.death.prosecutor_memo == "artifacts/T-0105/prosecution.memo.md"

    pbo = _gate(record, "pbo")
    assert pbo["status"] == "FAIL"
    assert pbo["value"] > 0.5

    # It died at the gauntlet, but step 7 still ran: a Graveyard entry needs a
    # prosecutor memo (SPEC §7) and RULES §7 wants the numbers reported.
    assert record.stage(StageName.PROSECUTION).outcome is StageOutcome.FILED
    assert "PBO_ABOVE_BAR" in record.artifact("prosecution.filing").payload[
        "unanswered_material_charges"
    ]


def test_planted_regime_failure_freezes_with_cause_wrong_regime(tmp_path):
    """A catastrophic regime is conditional death, not permanent (SPEC §9).

    Two of three regimes are profitable and every other statistic is strong,
    so a funnel that only fires on a bad headline number passes this one.
    """
    record = build_rig(tmp_path, sweep=regime_failure_sweep(), tribute_id="T-0106").run()

    assert record.disposition.destination is Destination.CRYO
    assert record.disposition.cause == "wrong_regime"
    assert record.final_status == "cryo"
    assert record.death is None
    assert record.cryo is not None
    assert record.cryo.frozen == FIXED_DATE
    assert record.cryo.reasons == ("wrong_regime",)
    # SPEC §7: a freeze without a machine-checkable thaw condition is a
    # Graveyard entry wearing a Cryochamber label.
    assert record.cryo.predicates
    assert record.disposition.detail["deciding_gate"] == "regimes"


def test_a_frozen_tribute_can_still_be_revived_but_a_buried_one_cannot(tmp_path):
    """The two destinations differ in the only way that matters (SPEC §9)."""
    from lifecycle.states import IllegalTransitionError, legal_next_statuses, transition

    frozen = build_rig(tmp_path, sweep=regime_failure_sweep(), tribute_id="T-0107").run()
    buried = build_rig(tmp_path, sweep=overfit_sweep(), tribute_id="T-0108").run()

    assert legal_next_statuses(frozen.final_status) == frozenset({"in_arena"})
    assert legal_next_statuses(buried.final_status) == frozenset()
    with pytest.raises(IllegalTransitionError):
        transition(buried.final_status, "in_arena")


@pytest.mark.parametrize("seed", [13, 17, 21, 29, 37])
def test_the_planted_defects_are_not_seed_fitted(tmp_path, seed):
    """The kills survive a change of seed, so they are the planted structure
    rather than one lucky draw."""
    overfit = build_rig(
        tmp_path, sweep=overfit_sweep(seed=seed), tribute_id="T-0201"
    ).run()
    assert (overfit.disposition.destination, overfit.disposition.cause) == (
        Destination.GRAVEYARD,
        "pbo",
    )

    regime = build_rig(
        tmp_path, sweep=regime_failure_sweep(seed=seed), tribute_id="T-0202"
    ).run()
    assert (regime.disposition.destination, regime.disposition.cause) == (
        Destination.CRYO,
        "wrong_regime",
    )

    honest = build_rig(tmp_path, sweep=honest_sweep(seed=seed), tribute_id="T-0203").run()
    assert honest.disposition.destination is Destination.JUDGED


# ===========================================================================
# Direction 2 — the funnel acquits, and still will not graduate
# ===========================================================================


def test_honest_tribute_ends_judged(tmp_path):
    """The control for every kill above, and half the acceptance criterion."""
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0301").run()

    assert record.disposition.destination is Destination.JUDGED
    assert record.disposition.cause is None
    assert record.final_status == "judged"
    assert record.death is None and record.cryo is None
    assert [t.to_status for t in record.transitions] == ["judged"]

    verdict = record.artifact("gamemaker.verdict").payload
    assert verdict["status"] == "PASS"
    assert all(gate["status"] == "PASS" for gate in verdict["gates"])


def test_honest_tribute_draws_no_charges(tmp_path):
    """If the Prosecutor charged this one too, "it named the defect" would be
    worth nothing on any of the fixtures above."""
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0302").run()
    filing = record.artifact("prosecution.filing").payload
    assert filing["charges"] == []
    assert filing["unanswered_material_charges"] == []


def test_honest_tribute_reports_holdout_not_run(tmp_path):
    """The other half of the acceptance criterion, on both artifacts."""
    from gamemaker.verdict import HOLDOUT_NOT_RUN

    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0303").run()

    assert record.holdout_status == HOLDOUT_NOT_RUN
    assert record.holdout_status.startswith("not run")
    assert record.artifact("gamemaker.verdict").payload["holdout"] == HOLDOUT_NOT_RUN
    assert record.to_dict()["holdout"] == HOLDOUT_NOT_RUN


def test_honest_tribute_still_lists_steps_1_and_7_as_graduation_blockers(tmp_path):
    """A clean run through the funnel is not a graduation, and says so.

    Steps 1 and 7 stay on the list even though this run passed both, because
    the artifact that applies RULES §2 — the gauntlet Verdict — does not
    evaluate them, and the funnel does not edit that list to reflect work it
    did elsewhere. The funnel's own evidence for steps 1 and 7 is filed beside
    the verdict (stage records, checklist, prosecution memo), never folded
    into it.
    """
    record = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0304").run()

    blockers = " | ".join(record.graduation_blockers)
    assert "step 1" in blockers
    assert "step 7" in blockers
    assert "step 8" in blockers and "locked holdout" in blockers
    assert record.can_graduate is False

    # ...and the funnel really did run both, cleanly.
    assert record.stage(StageName.AUDIT).outcome is StageOutcome.PASSED
    assert record.artifact("prosecution.filing").payload["charges"] == []


def test_no_funnel_run_can_graduate_a_tribute(tmp_path):
    """Across every fixture, in both directions: never ALIVE, never victor."""
    for name, sweep in (
        ("honest", honest_sweep()),
        ("regime", regime_failure_sweep()),
        ("overfit", overfit_sweep()),
    ):
        record = build_rig(tmp_path, sweep=sweep, tribute_id="T-0401").run()
        assert record.can_graduate is False, name
        assert record.final_status != "victor", name
        assert any("locked holdout" in b for b in record.graduation_blockers), name
