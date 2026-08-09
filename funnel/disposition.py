"""Where a tribute goes, and under which sentence of which binding document.

This is the module that has to be willing to kill. SPEC §8: "any hard fail →
Graveyard or Cryochamber per taxonomy (§9)". SPEC §9 splits those two:

* **Graveyard, permanent, never revived** — lookahead/leakage confirmed; no
  coherent mechanism; failed locked holdout; PBO > 0.5;
  fabricated/irreproducible results.
* **Cryochamber, frozen with predicates** — costs exceed edge; wrong regime;
  capacity below minimum viable; insufficient data for significance;
  venue/structural condition.

Everything below is a mapping from evidence the funnel actually produced onto
one of those two lists, plus two outcomes that are neither:

``JUDGED``
    The gauntlet ran and nothing in it is a §9 hard fail. This is *not* a
    graduation: RULES §2 is conjunctive over seven conditions, and the locked
    holdout (SPEC §8 step 8) is by construction never one of the ones the
    funnel has checked. A judged tribute carries its graduation blockers with
    it, always including the holdout.
``BLOCKED``
    A defect that is fixable rather than fatal — a step-1 ``FIX``, an
    unparseable audit response, a check the model declined to answer. The
    taxonomy has no category for these because they are not deaths: the
    tribute keeps its current status and someone does the work. Silently
    treating them as passes is the failure mode this outcome exists to
    prevent; silently treating them as deaths would be the other one.

**Three rules govern the mappings and are stated on every disposition.**

1. *Machine-confirmed evidence outranks argued evidence.* A two-timestamp
   violation found by arithmetic (:mod:`funnel.integrity`) is checked before
   the model is asked, and a failing PBO is read off CSCV rather than out of
   a memo.
2. *An unmapped objection never kills.* :data:`CHARGE_DISPOSITIONS` is a
   closed list. A material charge that is not on it blocks graduation — SPEC
   §8.7's actual sentence is "unanswered material objection → no graduation",
   which is not a death sentence — and the funnel says so rather than
   inventing a taxonomy entry.
3. *Every mapping declares whether it is pre-registered.* Where SPEC/RULES
   names the destination in so many words (PBO > 0.5 → Graveyard; costs
   exceed edge → Cryochamber) the disposition says ``pre_registered=True``.
   Where the funnel had to choose (a failed plateau is overfitting evidence,
   but §9's only pre-registered statistical death is PBO) it says ``False``
   and the record carries that flag to the reader.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from audits.checklist import CheckStatus, ChecklistReport
from gamemaker.verdict import Verdict
from lifecycle.predicates import RevivalPredicate
from lifecycle.taxonomy import validate_cryochamber_reason, validate_graveyard_cause
from prosecutor.record import ProsecutorFiling

from funnel.errors import DispositionError
from funnel.integrity import IntegrityReport
from funnel.stages import StageName


class Destination(str, Enum):
    """Where the funnel sends a tribute. Only three are lifecycle statuses."""

    JUDGED = "judged"
    CRYO = "cryo"
    GRAVEYARD = "graveyard"
    #: Not a lifecycle status: no transition is applied and the tribute keeps
    #: whatever status it entered with.
    BLOCKED = "blocked"


#: Destinations that end in a SPEC §9 death record.
DEATHS = frozenset({Destination.CRYO, Destination.GRAVEYARD})


@dataclass(frozen=True)
class Disposition:
    """One decided outcome, with the sentence it rests on.

    ``cause`` is validated against ``lifecycle.taxonomy`` at construction, so
    a disposition carrying a cause the taxonomy does not know cannot exist.
    ``pre_registered`` is False when the funnel had to operationalize a rule
    the binding documents state qualitatively; ``rule`` always quotes the
    binding text either way, and ``evidence`` names the numbers.
    """

    destination: Destination
    reason: str
    rule: str
    cause: Optional[str] = None
    stage: Optional[StageName] = None
    evidence: Tuple[str, ...] = ()
    pre_registered: bool = True
    detail: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "evidence", tuple(self.evidence))
        if self.destination is Destination.GRAVEYARD:
            if self.cause is None:
                raise DispositionError("a Graveyard disposition needs a §9 cause")
            validate_graveyard_cause(self.cause)
        elif self.destination is Destination.CRYO:
            if self.cause is None:
                raise DispositionError("a Cryochamber disposition needs a §9 reason")
            validate_cryochamber_reason(self.cause)
        elif self.cause is not None:
            raise DispositionError(
                f"destination {self.destination.value!r} carries no taxonomy cause, "
                f"got {self.cause!r}"
            )

    @property
    def is_death(self) -> bool:
        return self.destination in DEATHS

    @property
    def is_permanent(self) -> bool:
        return self.destination is Destination.GRAVEYARD

    def to_dict(self) -> Dict[str, Any]:
        return {
            "destination": self.destination.value,
            "cause": self.cause,
            "reason": self.reason,
            "rule": self.rule,
            "stage": self.stage.value if self.stage else None,
            "evidence": list(self.evidence),
            "pre_registered": self.pre_registered,
            "detail": dict(self.detail),
        }


# ---------------------------------------------------------------------------
# Stage 0: the data door
# ---------------------------------------------------------------------------


def from_integrity(report: IntegrityReport) -> Optional[Disposition]:
    """A two-timestamp violation is confirmed lookahead. Permanent death.

    This is the one kill in the whole funnel that needs no model, no
    statistic and no argument: a row claiming to have been known before it
    happened is arithmetic, and SPEC §9 files confirmed lookahead under
    permanent death with no revival path.
    """
    if report.passed:
        return None
    return Disposition(
        destination=Destination.GRAVEYARD,
        cause="lookahead",
        stage=StageName.DATA_INTEGRITY,
        reason=report.summary(),
        rule=(
            "SPEC §9 permanent death → Graveyard (never revived): "
            "lookahead/leakage confirmed. CLAUDE.md two-timestamp rule: "
            "features compute on known_ts, never event_ts alone."
        ),
        evidence=(
            f"{report.n_violations} row(s) with known_ts < event_ts",
            f"{report.n_missing_timestamps} row(s) missing a timestamp",
            f"offending channels: {list(report.offending_channels)}",
        ),
        detail=report.to_dict(),
    )


# ---------------------------------------------------------------------------
# Stage 1: the audit checklist
# ---------------------------------------------------------------------------

#: The two step-1 checks whose FAIL SPEC §9 names as permanent death. Every
#: other check on the list is a real defect and is NOT on this map, because
#: §9's permanent list does not contain it — an unrealistic-fills FAIL is
#: something to fix, not something to bury.
AUDIT_FATAL_CHECKS: Dict[str, str] = {
    "lookahead": "lookahead",
    "leakage": "leakage",
}


def from_audit(report: ChecklistReport) -> Optional[Disposition]:
    """Map the step-1 checklist onto §9, fail-closed.

    ``audits.checklist`` already refuses to read a missing, malformed or
    unanswered check as a pass; this function refuses to read anything short
    of an all-PASS report as a clearance. A FAIL on ``lookahead`` or
    ``leakage`` is the confirmed defect §9 buries; any other FAIL, any FIX,
    and any NOT_RUN is BLOCKED — the tribute is neither cleared nor dead
    until the work is done.
    """
    if report.passed:
        return None

    by_status = {status: [] for status in CheckStatus}
    for result in report.results:
        by_status[result.status].append(result)

    fatal = [
        r for r in by_status[CheckStatus.FAIL] if r.check in AUDIT_FATAL_CHECKS
    ]
    if fatal:
        first = fatal[0]
        return Disposition(
            destination=Destination.GRAVEYARD,
            cause=AUDIT_FATAL_CHECKS[first.check],
            stage=StageName.AUDIT,
            reason=(
                f"step-1 audit returned FAIL on {first.check!r}"
                + (f": {first.detail}" if first.detail else "")
            ),
            rule=(
                "SPEC §8 step 1 → 'any hard fail → Graveyard or Cryochamber per "
                "taxonomy (§9)'; SPEC §9 permanent death: lookahead/leakage confirmed"
            ),
            evidence=tuple(f"{r.check}=FAIL: {r.detail}" for r in fatal),
            detail={
                "failed_checks": [r.check for r in by_status[CheckStatus.FAIL]],
                "fatal_checks": [r.check for r in fatal],
                "parse_error": report.parse_error,
            },
        )

    unresolved = {
        status.value: [r.check for r in by_status[status]]
        for status in (CheckStatus.FAIL, CheckStatus.FIX, CheckStatus.NOT_RUN)
        if by_status[status]
    }
    return Disposition(
        destination=Destination.BLOCKED,
        stage=StageName.AUDIT,
        reason=(
            "step-1 audit did not clear: "
            + "; ".join(f"{status} on {checks}" for status, checks in unresolved.items())
        ),
        rule=(
            "SPEC §8 step 1 — a structured PASS/FAIL/FIX report; RULES §2 is "
            "conjunctive, so an unanswered check blocks exactly like a failed one. "
            "§9's taxonomy has no category for a fixable defect, so this is not a death."
        ),
        evidence=tuple(
            f"{r.check}={r.status.value}: {r.detail}"
            for status in (CheckStatus.FAIL, CheckStatus.FIX, CheckStatus.NOT_RUN)
            for r in by_status[status]
        ),
        detail={"unresolved": unresolved, "parse_error": report.parse_error},
    )


# ---------------------------------------------------------------------------
# Stages 2-6: the statistical gauntlet
# ---------------------------------------------------------------------------

#: gate name -> (destination, taxonomy cause, is the mapping pre-registered?,
#: the binding sentence). Order is precedence: PBO first because it is the one
#: statistical outcome SPEC §9 names as permanent death, then SPEC step order.
GATE_DISPOSITIONS: Tuple[Tuple[str, Destination, str, bool, str], ...] = (
    (
        "pbo",
        Destination.GRAVEYARD,
        "pbo",
        True,
        "SPEC §9 permanent death → Graveyard (never revived): PBO > 0.5",
    ),
    (
        "purged_cv",
        Destination.CRYO,
        "insufficient_data",
        False,
        "SPEC §8 step 2 could not be applied at all; SPEC §9 conditional death: "
        "insufficient data for significance. NOT a pre-registered mapping — §9 "
        "names no destination for a design that cannot be cross-validated.",
    ),
    (
        "dsr",
        Destination.CRYO,
        "insufficient_data",
        True,
        "RULES §2: DSR >= 0.80; SPEC §8 step 3 sends the conditional band to the "
        "Cryochamber ('more data → Cryochamber'); SPEC §9 conditional death: "
        "insufficient data for significance",
    ),
    (
        "regimes",
        Destination.CRYO,
        "wrong_regime",
        True,
        "SPEC §8 step 5: single-regime-only profits → Cryochamber with a regime "
        "predicate, not victory; SPEC §9 conditional death: wrong regime",
    ),
    (
        "plateau",
        Destination.CRYO,
        "insufficient_data",
        False,
        "RULES §2 + Amendment 3: the parameter plateau. NOT a pre-registered "
        "mapping — a sharp peak is overfitting evidence, but §9's only "
        "pre-registered statistical permanent death is PBO > 0.5, so the funnel "
        "freezes rather than buries and leaves Graveyard-vs-Cryochamber to the "
        "integrator's §9 call.",
    ),
)


def from_verdict(verdict: Verdict) -> Optional[Disposition]:
    """Map a failing gate onto §9. A gate that merely did not run never kills.

    NOT_RUN and CONDITIONAL gates are not deaths — they are missing evidence,
    and they leave the tribute short of RULES §2 ALIVE without being a §9
    hard fail. They come back as graduation blockers instead (see
    :func:`graduation_blockers`).
    """
    failed = {g.gate for g in verdict.failed_gates}
    if not failed:
        return None

    for gate, destination, cause, pre_registered, rule in GATE_DISPOSITIONS:
        if gate not in failed:
            continue
        result = verdict.gate(gate)
        return Disposition(
            destination=destination,
            cause=cause,
            stage=StageName.GAUNTLET,
            reason=f"SPEC §8 step {result.spec_step} ({gate}) FAILED: {result.comparison}",
            rule=rule,
            pre_registered=pre_registered and result.threshold.pre_registered,
            evidence=tuple(
                f"{g.gate} (step {g.spec_step}) = {g.status.value}: {g.comparison}"
                for g in verdict.gates
            ),
            detail={
                "failed_gates": sorted(failed),
                "deciding_gate": gate,
                "verdict_status": verdict.status.value,
                "verdict_disposition": verdict.disposition,
                "threshold_pre_registered": result.threshold.pre_registered,
            },
        )

    # A gate outside the mapping failed. Refusing to guess is the point: the
    # funnel says a hard fail occurred and hands the §9 call to a human,
    # rather than picking a taxonomy entry that fits nothing.
    return Disposition(
        destination=Destination.BLOCKED,
        stage=StageName.GAUNTLET,
        reason=(
            f"gate(s) {sorted(failed)} FAILED but are not on the funnel's §9 "
            "mapping — the destination is an integrator judgment, not a default"
        ),
        rule="SPEC §8: any hard fail → Graveyard or Cryochamber per taxonomy (§9)",
        pre_registered=False,
        evidence=tuple(
            f"{g.gate} = {g.status.value}: {g.comparison}" for g in verdict.failed_gates
        ),
        detail={"failed_gates": sorted(failed), "unmapped": True},
    )


# ---------------------------------------------------------------------------
# Stage 7: the prosecution
# ---------------------------------------------------------------------------

#: charge code -> (destination, taxonomy cause, pre-registered?, the sentence).
#:
#: A CLOSED list, and short on purpose. SPEC §8.7's own consequence for an
#: unanswered material objection is "no graduation" — not death — so only the
#: charges whose subject matter §9 itself names appear here. Everything else
#: blocks graduation and says so.
#:
#: Two deliberate absences worth naming:
#:
#: ``MECHANISM_DOES_NOT_EXPLAIN_EDGE`` is a lexical detector over two
#: vocabularies (``prosecutor.charges`` says so itself). It is the right
#: instrument for "someone must look at this paragraph" and the wrong one for
#: permanent death, which is why only the two unambiguous mechanism charges —
#: an empty field and the literal unfilled template — map to ``no_mechanism``.
#:
#: ``MECHANISM_SIGN_MISMATCH`` is a serious falsification of the
#: pre-registration, and §9 has no category for it. It blocks graduation and
#: is left for a human rather than being forced into the nearest cause.
CHARGE_DISPOSITIONS: Dict[str, Tuple[Destination, str, bool, str]] = {
    "MECHANISM_MISSING": (
        Destination.GRAVEYARD,
        "no_mechanism",
        True,
        "SPEC §9 permanent death: no coherent mechanism. CLAUDE.md: tributes "
        "without a mechanism paragraph are rejected at intake, no exceptions.",
    ),
    "MECHANISM_IS_TEMPLATE": (
        Destination.GRAVEYARD,
        "no_mechanism",
        True,
        "SPEC §9 permanent death: no coherent mechanism — an unfilled SPEC §7 "
        "template is a missing mechanism that passed a presence check.",
    ),
    "EDGE_INSIDE_COSTS": (
        Destination.CRYO,
        "costs_exceed_edge",
        True,
        "SPEC §9 conditional death: costs exceed edge at current fee tier/spreads",
    ),
    "CAPACITY_BELOW_INTENDED_SIZE": (
        Destination.CRYO,
        "capacity_below_minimum",
        True,
        "SPEC §9 conditional death: capacity below minimum viable",
    ),
    "SINGLE_REGIME_DEPENDENCE": (
        Destination.CRYO,
        "wrong_regime",
        True,
        "SPEC §8 step 5 / §9 conditional death: wrong regime — single-regime-only "
        "profits go to the Cryochamber with a regime predicate, not to victory",
    ),
    "CATASTROPHIC_REGIME_LOSS": (
        Destination.CRYO,
        "wrong_regime",
        True,
        "SPEC §8 step 5 / §9 conditional death: wrong regime — must not lose "
        "catastrophically in any major regime",
    ),
    "INSUFFICIENT_SAMPLE": (
        Destination.CRYO,
        "insufficient_data",
        True,
        "SPEC §9 conditional death: insufficient data for significance",
    ),
    "DSR_BELOW_BAR": (
        Destination.CRYO,
        "insufficient_data",
        True,
        "RULES §2 / SPEC §8 step 3; SPEC §9 conditional death: insufficient data "
        "for significance",
    ),
}


def from_prosecution(filing: ProsecutorFiling) -> Optional[Disposition]:
    """Map unanswered material objections onto §9, where §9 has a category.

    Only *unanswered* material charges are considered — a charge the record
    rebuts or mitigates has been answered, which is exactly what SPEC §8.7
    asks for. Of those, only the ones on :data:`CHARGE_DISPOSITIONS` kill;
    the rest block graduation, which is the consequence §8.7 actually states.
    """
    unanswered = filing.unanswered_material_charges
    if not unanswered:
        return None

    codes = [c.code for c in unanswered]
    mapped = [c for c in unanswered if c.code in CHARGE_DISPOSITIONS]
    if not mapped:
        return None

    # Permanent death outranks a freeze when both are charged.
    mapped.sort(key=lambda c: 0 if CHARGE_DISPOSITIONS[c.code][0] is Destination.GRAVEYARD else 1)
    charge = mapped[0]
    destination, cause, pre_registered, rule = CHARGE_DISPOSITIONS[charge.code]
    return Disposition(
        destination=destination,
        cause=cause,
        stage=StageName.PROSECUTION,
        reason=f"unanswered material objection {charge.code}: {charge.claim}",
        rule=rule,
        pre_registered=pre_registered,
        evidence=tuple(str(c) for c in charge.citations)
        + tuple(f"also unanswered: {code}" for code in codes if code != charge.code),
        detail={
            "unanswered_material_charges": codes,
            "mapped_to_taxonomy": [c.code for c in mapped],
            "llm_consulted": filing.llm_consulted,
            "llm_error": filing.llm_error,
        },
    )


# ---------------------------------------------------------------------------
# The decision, and what still blocks graduation either way
# ---------------------------------------------------------------------------


def decide(
    *,
    integrity: Optional[IntegrityReport] = None,
    audit: Optional[ChecklistReport] = None,
    verdict: Optional[Verdict] = None,
    filing: Optional[ProsecutorFiling] = None,
) -> Disposition:
    """The first §9 outcome the evidence compels, in gauntlet order.

    Order is not a preference — it is the order the evidence was produced in,
    and each stage halts the funnel, so at most one of these inputs can be
    present-and-failing in a real run. ``decide`` accepts them all so the
    mapping can be exercised and audited as one function.

    With nothing failing, the outcome is JUDGED: the gauntlet ran and found
    no §9 hard fail. Never a graduation — see :func:`graduation_blockers`.
    """
    for candidate in (
        from_integrity(integrity) if integrity is not None else None,
        from_audit(audit) if audit is not None else None,
        from_verdict(verdict) if verdict is not None else None,
        from_prosecution(filing) if filing is not None else None,
    ):
        if candidate is not None:
            return candidate

    if verdict is None:
        raise DispositionError(
            "cannot judge a tribute with no gauntlet verdict — a funnel that "
            "reached the end without running SPEC §8 steps 2-6 has judged nothing"
        )
    return Disposition(
        destination=Destination.JUDGED,
        stage=StageName.VERDICT,
        reason=(
            f"gauntlet status {verdict.status.value}: no SPEC §9 hard fail. "
            "Judged, not graduated — the locked holdout has not been read."
        ),
        rule=(
            "RULES §2 is conjunctive over seven conditions; SPEC §8 step 8 (the "
            "locked holdout) is read exactly once, at graduation (RULES §1)"
        ),
        evidence=tuple(
            f"{g.gate} (step {g.spec_step}) = {g.status.value}" for g in verdict.gates
        ),
        detail={
            "verdict_status": verdict.status.value,
            "verdict_disposition": verdict.disposition,
            "unproven_gates": [g.gate for g in verdict.unproven_gates],
        },
    )


def graduation_blockers(
    verdict: Optional[Verdict] = None,
    filing: Optional[ProsecutorFiling] = None,
    audit: Optional[ChecklistReport] = None,
) -> Tuple[str, ...]:
    """Everything still standing between this tribute and RULES §2 ALIVE.

    The gauntlet's own ``graduation_blocked_by`` list comes first and comes
    through **verbatim**. That list names SPEC §8 steps 1, 7 and 8 and the
    net-edge condition as outside what ``gamemaker`` evaluates, and the funnel
    does not edit it just because it happens to have run steps 1 and 7 itself.
    The Verdict is the RULES §2 artifact of record; what it certifies is what
    it says it certifies, and the funnel's own evidence for steps 1 and 7 is
    filed *beside* it (in the stage records and the prosecution memo), never
    folded into it. A reader who sees only the verdict must not be able to
    mistake a clean funnel run for a graduation.

    Then the run-specific ones: gates that did not cleanly pass, unanswered
    material objections, and any step-1 check that is not a PASS.
    """
    blockers: list = []
    if verdict is not None:
        blockers.extend(verdict.graduation_blocked_by)
        for gate in verdict.unproven_gates:
            blockers.append(
                f"SPEC §8 step {gate.spec_step} ({gate.gate}) is "
                f"{gate.status.value}, not PASS: {gate.reason or gate.comparison}"
            )
    if audit is not None and not audit.passed:
        unresolved = [r for r in audit.results if r.status is not CheckStatus.PASS]
        blockers.append(
            "SPEC §8 step 1 — checklist not clean: "
            + ", ".join(f"{r.check}={r.status.value}" for r in unresolved)
        )
    if filing is not None:
        for charge in filing.unanswered_material_charges:
            blockers.append(
                f"SPEC §8 step 7 — unanswered material objection {charge.code}: "
                f"{charge.claim}"
            )
    return tuple(blockers)


# ---------------------------------------------------------------------------
# Revival predicates for a freeze
# ---------------------------------------------------------------------------

#: The default thaw condition. SPEC §7 requires a Cryochamber record to carry
#: machine-checkable revival predicates and ``lifecycle.cryo.CryoRecord``
#: refuses to be built without one — a freeze with no stated thaw condition
#: can never re-enter the Arena, which is a Graveyard entry wearing a
#: Cryochamber label.
#:
#: The funnel will not invent a market threshold it cannot justify (a fee
#: tier, a spread level, a regime duration) just to fill the field. So the
#: default predicate is the honest one: revival requires a human to have
#: looked. It is still machine-checkable — the Warden reads
#: ``manual_review_completed`` out of its readings mapping like any other
#: metric — and it never trips on its own. Supply a real market predicate via
#: :class:`CryoPolicy` wherever one can be justified; that is strictly better
#: and is what SPEC §9's automatic re-entry is for.
MANUAL_REVIEW_PREDICATE = RevivalPredicate(
    metric="manual_review_completed", op="==", value=1.0
)


@dataclass(frozen=True)
class CryoPolicy:
    """Which revival predicates a freeze gets, per §9 cause."""

    predicates: Mapping[str, Sequence[RevivalPredicate]] = field(default_factory=dict)
    default: Tuple[RevivalPredicate, ...] = (MANUAL_REVIEW_PREDICATE,)

    def __post_init__(self) -> None:
        for cause in self.predicates:
            validate_cryochamber_reason(cause)
        if not self.default:
            raise DispositionError(
                "CryoPolicy.default must hold at least one predicate — a freeze "
                "with no thaw condition is a Graveyard entry in disguise (SPEC §9)"
            )

    def for_cause(self, cause: str) -> Tuple[RevivalPredicate, ...]:
        validate_cryochamber_reason(cause)
        supplied = self.predicates.get(cause)
        if supplied:
            return tuple(supplied)
        return tuple(self.default)


__all__ = [
    "AUDIT_FATAL_CHECKS",
    "CHARGE_DISPOSITIONS",
    "CryoPolicy",
    "DEATHS",
    "Destination",
    "Disposition",
    "GATE_DISPOSITIONS",
    "MANUAL_REVIEW_PREDICATE",
    "decide",
    "from_audit",
    "from_integrity",
    "from_prosecution",
    "from_verdict",
    "graduation_blockers",
]
