"""The stages one tribute walks, and what a stage is allowed to conclude.

The funnel is SPEC §8's gauntlet run as one ordered pipeline over a single
tribute. This module is only the vocabulary: the stage list in SPEC order,
the outcomes a stage may report, and the per-stage record that lands on the
tribute record. The logic lives in :mod:`funnel.runner`; the kill/freeze
mapping lives in :mod:`funnel.disposition`.

Two properties matter here and are load-bearing everywhere downstream.

**A stage that did not run says so.** :attr:`StageOutcome.SKIPPED` is a
distinct outcome from :attr:`StageOutcome.PASSED`, and every stage after a
halt is recorded as SKIPPED with the halting stage named. There is no code
path in this package that omits a stage from the record — a gauntlet that
stopped at step 1 must not read like one that cleared step 6.

**A stage cannot claim a graduation.** The strongest thing a stage may
report is PASSED, and PASSED means "this stage's own condition holds". SPEC
§8 step 8 (the locked holdout) is not in :class:`StageName` at all: it has
no stage, no outcome and no code path here, because RULES §1 locks it until
a tribute's single final judgment run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Tuple


class StageName(str, Enum):
    """The stages of the funnel, in the order they run.

    ``DATA_INTEGRITY`` is not a SPEC §8 step of its own. It is the
    deterministic floor under step 1's ``lookahead`` check — the
    two-timestamp rule (CLAUDE.md), applied to the frames the sweep is about
    to replay, before a cheap model is asked for an opinion about them. Same
    pattern as ``prosecutor.charges``: the mechanical check that cannot have
    a bad day runs first, and the model can only add to it.
    """

    INTAKE = "intake"
    DATA_INTEGRITY = "data_integrity"
    AUDIT = "audit"
    SWEEP = "sweep"
    GAUNTLET = "gauntlet"
    PROSECUTION = "prosecution"
    VERDICT = "verdict"
    LIFECYCLE = "lifecycle"


#: The order :class:`funnel.runner.TributeFunnel` walks the stages in.
STAGE_ORDER: Tuple[StageName, ...] = (
    StageName.INTAKE,
    StageName.DATA_INTEGRITY,
    StageName.AUDIT,
    StageName.SWEEP,
    StageName.GAUNTLET,
    StageName.PROSECUTION,
    StageName.VERDICT,
    StageName.LIFECYCLE,
)

#: Where each stage sits in the binding documents, quoted on every record.
STAGE_SOURCES: Dict[StageName, str] = {
    StageName.INTAKE: "SPEC §7 (manifest schema); CLAUDE.md — no mechanism, no entry",
    StageName.DATA_INTEGRITY: (
        "CLAUDE.md two-timestamp rule; the deterministic floor under SPEC §8 "
        "step 1's lookahead check"
    ),
    StageName.AUDIT: "SPEC §8 step 1 — LLM audit checklist",
    StageName.SWEEP: "SPEC §6 / §8 step 6 input; RULES §2 — every cell is a trial",
    StageName.GAUNTLET: "SPEC §8 steps 2-6 — purged CV, DSR, PBO, regimes, plateau",
    StageName.PROSECUTION: "SPEC §8 step 7 — the Prosecutor and the defense",
    StageName.VERDICT: "RULES §2 — what counts as a discovery",
    StageName.LIFECYCLE: "SPEC §9 — kill taxonomy, Cryochamber, revival",
}


class StageOutcome(str, Enum):
    """What one stage concluded.

    PASSED   — the stage's own condition holds; the funnel continues.
    FILED    — the stage produced a record rather than a pass/fail (the
               prosecution files memos; the verdict and lifecycle stages
               file the judgment). Not a pass, and never read as one.
    BLOCKED  — the stage found a defect that is fixable rather than fatal.
               The tribute keeps its current status: it is neither dead nor
               judged, it needs work.
    FAILED   — a hard fail (SPEC §8: "any hard fail → Graveyard or
               Cryochamber per taxonomy"), which :mod:`funnel.disposition`
               maps to a §9 destination.
    SKIPPED  — the funnel had already halted when this stage's turn came.

    An adverse outcome does not by itself stop the pipeline. Only the two
    gating stages — the data door and the step-1 audit — halt on one, because
    nothing downstream of them can be run honestly: a sweep over data with a
    two-timestamp violation produces numbers that mean nothing, and a
    prosecution has nothing to argue from. From the sweep onward every stage
    runs to completion even after a hard fail, for the reason
    ``gamemaker.gauntlet`` gives for not short-circuiting its own gates: RULES
    §7 reports every judged tribute with its numbers, a Graveyard entry needs
    a prosecutor memo (SPEC §7 ``death.prosecutor_memo``), and the cheapest
    time to have both is now. :class:`funnel.runner.TributeFunnel` documents
    the rule; this enum only records what each stage found.
    """

    PASSED = "PASSED"
    FILED = "FILED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


#: Outcomes reporting that a stage found something wrong. SKIPPED is not among
#: them — it is the consequence of a halt, never a finding.
ADVERSE_OUTCOMES = frozenset({StageOutcome.BLOCKED, StageOutcome.FAILED})


@dataclass(frozen=True)
class StageResult:
    """One stage's entry on the tribute record.

    ``summary`` is the one-sentence human reading. ``detail`` carries the
    numbers behind it, so the record can be audited without re-running the
    stage. ``artifact_keys`` names the artifacts this stage filed (see
    :mod:`funnel.record`) rather than duplicating their payloads.
    """

    stage: StageName
    outcome: StageOutcome
    summary: str
    detail: Mapping[str, Any] = field(default_factory=dict)
    artifact_keys: Tuple[str, ...] = ()
    source: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "artifact_keys", tuple(self.artifact_keys))
        if self.source is None:
            object.__setattr__(self, "source", STAGE_SOURCES[self.stage])

    @property
    def adverse(self) -> bool:
        """Whether this stage found something wrong. Not "did the funnel stop"."""
        return self.outcome in ADVERSE_OUTCOMES

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage.value,
            "outcome": self.outcome.value,
            "summary": self.summary,
            "source": self.source,
            "artifact_keys": list(self.artifact_keys),
            "detail": dict(self.detail),
        }


def skipped(stage: StageName, halted_at: StageName, reason: str) -> StageResult:
    """The record entry for a stage the funnel never reached."""
    return StageResult(
        stage=stage,
        outcome=StageOutcome.SKIPPED,
        summary=f"not run — the funnel halted at {halted_at.value}: {reason}",
        detail={"halted_at": halted_at.value, "halt_reason": reason},
    )
