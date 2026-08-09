"""The mapping from evidence onto SPEC §9's two lists, tested as a mapping.

The acceptance tests drive this through the whole funnel. These drive it
directly, because the properties that matter are properties of the *table*:
which failures kill, which only block, which are pre-registered, and — most
importantly — that the list of charges able to kill is closed. A mapping that
silently grew a new permanent-death entry would be invisible end-to-end and
obvious here.
"""
from __future__ import annotations

import pytest

from audits.checklist import CHECKS, CheckResult, CheckStatus, ChecklistReport
from funnel.disposition import (
    AUDIT_FATAL_CHECKS,
    CHARGE_DISPOSITIONS,
    CryoPolicy,
    Destination,
    Disposition,
    GATE_DISPOSITIONS,
    decide,
    from_audit,
    from_prosecution,
    from_verdict,
    graduation_blockers,
)
from funnel.errors import DispositionError
from lifecycle.predicates import RevivalPredicate
from lifecycle.taxonomy import CRYOCHAMBER_CAUSES, GRAVEYARD_CAUSES


# --- the record cannot carry a cause the taxonomy does not know -------------


def test_a_graveyard_disposition_needs_a_taxonomy_cause():
    with pytest.raises(DispositionError):
        Disposition(destination=Destination.GRAVEYARD, reason="x", rule="y")


def test_an_invented_cause_is_rejected():
    from lifecycle.taxonomy import UnknownCauseError

    with pytest.raises(UnknownCauseError):
        Disposition(
            destination=Destination.GRAVEYARD, reason="x", rule="y", cause="vibes"
        )


def test_judged_and_blocked_carry_no_cause():
    for destination in (Destination.JUDGED, Destination.BLOCKED):
        with pytest.raises(DispositionError):
            Disposition(destination=destination, reason="x", rule="y", cause="pbo")


def test_every_mapped_cause_is_in_the_right_taxonomy_list():
    """The tables cannot drift out of SPEC §9's two lists without failing here."""
    for _, destination, cause, _, _ in GATE_DISPOSITIONS:
        expected = GRAVEYARD_CAUSES if destination is Destination.GRAVEYARD else CRYOCHAMBER_CAUSES
        assert cause in expected
    for destination, cause, _, _ in CHARGE_DISPOSITIONS.values():
        expected = GRAVEYARD_CAUSES if destination is Destination.GRAVEYARD else CRYOCHAMBER_CAUSES
        assert cause in expected


# --- the step-1 audit --------------------------------------------------------


def _checklist(**statuses: str) -> ChecklistReport:
    results = tuple(
        CheckResult(check, CheckStatus(statuses.get(check, "PASS")), "detail")
        for check in CHECKS
    )
    return ChecklistReport(
        tribute_id="T-0001",
        results=results,
        passed=all(r.status is CheckStatus.PASS for r in results),
        raw_response="{}",
    )


def test_a_clean_checklist_maps_to_nothing():
    assert from_audit(_checklist()) is None


@pytest.mark.parametrize("check, cause", sorted(AUDIT_FATAL_CHECKS.items()))
def test_the_two_fatal_checks_bury(check, cause):
    disposition = from_audit(_checklist(**{check: "FAIL"}))
    assert disposition.destination is Destination.GRAVEYARD
    assert disposition.cause == cause


def test_a_fail_on_any_other_check_blocks_rather_than_burying():
    """§9's permanent list does not contain 'unrealistic fills'. Neither does this."""
    disposition = from_audit(_checklist(unrealistic_fills="FAIL"))
    assert disposition.destination is Destination.BLOCKED
    assert disposition.cause is None


def test_a_fix_blocks():
    assert from_audit(_checklist(too_few_trades="FIX")).destination is Destination.BLOCKED


