"""The D-098 exit hooks: evidenced proposals, and nothing applied.

Three families of test, matching the three things D-098 constrains:

1. **No invented thresholds.** Every policy field is required, there is no
   default policy anywhere in the module, and an incoherent policy is refused
   at construction.
2. **No transitions.** A proposal is a document. Turning it into a lifecycle
   record needs a named human, and even that only *builds* the record.
3. **The right exit for the right reason.** Graveyard/``shadow_refuted`` when
   nobody can state a condition; Cryochamber when somebody can, in the
   machine-checkable form the Warden needs.
"""
from __future__ import annotations

import inspect

import pytest

import bench.exit as exit_module
from bench.errors import ExitPolicyError, ExitProposalError
from bench.exit import (
    BENCH,
    RECOMMEND_CONTINUE,
    RECOMMEND_EXIT,
    RECOMMEND_INSUFFICIENT,
    RECOMMEND_REPROMOTION,
    SHADOW_REFUTED,
    ConditionalExplanation,
    ExitPolicy,
    ExitProposal,
    review_bench,
)
from bench.performance import shadow_performance
from lifecycle.cryo import CryoRecord
from lifecycle.graveyard import DeathRecord
from lifecycle.predicates import RevivalPredicate
from lifecycle.states import is_legal_transition, legal_next_statuses

from tests.bench.conftest import INSTRUMENT, TRIBUTE, a_policy, losing_days, make_day


def performance_of(days):
    return shadow_performance(days)


@pytest.fixture
def bleeding():
    """Eight days losing 200 each: comfortably under any exit ceiling a test sets."""
    return performance_of(losing_days(8, per_day=-200.0))


@pytest.fixture
def thriving():
    return performance_of(
        [make_day(f"2026-08-{3 + i:02d}", realized_pnl=200.0) for i in range(8)]
    )


@pytest.fixture
def conditional():
    return ConditionalExplanation(
        reason="costs_exceed_edge",
        predicates=(RevivalPredicate(metric="maker_fee_tier", op="<=", value=0.0),),
        stated_by="operator (test)",
        note="the edge survives at a lower fee tier",
    )


# ------------------------------------------------- 1. no invented thresholds


def test_the_module_ships_no_default_policy():
    """D-098: a threshold calibrated on zero shadow-trading data is invention.
    Checked against the live module, not against a reading of the source, so
    adding a convenience default fails a test rather than passing review."""
    assert exit_module.policies_defined_in_this_module() == ()


def test_every_policy_threshold_must_be_stated():
    """No field has a default except the free-text note. An operator whose
    policy predates a criterion must state a value rather than inherit a
    guess."""
    parameters = inspect.signature(ExitPolicy).parameters
    defaulted = [
        name for name, p in parameters.items() if p.default is not inspect.Parameter.empty
    ]

    assert defaulted == ["note"]


def test_a_policy_records_who_set_it_and_when():
    policy = a_policy()

    assert policy.set_by and policy.set_on == "2026-08-09"
    assert policy.as_record()["set_by"] == policy.set_by


@pytest.mark.parametrize(
    "overrides,message",
    [
        pytest.param({"min_shadow_days": 0}, "must be >= 1", id="zero_days"),
        pytest.param({"max_blocked_rate": 1.5}, r"in \[0, 1\]", id="rate_out_of_range"),
        pytest.param({"max_missing_days": -1}, "must be >= 0", id="negative_gaps"),
        pytest.param({"set_by": "  "}, "must name the human", id="anonymous"),
        pytest.param({"set_on": "yesterday"}, "ISO date", id="not_a_date"),
        pytest.param(
            {"net_pnl_ceiling": 0.0, "repromotion_net_pnl_floor": 0.0},
            "strictly below",
            id="no_band",
        ),
        pytest.param(
            {"net_pnl_ceiling": 500.0, "repromotion_net_pnl_floor": -500.0},
            "strictly below",
            id="inverted",
        ),
    ],
)
def test_an_incoherent_policy_is_refused(overrides, message):
    with pytest.raises(ExitPolicyError, match=message):
        a_policy(**overrides)


def test_review_requires_an_explicit_policy(bleeding):
    with pytest.raises(ExitPolicyError, match="no default"):
        review_bench(bleeding, None, reviewed_on="2026-08-09")


def test_review_reads_no_clock(bleeding):
    """``reviewed_on`` is required. A decision document is dated by the human
    who made the decision, not by whenever a process happened to run."""
    parameters = inspect.signature(review_bench).parameters

    assert parameters["reviewed_on"].default is inspect.Parameter.empty


