"""The D-098 Bench exits: the package proposes, the operator disposes.

SPEC §9 (v1.4) gives a benched tribute two ways out other than re-promotion:

* **bench → cryo** when the failure is *conditional* — wrong regime, costs
  exceeding edge at current conditions — frozen with machine-checkable
  predicates like any other Cryochamber entry, revivable only through the full
  re-entry gauntlet.
* **bench → graveyard** with cause ``shadow_refuted`` when the shadow record
  *refutes* the edge: sustained shadow losses the mechanism cannot explain
  away, the live-data analogue of a failed holdout.

D-098 is equally explicit about what this module may **not** contain: "the
*policy* for taking them (shadow-performance thresholds, review cadence) ships
with the Bench shadow-trading implementation in Phase 6 and requires a human
decision per exit until then. Encoding a threshold today would be inventing a
number with zero shadow-trading data to calibrate it."

This module is that constraint made structural, in four ways:

1. **There is no default policy.** :class:`ExitPolicy` has no default on any
   threshold, and no module-level instance of one exists — constructing a
   review requires an operator to have written every number down, together with
   who wrote it and when (:attr:`ExitPolicy.set_by`, :attr:`ExitPolicy.set_on`,
   which travel into the proposal). ``tests/bench/test_exit.py`` asserts that
   no importable default exists, so "the package quietly picked 20 days and
   −$5,000" cannot become true by someone adding a convenience constant.
2. **Nothing here transitions anything.** There is no function in this package
   that returns a new status, writes a manifest, or calls
   ``lifecycle.states.transition``. ``lifecycle.states.is_legal_transition`` is
   used — to *check* that a proposal is even sayable — and that is the only
   contact with the state machine. ``tests/bench/test_no_capital_access.py``
   scans for the rest.
3. **A proposal is a document, not a trigger.** :class:`ExitProposal` carries
   the evidence, the policy that framed it, the findings, and
   ``requires_human_decision`` — which is validated to be True and cannot be
   constructed False. Turning it into a ``CryoRecord`` or a ``DeathRecord``
   requires a named human (``approved_by``), and even that only *builds* the
   record; applying it is somebody else's code, outside this package.
4. **The cryo/graveyard split turns on a falsifiable claim, not on a number.**
   See below, because it is the one real judgement call in this file.

## Which exit, and why it is decided this way

A P&L series cannot tell you whether a strategy failed *conditionally*. "Costs
exceeded the edge at the current fee tier" and "the edge was never there"
produce the same losing days. What distinguishes them is whether anybody can
state a condition that, if it changed, would make the strategy worth running
again — and state it in the machine-checkable form the Cryochamber already
demands (``lifecycle.cryo.CryoRecord`` refuses a freeze with no thaw
predicate, because "a freeze with no thaw condition can never re-enter the
Arena").

So: a Bench exit is proposed as **cryo** only when the reviewer supplies a
:class:`ConditionalExplanation` — a Cryochamber cause plus at least one
``RevivalPredicate``. With no such explanation, the proposal is **graveyard /
``shadow_refuted``**, which is exactly SPEC §9's wording ("sustained shadow
losses that the mechanism cannot explain away") read literally: *nobody could
write down what would explain it away.*

That makes the harsher exit the default, which is deliberate and is the
opposite of the usual instinct. Cryo is the *softer* outcome — it queues the
tribute for revival — so claiming it should require positive work, not silence.
And the safety cost of the harsh default is zero here, because no exit of
either kind happens without a human: the worst case is that an operator reads
a graveyard proposal and files a cryo record instead, which is the decision
they were always going to make.

## What a favourable record does and does not buy

:data:`RECOMMEND_REPROMOTION` means the shadow record clears the policy's
re-promotion floor. It is *evidence for* the ``bench -> victor`` transition,
never the transition itself, and this package does not perform it. Whether a
re-promoted tribute also re-runs any part of the gauntlet is a lifecycle
question SPEC §9 answers for revival (``cryo -> in_arena``) and not for
re-promotion; that gap is flagged in the findings rather than resolved here,
because resolving it would be exactly the silent methodology invention D-098
was written to prevent.
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bench.errors import ExitPolicyError, ExitProposalError
from bench.performance import ShadowPerformance
from bench.records import EXIT_PROPOSAL_KIND
from lifecycle.cryo import CryoRecord
from lifecycle.graveyard import DeathRecord
from lifecycle.predicates import RevivalPredicate
from lifecycle.states import is_legal_transition
from lifecycle.taxonomy import (
    CRYOCHAMBER_CAUSES,
    validate_cryochamber_reason,
    validate_graveyard_cause,
)

#: The status a Bench exit leaves from. Never anything else — this package
#: reviews benched tributes.
BENCH = "bench"

#: SPEC §9 v1.4 / D-098: the Graveyard cause for a Bench exit on refuted edge.
SHADOW_REFUTED = "shadow_refuted"

#: The record does not yet say enough to argue anything. Not "continue" — a
#: reviewer must be able to tell "the evidence says keep shadow-trading" from
#: "there is not enough evidence to say", because only the second is fixed by
#: waiting.
RECOMMEND_INSUFFICIENT = "insufficient_evidence"
#: Enough evidence, and it argues for neither exit nor re-promotion yet.
RECOMMEND_CONTINUE = "continue_shadow"
#: The shadow record clears the operator's re-promotion floor.
RECOMMEND_REPROMOTION = "re_promotion_supported"
#: The shadow record is at or below the operator's exit ceiling; a proposal is
#: attached.
RECOMMEND_EXIT = "exit_proposed"

RECOMMENDATIONS = (
    RECOMMEND_INSUFFICIENT,
    RECOMMEND_CONTINUE,
    RECOMMEND_REPROMOTION,
    RECOMMEND_EXIT,
)


def _iso_date(name: str, value: Any) -> str:
    try:
        _dt.date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise ExitPolicyError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from None
    return str(value)


def _finite(name: str, value: Any, error) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise error(f"{name} must be a finite number, got {value!r}")
    return float(value)


@dataclass(frozen=True)
class ExitPolicy:
    """The operator's stated thresholds for reading a shadow record.

    **Every field is required.** There is no default anywhere in this class and
    no default instance anywhere in this module, for the reason D-098 gives:
    with zero shadow-trading data there is no number to calibrate, so any
    default would be an invention that then looks like a decision. Adding a
    field here is a breaking change for existing policies, and it should be —
    an operator whose policy predates a criterion must state a value for it
    rather than inherit a guess.

    ``set_by`` and ``set_on`` are not bookkeeping garnish: they travel into
    every proposal this policy frames, so a memo that says "kill it" carries
    the provenance of the numbers that said so.

    The relationship between the two P&L thresholds is checked, not assumed:
    ``net_pnl_ceiling`` must be strictly below ``repromotion_net_pnl_floor``,
    so no record can qualify as both an exit candidate and a re-promotion
    candidate. The band between them is "keep shadow-trading", and a policy
    with no band (ceiling == floor) is one where every record is a verdict,
    which is not a probation.
    """

    #: Minimum recorded shadow days before ANY recommendation other than
    #: "insufficient evidence" is possible.
    min_shadow_days: int
    #: Cumulative net P&L at or below which an exit may be proposed.
    net_pnl_ceiling: float
    #: Cumulative net P&L at or above which re-promotion is supported.
    repromotion_net_pnl_floor: float
    #: Share of offered orders that may fail to reach the market (unpriceable
    #: or gate-denied) before the record stops being evidence about the
    #: strategy at all.
    max_blocked_rate: float
    #: Calendar days inside the span with no record at all that are tolerated.
    max_missing_days: int
    #: Whether every day must have a complete set of marks.
    require_complete_marks: bool
    set_by: str
    set_on: str
    note: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.min_shadow_days, bool) or not isinstance(self.min_shadow_days, int):
            raise ExitPolicyError(f"min_shadow_days must be an int, got {self.min_shadow_days!r}")
        if self.min_shadow_days < 1:
            raise ExitPolicyError(
                f"min_shadow_days must be >= 1, got {self.min_shadow_days}; a policy that can "
                "act on zero days of shadow trading is not reading a shadow record"
            )
        if isinstance(self.max_missing_days, bool) or not isinstance(self.max_missing_days, int):
            raise ExitPolicyError(f"max_missing_days must be an int, got {self.max_missing_days!r}")
        if self.max_missing_days < 0:
            raise ExitPolicyError(f"max_missing_days must be >= 0, got {self.max_missing_days}")
        if not isinstance(self.require_complete_marks, bool):
            raise ExitPolicyError(
                f"require_complete_marks must be a bool, got {self.require_complete_marks!r}"
            )

        ceiling = _finite("net_pnl_ceiling", self.net_pnl_ceiling, ExitPolicyError)
        floor = _finite("repromotion_net_pnl_floor", self.repromotion_net_pnl_floor, ExitPolicyError)
        blocked = _finite("max_blocked_rate", self.max_blocked_rate, ExitPolicyError)
        if not 0.0 <= blocked <= 1.0:
            raise ExitPolicyError(f"max_blocked_rate must be in [0, 1], got {blocked!r}")
        if not ceiling < floor:
            raise ExitPolicyError(
                f"net_pnl_ceiling ({ceiling}) must be strictly below "
                f"repromotion_net_pnl_floor ({floor}). With no band between them every "
                "record is a verdict, and a probation with no 'keep going' outcome is "
                "not a probation"
            )

        if not isinstance(self.set_by, str) or not self.set_by.strip():
            raise ExitPolicyError(
                "set_by must name the human who set these thresholds; a policy with no "
                "author is a number that appeared by itself (D-098)"
            )
        _iso_date("set_on", self.set_on)

    def as_record(self) -> "Dict[str, Any]":
        return {
            "min_shadow_days": self.min_shadow_days,
            "net_pnl_ceiling": self.net_pnl_ceiling,
            "repromotion_net_pnl_floor": self.repromotion_net_pnl_floor,
            "max_blocked_rate": self.max_blocked_rate,
            "max_missing_days": self.max_missing_days,
            "require_complete_marks": self.require_complete_marks,
            "set_by": self.set_by,
            "set_on": self.set_on,
            "note": self.note,
        }


@dataclass(frozen=True)
class ConditionalExplanation:
    """A reviewer's claim that a shadow failure is *conditional*, with the
    condition written down in checkable form.

    This is what turns a proposed Graveyard exit into a proposed Cryochamber
    one. It requires the same thing ``lifecycle.cryo.CryoRecord`` requires — a
    Cryochamber cause and at least one machine-checkable revival predicate —
    because a freeze whose thaw condition nobody can state is a Graveyard entry
    wearing a warmer coat.
    """

    reason: str
    predicates: Tuple[RevivalPredicate, ...]
    stated_by: str
    note: str = ""

    def __post_init__(self) -> None:
        try:
            validate_cryochamber_reason(self.reason)
        except Exception as exc:  # noqa: BLE001 - re-raised as this package's error
            raise ExitProposalError(
                f"{exc} — a conditional Bench exit must name one of the SPEC §9 "
                f"conditional-death causes ({sorted(CRYOCHAMBER_CAUSES)})"
            ) from None
        if not self.predicates:
            raise ExitProposalError(
                "a conditional explanation needs at least one revival predicate: without "
                "one there is no condition, only a hope, and the Warden has nothing to "
                "evaluate (SPEC §9, lifecycle.cryo)"
            )
        for predicate in self.predicates:
            if not isinstance(predicate, RevivalPredicate):
                raise ExitProposalError(
                    f"predicates must be lifecycle.predicates.RevivalPredicate, got "
                    f"{type(predicate).__name__}"
                )
        if not isinstance(self.stated_by, str) or not self.stated_by.strip():
            raise ExitProposalError(
                "stated_by must name the human making the conditional claim: this is the "
                "argument that keeps a tribute out of the Graveyard, and it has an author"
            )

    def as_record(self) -> "Dict[str, Any]":
        return {
            "reason": self.reason,
            "stated_by": self.stated_by,
            "note": self.note,
            "predicates": [
                {"metric": p.metric, "op": p.op, "value": p.value} for p in self.predicates
            ],
        }


@dataclass(frozen=True)
class ExitProposal:
    """A filed, evidenced, **unexecuted** Bench exit.

    Constructing one changes nothing. It is a document: what is proposed, on
    what evidence, under whose policy, and what would have to be true for it to
    be wrong. The lifecycle records it could become are built only through
    :meth:`to_cryo_record` / :meth:`to_death_record`, both of which require a
    named approver — and even those only build the record. Applying it is
    outside this package, exactly as the allocator computes weights and never
    moves capital.
    """

    tribute_id: str
    proposed_on: str
    to_status: str
    cause: str
    performance: ShadowPerformance
    policy: ExitPolicy
    findings: Tuple[str, ...]
    explanation: Optional[ConditionalExplanation] = None
    from_status: str = BENCH
    requires_human_decision: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.tribute_id, str) or not self.tribute_id.strip():
            raise ExitProposalError(f"tribute_id must be a non-empty string, got {self.tribute_id!r}")
        _iso_date("proposed_on", self.proposed_on)
        if self.from_status != BENCH:
            raise ExitProposalError(
                f"a Bench exit leaves the Bench; from_status was {self.from_status!r}"
            )
        try:
            legal = is_legal_transition(self.from_status, self.to_status)
        except ValueError as exc:  # UnknownStatusError, re-raised as this package's error
            raise ExitProposalError(f"{exc}") from None
        if not legal:
            raise ExitProposalError(
                f"{self.from_status!r} -> {self.to_status!r} is not a legal lifecycle "
                "transition (lifecycle.states). The Bench exit edges are the ones SPEC §9 "
                "v1.4 added; nothing here may propose a step the state machine does not have"
            )
        if self.to_status == "graveyard":
            if self.cause != SHADOW_REFUTED:
                raise ExitProposalError(
                    f"a Bench exit to the Graveyard has cause {SHADOW_REFUTED!r}, got "
                    f"{self.cause!r}. The other Graveyard causes are gauntlet findings "
                    "(leakage, failed holdout, PBO) and a shadow record cannot establish them"
                )
            validate_graveyard_cause(self.cause)
            if self.explanation is not None:
                raise ExitProposalError(
                    "a Graveyard proposal carries no conditional explanation: if the failure "
                    "can be explained by a condition, the exit is bench -> cryo (SPEC §9)"
                )
        elif self.to_status == "cryo":
            if self.explanation is None:
                raise ExitProposalError(
                    "a Cryochamber proposal requires a ConditionalExplanation with revival "
                    "predicates. Freezing a tribute with no stated thaw condition parks it "
                    "forever in a state the Warden can never release"
                )
            if self.cause != self.explanation.reason:
                raise ExitProposalError(
                    f"proposal cause {self.cause!r} disagrees with the explanation's reason "
                    f"{self.explanation.reason!r}"
                )
            validate_cryochamber_reason(self.cause)
        if self.requires_human_decision is not True:
            raise ExitProposalError(
                "requires_human_decision is True for every Bench exit until Phase 6 policy "
                "exists, and this package never sets it otherwise (D-098). A proposal that "
                "claimed to be automatic would be claiming an approval nobody gave"
            )
        if not self.findings:
            raise ExitProposalError(
                "a proposal with no findings is an assertion; state what the record showed"
            )

    # ------------------------------------------------------------- rendering

    @property
    def headline(self) -> str:
        return f"PROPOSED (not applied): {self.tribute_id} bench -> {self.to_status} [{self.cause}]"

    def as_record(self) -> "Dict[str, Any]":
        """The audit payload. Written into the SAME chain as the daily records
        it cites (:meth:`bench.journal.ShadowJournal.record_proposal`), so its
        position proves which days existed when it was filed."""
        return {
            "kind": EXIT_PROPOSAL_KIND,
            "tribute_id": self.tribute_id,
            "proposed_on": self.proposed_on,
            "from_status": self.from_status,
            "to_status": self.to_status,
            "cause": self.cause,
            "requires_human_decision": self.requires_human_decision,
            "applied": False,
            "findings": list(self.findings),
            "policy": self.policy.as_record(),
            "explanation": None if self.explanation is None else self.explanation.as_record(),
            "evidence": {
                "first_date": self.performance.first_date,
                "last_date": self.performance.last_date,
                "days": self.performance.days,
                "missing_days": self.performance.missing_days,
                "unmarked_days": self.performance.unmarked_days,
                "complete": self.performance.complete,
                "cumulative_net_pnl": self.performance.cumulative_net_pnl,
                "cumulative_fees": self.performance.cumulative_fees,
                "max_drawdown": self.performance.max_drawdown,
                "sharpe_daily": self.performance.sharpe_daily,
                "winning_days": self.performance.winning_days,
                "losing_days": self.performance.losing_days,
                "orders_offered": self.performance.orders_offered,
                "orders_filled": self.performance.orders_filled,
                "gate_denials": self.performance.gate_denials,
                "blocked_rate": self.performance.blocked_rate,
            },
        }

    # ------------------------------------------- turning it into a real record

    def to_cryo_record(self, *, approved_by: str, frozen: str) -> CryoRecord:
        """Build the ``CryoRecord`` this proposal describes. Applies nothing.

        ``approved_by`` is required and is not decoration: this method exists so
        that the human's name is on the artefact, and there is no overload
        without it. Writing the record anywhere, and moving the tribute's
        status, remain somebody else's code.
        """
        _require_approver(approved_by)
        if self.to_status != "cryo" or self.explanation is None:
            raise ExitProposalError(
                f"this proposal is bench -> {self.to_status}; it has no CryoRecord to build"
            )
        return CryoRecord(
            tribute_id=self.tribute_id,
            frozen=_iso_date("frozen", frozen),
            reasons=(self.explanation.reason,),
            predicates=tuple(self.explanation.predicates),
        )

    def to_death_record(
        self, *, approved_by: str, date: str, prosecutor_memo: "Optional[str]" = None
    ) -> DeathRecord:
        """Build the ``DeathRecord`` this proposal describes. Applies nothing."""
        _require_approver(approved_by)
        if self.to_status != "graveyard":
            raise ExitProposalError(
                f"this proposal is bench -> {self.to_status}; it has no DeathRecord to build"
            )
        return DeathRecord(
            tribute_id=self.tribute_id,
            date=_iso_date("date", date),
            cause=self.cause,
            prosecutor_memo=prosecutor_memo,
        )


@dataclass(frozen=True)
class BenchReview:
    """One reading of one benched tribute's shadow record.

    Always returned, whatever the outcome, and always carrying its findings —
    "there is not enough evidence" is as much a result as "propose the
    Graveyard", and a reviewer needs to see which it was without inferring it
    from a ``None``.
    """

    tribute_id: str
    reviewed_on: str
    recommendation: str
    findings: Tuple[str, ...]
    performance: ShadowPerformance
    policy: ExitPolicy
    proposal: Optional[ExitProposal] = None
    #: Never anything else. Present because it is the sentence the operator has
    #: to read, and a field is harder to skip than a docstring.
    action_taken: str = field(default="none: this package proposes, a human disposes")

    @property
    def proposes_exit(self) -> bool:
        return self.recommendation == RECOMMEND_EXIT

    @property
    def supports_repromotion(self) -> bool:
        return self.recommendation == RECOMMEND_REPROMOTION


def review_bench(
    performance: ShadowPerformance,
    policy: ExitPolicy,
    *,
    reviewed_on: str,
    explanation: "Optional[ConditionalExplanation]" = None,
) -> BenchReview:
    """Read a shadow record against an operator-stated policy.

    ``reviewed_on`` is required rather than defaulted to today's date: this
    function is deterministic and testable because it reads no clock, and the
    date on a decision document should be the date the human made the decision,
    not the date some process happened to run.

    ``explanation`` is the reviewer's optional conditional claim. Supplying one
    changes a proposed exit from Graveyard to Cryochamber; it changes nothing
    else, and in particular it never *creates* a proposal that the evidence did
    not already support.
    """
    if not isinstance(performance, ShadowPerformance):
        raise ExitProposalError(
            f"review_bench reads a ShadowPerformance (computed from daily shadow records "
            f"only), got {type(performance).__name__}"
        )
    if not isinstance(policy, ExitPolicy):
        raise ExitPolicyError(
            "review_bench requires an explicit ExitPolicy. There is no default: D-098 "
            "records that a threshold invented before any shadow-trading data exists is "
            "exactly the silent methodology invention this project is built to prevent"
        )
    if explanation is not None and not isinstance(explanation, ConditionalExplanation):
        raise ExitProposalError(
            f"explanation must be a ConditionalExplanation, got {type(explanation).__name__}"
        )
    reviewed_on = _iso_date("reviewed_on", reviewed_on)

    blockers = _evidence_blockers(performance, policy)
    if blockers:
        return BenchReview(
            tribute_id=performance.tribute_id,
            reviewed_on=reviewed_on,
            recommendation=RECOMMEND_INSUFFICIENT,
            findings=tuple(blockers),
            performance=performance,
            policy=policy,
        )

    net = performance.cumulative_net_pnl
    common = _evidence_findings(performance, policy)

    if net >= policy.repromotion_net_pnl_floor:
        findings = common + [
            f"cumulative shadow net P&L {net:+.2f} is at or above the re-promotion floor "
            f"{policy.repromotion_net_pnl_floor:+.2f} set by {policy.set_by} on {policy.set_on}",
            "this is EVIDENCE FOR re-promotion (SPEC §9: benched shadow performance, not "
            "stale backtests) — it is not the transition, which is a human decision",
            "SPEC §9 states re-entry requirements for cryo revival, not for Bench "
            "re-promotion; whether any gauntlet step re-runs here is an open methodology "
            "question this package does not answer",
        ]
        return BenchReview(
            tribute_id=performance.tribute_id,
            reviewed_on=reviewed_on,
            recommendation=RECOMMEND_REPROMOTION,
            findings=tuple(findings),
            performance=performance,
            policy=policy,
        )

    if net > policy.net_pnl_ceiling:
        findings = common + [
            f"cumulative shadow net P&L {net:+.2f} sits between the exit ceiling "
            f"{policy.net_pnl_ceiling:+.2f} and the re-promotion floor "
            f"{policy.repromotion_net_pnl_floor:+.2f}: the record argues for neither",
            "continue shadow-trading; the Bench is a probation, and probation without a "
            "middle outcome is a verdict",
        ]
        return BenchReview(
            tribute_id=performance.tribute_id,
            reviewed_on=reviewed_on,
            recommendation=RECOMMEND_CONTINUE,
            findings=tuple(findings),
            performance=performance,
            policy=policy,
        )

    findings = common + _exit_findings(performance, policy, explanation)
    if explanation is None:
        to_status, cause = "graveyard", SHADOW_REFUTED
    else:
        to_status, cause = "cryo", explanation.reason

    proposal = ExitProposal(
        tribute_id=performance.tribute_id,
        proposed_on=reviewed_on,
        to_status=to_status,
        cause=cause,
        performance=performance,
        policy=policy,
        findings=tuple(findings),
        explanation=explanation,
    )
    return BenchReview(
        tribute_id=performance.tribute_id,
        reviewed_on=reviewed_on,
        recommendation=RECOMMEND_EXIT,
        findings=tuple(findings),
        performance=performance,
        policy=policy,
        proposal=proposal,
    )


# ------------------------------------------------------------------- findings


def _evidence_blockers(performance: ShadowPerformance, policy: ExitPolicy) -> "List[str]":
    """Reasons this record cannot support ANY recommendation yet.

    Each of these describes the shadow *environment* rather than the strategy.
    A record built while the gate was denying everything, or with days we could
    not value, says nothing about the tribute — and the difference between "the
    strategy lost money" and "the strategy never got to trade" is the whole
    difference between evidence and noise.
    """
    blockers: "List[str]" = []
    if performance.days < policy.min_shadow_days:
        blockers.append(
            f"only {performance.days} shadow day(s) recorded; the policy set by "
            f"{policy.set_by} on {policy.set_on} requires {policy.min_shadow_days}"
        )
    if policy.require_complete_marks and performance.unmarked_days:
        blockers.append(
            f"{performance.unmarked_days} day(s) had a held instrument with no reference "
            "price, so their unrealized P&L is unknown rather than zero; the policy "
            "requires a complete set of marks"
        )
    if performance.missing_days > policy.max_missing_days:
        blockers.append(
            f"{performance.missing_days} calendar day(s) inside "
            f"{performance.first_date}..{performance.last_date} have no record at all "
            f"(policy tolerates {policy.max_missing_days}); a gap is not a flat day"
        )
    if performance.orders_offered == 0:
        blockers.append(
            "the strategy offered no orders at all: this record measures the harness, "
            "not the tribute"
        )
    else:
        blocked = performance.blocked_rate or 0.0
        if blocked > policy.max_blocked_rate:
            blockers.append(
                f"{blocked:.1%} of offered orders never reached the market "
                f"({performance.orders_unpriceable} unpriceable, "
                f"{performance.gate_denials} gate-denied), over the policy's "
                f"{policy.max_blocked_rate:.1%}; this is a fact about the shadow "
                "environment, not about the edge"
            )
    return blockers


def _evidence_findings(performance: ShadowPerformance, policy: ExitPolicy) -> "List[str]":
    sharpe = "n/a" if performance.sharpe_daily is None else f"{performance.sharpe_daily:.3f}"
    hit = "n/a" if performance.hit_rate is None else f"{performance.hit_rate:.1%}"
    findings = [
        f"shadow record: {performance.days} day(s) {performance.first_date}.."
        f"{performance.last_date}, {performance.orders_filled} filled order(s) from "
        f"{performance.orders_offered} offered",
        f"cumulative net P&L {performance.cumulative_net_pnl:+.2f} "
        f"(realized {performance.cumulative_realized_pnl:+.2f}, fees "
        f"{performance.cumulative_fees:.2f}), worst day "
        f"{performance.worst_day:+.2f}, max drawdown {performance.max_drawdown:.2f}",
        f"daily Sharpe {sharpe} UNANNUALISED over {performance.days} day(s), hit rate "
        f"{hit}; no trial deflation is applied here — the Bench is not the gauntlet",
    ]
    if performance.traded_days and performance.fee_modelled_traded_days < performance.traded_days:
        findings.append(
            f"{performance.traded_days - performance.fee_modelled_traded_days} of "
            f"{performance.traded_days} traded day(s) had fills with NO modelled fee, so "
            "this record is flattering by an unmeasured amount"
        )
    if not performance.complete:
        findings.append(
            f"record is INCOMPLETE ({performance.unmarked_days} unmarked day(s), "
            f"{performance.missing_days} missing day(s)) and the policy allowed it through"
        )
    return findings


def _exit_findings(
    performance: ShadowPerformance,
    policy: ExitPolicy,
    explanation: "Optional[ConditionalExplanation]",
) -> "List[str]":
    findings = [
        f"cumulative shadow net P&L {performance.cumulative_net_pnl:+.2f} is at or below "
        f"the exit ceiling {policy.net_pnl_ceiling:+.2f} set by {policy.set_by} on "
        f"{policy.set_on}",
    ]
    if explanation is None:
        findings.append(
            "no conditional explanation was supplied: nobody stated a machine-checkable "
            "condition whose change would make this tribute worth running again. SPEC §9 "
            "calls that 'sustained shadow losses that the mechanism cannot explain away', "
            f"cause {SHADOW_REFUTED}"
        )
        findings.append(
            "if a condition CAN be stated, supply a ConditionalExplanation and this becomes "
            "a bench -> cryo proposal instead; the Graveyard is the default only because "
            "the softer exit queues for revival and should have to be argued for"
        )
    else:
        predicates = ", ".join(
            f"{p.metric} {p.op} {p.value}" for p in explanation.predicates
        )
        findings.append(
            f"{explanation.stated_by} states this failure is conditional "
            f"({explanation.reason}), revivable when: {predicates}"
        )
        findings.append(
            "on the operator's approval this becomes a CryoRecord; revival remains full "
            "re-entry — trial counter incremented, gauntlet re-run over data INCLUDING "
            "this Bench period (SPEC §9)"
        )
    findings.append(
        "NOTHING HAS BEEN APPLIED. This is a proposal; the tribute is still benched until "
        "a human moves it (D-098: every Bench exit is a human decision)"
    )
    return findings


def _require_approver(approved_by: str) -> str:
    if not isinstance(approved_by, str) or not approved_by.strip():
        raise ExitProposalError(
            "approved_by must name the human approving this exit. CLAUDE.md: only the "
            "allocator plus human approval move capital, and only a human kills a tribute"
        )
    return approved_by


def policies_defined_in_this_module() -> "Sequence[str]":
    """Every module-level :class:`ExitPolicy` instance. Always empty.

    Exists so ``tests/bench/test_exit.py`` can assert the emptiness against the
    live module rather than against a reading of the source, and so that adding
    a convenience default here fails a test rather than passing review.
    """
    return tuple(
        name for name, value in globals().items() if isinstance(value, (ExitPolicy, ConditionalExplanation))
    )