def test_an_unparseable_response_blocks_rather_than_passing():
    """audits.checklist is fail-closed; the funnel must not undo that."""
    report = ChecklistReport(
        tribute_id="T-0001",
        results=tuple(
            CheckResult(check, CheckStatus.NOT_RUN, "response was not parseable")
            for check in CHECKS
        ),
        passed=False,
        raw_response="I cannot help with that.",
        parse_error="response was not valid JSON",
    )
    disposition = from_audit(report)
    assert disposition.destination is Destination.BLOCKED
    assert "NOT_RUN" in disposition.reason


# --- the gauntlet ------------------------------------------------------------


class _Gate:
    def __init__(self, gate, status, spec_step=3, pre_registered=True):
        from gamemaker.verdict import GateStatus, Threshold

        self.gate = gate
        self.status = GateStatus(status)
        self.spec_step = spec_step
        self.comparison = f"{gate} comparison"
        self.reason = ""
        self.threshold = Threshold(
            statistic=gate, rule="r", source="s", pre_registered=pre_registered
        )


class _Verdict:
    """Just enough Verdict surface for the mapping under test."""

    def __init__(self, *gates):
        from gamemaker.verdict import GateStatus, HOLDOUT_NOT_RUN, OUT_OF_SCOPE_CONDITIONS

        self.gates = gates
        self.n_trials = 7
        self.holdout_status = HOLDOUT_NOT_RUN
        self.graduation_blocked_by = OUT_OF_SCOPE_CONDITIONS
        self.status = GateStatus.FAIL if self.failed_gates else GateStatus.PASS
        self.disposition = "test"

    @property
    def failed_gates(self):
        from gamemaker.verdict import GateStatus

        return tuple(g for g in self.gates if g.status is GateStatus.FAIL)

    @property
    def unproven_gates(self):
        from gamemaker.verdict import GateStatus

        return tuple(
            g for g in self.gates if g.status in (GateStatus.CONDITIONAL, GateStatus.NOT_RUN)
        )

    def gate(self, name):
        return next(g for g in self.gates if g.gate == name)


def test_pbo_outranks_every_other_failing_gate():
    """SPEC §9 names PBO > 0.5 as permanent death; the others are conditional.

    When several gates fail at once, the tribute must not be merely frozen
    because a softer failure happened to be checked first.
    """
    verdict = _Verdict(
        _Gate("dsr", "FAIL"),
        _Gate("pbo", "FAIL", spec_step=4),
        _Gate("regimes", "FAIL", spec_step=5, pre_registered=False),
    )
    disposition = from_verdict(verdict)
    assert disposition.destination is Destination.GRAVEYARD
    assert disposition.cause == "pbo"


def test_a_conditional_or_not_run_gate_never_kills():
    verdict = _Verdict(_Gate("dsr", "CONDITIONAL"), _Gate("plateau", "NOT_RUN", spec_step=6))
    assert from_verdict(verdict) is None


def test_an_unmapped_failing_gate_blocks_rather_than_guessing_a_cause():
    disposition = from_verdict(_Verdict(_Gate("some_future_gate", "FAIL")))
    assert disposition.destination is Destination.BLOCKED
    assert disposition.detail["unmapped"] is True


# --- the prosecution ---------------------------------------------------------


class _Charge:
    def __init__(self, code):
        self.code = code
        self.claim = f"claim for {code}"
        self.citations = ()


class _Filing:
    def __init__(self, *codes):
        self._codes = codes
        self.llm_consulted = False
        self.llm_error = ""

    @property
    def unanswered_material_charges(self):
        return tuple(_Charge(c) for c in self._codes)


def test_an_unmapped_unanswered_charge_does_not_kill():
    """SPEC §8.7's stated consequence is 'no graduation', not death."""
    assert from_prosecution(_Filing("MECHANISM_DOES_NOT_EXPLAIN_EDGE")) is None
    assert from_prosecution(_Filing("MECHANISM_SIGN_MISMATCH")) is None
    assert from_prosecution(_Filing()) is None