# ------------------------------------------------------- 2. nothing applied


def test_a_proposal_changes_nothing(bleeding):
    review = review_bench(bleeding, a_policy(), reviewed_on="2026-08-09")

    assert review.recommendation == RECOMMEND_EXIT
    assert review.proposal.requires_human_decision is True
    assert review.action_taken.startswith("none")
    assert review.proposal.as_record()["applied"] is False
    assert "NOTHING HAS BEEN APPLIED" in " ".join(review.proposal.findings)


def test_a_proposal_cannot_claim_to_be_automatic(bleeding):
    with pytest.raises(ExitProposalError, match="requires_human_decision is True"):
        ExitProposal(
            tribute_id=TRIBUTE,
            proposed_on="2026-08-09",
            to_status="graveyard",
            cause=SHADOW_REFUTED,
            performance=bleeding,
            policy=a_policy(),
            findings=("something",),
            requires_human_decision=False,
        )


def test_building_the_lifecycle_record_needs_a_named_human(bleeding):
    proposal = review_bench(bleeding, a_policy(), reviewed_on="2026-08-09").proposal

    with pytest.raises(ExitProposalError, match="must name the human"):
        proposal.to_death_record(approved_by="", date="2026-08-09")

    record = proposal.to_death_record(approved_by="operator", date="2026-08-09")
    assert isinstance(record, DeathRecord)
    assert record.cause == SHADOW_REFUTED


def test_a_cryo_proposal_builds_a_cryo_record_with_its_predicates(bleeding, conditional):
    proposal = review_bench(
        bleeding, a_policy(), reviewed_on="2026-08-09", explanation=conditional
    ).proposal

    record = proposal.to_cryo_record(approved_by="operator", frozen="2026-08-09")

    assert isinstance(record, CryoRecord)
    assert record.reasons == ("costs_exceed_edge",)
    assert record.predicates == conditional.predicates


def test_a_proposal_will_not_build_the_record_it_is_not(bleeding, conditional):
    graveyard = review_bench(bleeding, a_policy(), reviewed_on="2026-08-09").proposal
    cryo = review_bench(
        bleeding, a_policy(), reviewed_on="2026-08-09", explanation=conditional
    ).proposal

    with pytest.raises(ExitProposalError, match="no CryoRecord to build"):
        graveyard.to_cryo_record(approved_by="operator", frozen="2026-08-09")
    with pytest.raises(ExitProposalError, match="no DeathRecord to build"):
        cryo.to_death_record(approved_by="operator", date="2026-08-09")


def test_the_package_defines_no_function_that_transitions_a_tribute():
    """``lifecycle.states.transition`` APPLIES a step; ``is_legal_transition``
    only checks one. This package imports the second and not the first."""
    source = inspect.getsource(exit_module)

    assert "is_legal_transition" in source
    assert "from lifecycle.states import transition" not in source
    assert "states.transition(" not in source


# --------------------------------------------- 3. the right exit, right reason


def test_a_bleeding_record_with_no_explanation_proposes_the_graveyard(bleeding):
    """SPEC §9: 'sustained shadow losses that the mechanism cannot explain
    away'. Nobody stated a condition, so nobody can explain it away."""
    review = review_bench(bleeding, a_policy(), reviewed_on="2026-08-09")

    assert review.proposes_exit
    assert review.proposal.to_status == "graveyard"
    assert review.proposal.cause == SHADOW_REFUTED
    assert review.proposal.explanation is None
    assert any("no conditional explanation was supplied" in f for f in review.proposal.findings)


def test_the_same_record_with_a_stated_condition_proposes_the_cryochamber(
    bleeding, conditional
):
    """The evidence is identical. What changed is that a human wrote down what
    would make this tribute worth running again, in the form the Warden can
    evaluate — which is the entire difference between conditional and permanent
    death (SPEC §9)."""
    review = review_bench(bleeding, a_policy(), reviewed_on="2026-08-09", explanation=conditional)

    assert review.proposal.to_status == "cryo"
    assert review.proposal.cause == "costs_exceed_edge"
    assert review.proposal.explanation is conditional


def test_an_explanation_never_manufactures_an_exit(thriving, conditional):
    """Supplying a conditional explanation changes WHICH exit is proposed. It
    must never create a proposal the evidence did not already support."""
    review = review_bench(thriving, a_policy(), reviewed_on="2026-08-09", explanation=conditional)

    assert review.recommendation == RECOMMEND_REPROMOTION
    assert review.proposal is None


def test_a_conditional_explanation_needs_a_checkable_condition():
    """A freeze whose thaw condition nobody can state is a Graveyard entry in a
    warmer coat — and ``lifecycle.cryo`` refuses it for the same reason."""
    with pytest.raises(ExitProposalError, match="at least one revival predicate"):
        ConditionalExplanation(reason="wrong_regime", predicates=(), stated_by="operator")


def test_a_conditional_explanation_must_name_a_taxonomy_cause():
    with pytest.raises(ExitProposalError, match="conditional-death causes"):
        ConditionalExplanation(
            reason="it_was_unlucky",
            predicates=(RevivalPredicate(metric="x", op=">", value=1.0),),
            stated_by="operator",
        )


def test_a_conditional_claim_has_an_author():
    with pytest.raises(ExitProposalError, match="stated_by must name the human"):
        ConditionalExplanation(
            reason="wrong_regime",
            predicates=(RevivalPredicate(metric="x", op=">", value=1.0),),
            stated_by="",
        )


def test_a_graveyard_proposal_may_not_borrow_a_gauntlet_cause(bleeding):
    """Leakage, a failed holdout and PBO are gauntlet findings. A shadow record
    cannot establish any of them, so ``shadow_refuted`` is the only Graveyard
    cause a Bench exit may carry."""
    with pytest.raises(ExitProposalError, match="has cause 'shadow_refuted'"):
        ExitProposal(
            tribute_id=TRIBUTE,
            proposed_on="2026-08-09",
            to_status="graveyard",
            cause="failed_holdout",
            performance=bleeding,
            policy=a_policy(),
            findings=("x",),
        )


def test_a_proposal_may_only_name_a_transition_the_state_machine_has(bleeding):
    assert legal_next_statuses(BENCH) == frozenset({"victor", "cryo", "graveyard"})

    with pytest.raises(ExitProposalError, match="not a legal lifecycle transition"):
        ExitProposal(
            tribute_id=TRIBUTE,
            proposed_on="2026-08-09",
            to_status="in_arena",
            cause=SHADOW_REFUTED,
            performance=bleeding,
            policy=a_policy(),
            findings=("x",),
        )


def test_a_status_that_does_not_exist_is_refused_as_this_packages_error(bleeding):
    with pytest.raises(ExitProposalError, match="unknown status"):
        ExitProposal(
            tribute_id=TRIBUTE,
            proposed_on="2026-08-09",
            to_status="retired",
            cause=SHADOW_REFUTED,
            performance=bleeding,
            policy=a_policy(),
            findings=("x",),
        )


def test_the_bench_exits_this_package_proposes_are_the_ones_spec_v1_4_added():
    assert is_legal_transition("bench", "cryo")
    assert is_legal_transition("bench", "graveyard")
    assert not is_legal_transition("graveyard", "bench")


def test_a_cryo_proposal_without_an_explanation_is_refused(bleeding):
    with pytest.raises(ExitProposalError, match="requires a ConditionalExplanation"):
        ExitProposal(
            tribute_id=TRIBUTE,
            proposed_on="2026-08-09",
            to_status="cryo",
            cause="wrong_regime",
            performance=bleeding,
            policy=a_policy(),
            findings=("x",),
        )


def test_a_graveyard_proposal_with_an_explanation_is_refused(bleeding, conditional):
    """If the failure can be explained by a condition, the exit is bench -> cryo.
    Carrying an explanation into a Graveyard proposal would be filing the
    argument for the softer exit under the harder one."""
    with pytest.raises(ExitProposalError, match="carries no conditional explanation"):
        ExitProposal(
            tribute_id=TRIBUTE,
            proposed_on="2026-08-09",
            to_status="graveyard",
            cause=SHADOW_REFUTED,
            performance=bleeding,
            policy=a_policy(),
            findings=("x",),
            explanation=conditional,
        )


# ------------------------------------------------------------ the four verdicts


def test_too_few_days_is_insufficient_evidence_not_a_verdict():
    """'Not enough evidence' and 'the evidence says keep going' are different
    facts: only the first is fixed by waiting."""
    performance = performance_of(losing_days(3, per_day=-500.0))

    review = review_bench(performance, a_policy(min_shadow_days=5), reviewed_on="2026-08-09")

    assert review.recommendation == RECOMMEND_INSUFFICIENT
    assert review.proposal is None
    assert any("only 3 shadow day(s)" in finding for finding in review.findings)