def test_permanent_death_outranks_a_freeze_among_unanswered_charges():
    disposition = from_prosecution(_Filing("EDGE_INSIDE_COSTS", "MECHANISM_MISSING"))
    assert disposition.destination is Destination.GRAVEYARD
    assert disposition.cause == "no_mechanism"


def test_the_killing_charge_list_is_closed():
    """A regression guard on the one table that can bury a tribute on an argument.

    If a future charge code is added to CHARGE_DISPOSITIONS, this test forces
    the decision to be made deliberately rather than inherited.
    """
    assert set(CHARGE_DISPOSITIONS) == {
        "MECHANISM_MISSING",
        "MECHANISM_IS_TEMPLATE",
        "EDGE_INSIDE_COSTS",
        "CAPACITY_BELOW_INTENDED_SIZE",
        "SINGLE_REGIME_DEPENDENCE",
        "CATASTROPHIC_REGIME_LOSS",
        "INSUFFICIENT_SAMPLE",
        "DSR_BELOW_BAR",
    }
    permanent = {
        code for code, (d, *_) in CHARGE_DISPOSITIONS.items() if d is Destination.GRAVEYARD
    }
    assert permanent == {"MECHANISM_MISSING", "MECHANISM_IS_TEMPLATE"}


# --- the decision and the blockers ------------------------------------------


def test_earlier_evidence_outranks_later_evidence():
    """A confirmed step-1 defect is not overridden by a passing gauntlet."""
    disposition = decide(
        audit=_checklist(leakage="FAIL"),
        verdict=_Verdict(_Gate("pbo", "PASS", spec_step=4)),
    )
    assert disposition.cause == "leakage"


def test_deciding_without_a_verdict_is_refused():
    with pytest.raises(DispositionError, match="judged nothing"):
        decide(audit=_checklist())


def test_a_clean_run_is_judged_and_never_alive():
    verdict = _Verdict(_Gate("pbo", "PASS", spec_step=4))
    disposition = decide(audit=_checklist(), verdict=verdict)
    assert disposition.destination is Destination.JUDGED
    assert "not graduated" in disposition.reason


def test_the_gauntlets_own_blocker_list_survives_verbatim():
    """The funnel does not edit what the RULES §2 artifact says it certifies."""
    from gamemaker.verdict import OUT_OF_SCOPE_CONDITIONS

    verdict = _Verdict(_Gate("pbo", "PASS", spec_step=4))
    blockers = graduation_blockers(verdict, None, _checklist())
    assert blockers[: len(OUT_OF_SCOPE_CONDITIONS)] == OUT_OF_SCOPE_CONDITIONS


def test_unproven_gates_and_unanswered_charges_are_added_as_blockers():
    verdict = _Verdict(_Gate("plateau", "CONDITIONAL", spec_step=6))
    blockers = " | ".join(
        graduation_blockers(verdict, _Filing("HIDDEN_BETA"), _checklist(leakage="FIX"))
    )
    assert "plateau" in blockers
    assert "HIDDEN_BETA" in blockers
    assert "leakage=FIX" in blockers


# --- the freeze needs a thaw condition --------------------------------------


def test_every_cryo_cause_gets_at_least_one_predicate():
    policy = CryoPolicy()
    for cause in CRYOCHAMBER_CAUSES:
        assert policy.for_cause(cause)


def test_a_supplied_predicate_overrides_the_manual_review_default():
    policy = CryoPolicy(
        predicates={"wrong_regime": (RevivalPredicate("regime_is_bull", "==", 1.0),)}
    )
    assert policy.for_cause("wrong_regime")[0].metric == "regime_is_bull"
    assert policy.for_cause("insufficient_data")[0].metric == "manual_review_completed"


def test_a_policy_with_no_default_predicate_is_refused():
    with pytest.raises(DispositionError, match="Graveyard entry in disguise"):
        CryoPolicy(default=())