def test_a_record_with_holes_cannot_kill_a_tribute():
    days = losing_days(6, per_day=-500.0)
    days[2] = make_day(
        days[2].date,
        realized_pnl=-500.0,
        positions=((INSTRUMENT, 1.0),),
        marks=(),
        unmarked_instruments=(INSTRUMENT,),
    )

    review = review_bench(performance_of(days), a_policy(), reviewed_on="2026-08-09")

    assert review.recommendation == RECOMMEND_INSUFFICIENT
    assert any("unknown rather than zero" in finding for finding in review.findings)


def test_a_policy_may_allow_an_incomplete_record_through_and_it_is_flagged():
    days = losing_days(6, per_day=-500.0)
    days[2] = make_day(
        days[2].date,
        realized_pnl=-500.0,
        positions=((INSTRUMENT, 1.0),),
        marks=(),
        unmarked_instruments=(INSTRUMENT,),
    )

    review = review_bench(
        performance_of(days), a_policy(require_complete_marks=False), reviewed_on="2026-08-09"
    )

    assert review.recommendation == RECOMMEND_EXIT
    assert any("record is INCOMPLETE" in finding for finding in review.findings)


def test_a_gap_in_the_record_blocks_a_verdict():
    days = [make_day("2026-08-03", realized_pnl=-500.0), make_day("2026-08-09", realized_pnl=-500.0)]

    review = review_bench(performance_of(days), a_policy(min_shadow_days=2), reviewed_on="2026-08-09")

    assert review.recommendation == RECOMMEND_INSUFFICIENT
    assert any("no record at all" in finding for finding in review.findings)


def test_a_record_where_the_strategy_never_traded_measures_the_harness():
    days = [
        make_day(f"2026-08-{3 + i:02d}", orders_offered=0, orders_filled=0) for i in range(6)
    ]

    review = review_bench(performance_of(days), a_policy(), reviewed_on="2026-08-09")

    assert review.recommendation == RECOMMEND_INSUFFICIENT
    assert any("measures the harness" in finding for finding in review.findings)


def test_the_middle_band_is_continue_shadow_trading(bleeding):
    """A probation with no 'keep going' outcome is a verdict. The band between
    the exit ceiling and the re-promotion floor is what makes the Bench a
    probation."""
    performance = performance_of(losing_days(8, per_day=-10.0))

    review = review_bench(performance, a_policy(), reviewed_on="2026-08-09")

    assert review.recommendation == RECOMMEND_CONTINUE
    assert review.proposal is None
    assert any("argues for neither" in finding for finding in review.findings)


def test_a_favourable_record_supports_re_promotion_without_performing_it(thriving):
    review = review_bench(thriving, a_policy(), reviewed_on="2026-08-09")

    assert review.supports_repromotion
    assert review.proposal is None
    assert any("EVIDENCE FOR re-promotion" in finding for finding in review.findings)
    assert any("open methodology question" in finding for finding in review.findings)


def test_the_boundaries_are_inclusive_on_both_sides():
    """Exactly at the ceiling exits; exactly at the floor supports
    re-promotion. Stated as a test because 'at or below' in prose is where
    off-by-one lives."""
    policy = a_policy(net_pnl_ceiling=-500.0, repromotion_net_pnl_floor=500.0)
    at_ceiling = performance_of(losing_days(5, per_day=-100.0))
    at_floor = performance_of(
        [make_day(f"2026-08-{3 + i:02d}", realized_pnl=100.0) for i in range(5)]
    )

    assert review_bench(at_ceiling, policy, reviewed_on="2026-08-09").recommendation == RECOMMEND_EXIT
    assert (
        review_bench(at_floor, policy, reviewed_on="2026-08-09").recommendation
        == RECOMMEND_REPROMOTION
    )


def test_the_proposal_carries_the_evidence_and_the_policy_that_framed_it(bleeding):
    review = review_bench(bleeding, a_policy(), reviewed_on="2026-08-09")
    record = review.proposal.as_record()

    assert record["evidence"]["days"] == 8
    assert record["evidence"]["cumulative_net_pnl"] == pytest.approx(-1_600.0)
    assert record["policy"]["set_by"] == "operator (test fixture)"
    assert record["from_status"] == "bench"


def test_every_review_carries_findings_whatever_the_verdict(bleeding, thriving):
    for performance in (bleeding, thriving, performance_of(losing_days(2))):
        review = review_bench(performance, a_policy(), reviewed_on="2026-08-09")
        assert review.findings, review.recommendation
