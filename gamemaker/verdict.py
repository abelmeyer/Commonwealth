"""Structured, auditable verdicts for the Gamemaker gauntlet (SPEC §8, RULES §2).

A verdict that cannot be audited back to its inputs is not a verdict. Every
gate therefore carries four things, not one:

* the **status** — PASS / CONDITIONAL / FAIL / NOT_RUN,
* the **numbers** that produced it (``value`` plus the full ``detail`` record),
* the **threshold** it was compared against, quoted verbatim from the binding
  document, with that document named (:class:`Threshold`),
* the **comparison** as a human-readable sentence, so a reader can re-derive
  the status from the number and the rule without reading this code.

:class:`Verdict` collects the gates for SPEC §8 steps 2–6 and nothing else.
Steps 1 (LLM audit) and 7 (Prosecutor) are out of scope for this module, and
step 8 — the locked holdout — is *never* run here: RULES §1 locks it until a
tribute's single final judgment, so :data:`HOLDOUT_NOT_RUN` is a constant, not
a computed field. Reading it early would destroy the pre-registration that
gives every other number in this record its meaning.

Consequently a Verdict can never say ALIVE. RULES §2 makes ALIVE conjunctive
over seven conditions, only four of which live in this pipeline;
:attr:`Verdict.graduation_blocked_by` names the ones still outstanding.
"""
from __future__ import annotations

import json
from collections import abc
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

import numpy as np


class GateStatus(str, Enum):
    """Outcome of one gate. Ordering below is severity, not declaration order."""

    PASS = "PASS"
    CONDITIONAL = "CONDITIONAL"
    NOT_RUN = "NOT_RUN"
    FAIL = "FAIL"


# Severity for aggregating gates into an overall status: the worst gate wins.
# NOT_RUN ranks WORSE than CONDITIONAL deliberately. A CONDITIONAL gate was
# measured and partially met; a NOT_RUN gate produced no evidence at all, and
# an untested condition can never be treated as a satisfied one (RULES §2 is
# conjunctive). This ordering is also the only safe direction: it can withhold
# a PASS but can never manufacture one.
_SEVERITY: Dict[GateStatus, int] = {
    GateStatus.PASS: 0,
    GateStatus.CONDITIONAL: 1,
    GateStatus.NOT_RUN: 2,
    GateStatus.FAIL: 3,
}

HOLDOUT_NOT_RUN = (
    "not run — the locked holdout (SPEC §8 step 8) is read exactly once, at "
    "graduation. RULES §1: it must never be loaded, plotted, summarized or "
    "referenced before a tribute's single final judgment run."
)

# RULES §2 conditions this pipeline does not evaluate. Listed on every verdict
# so nobody mistakes "cleared steps 2–6" for "alive".
OUT_OF_SCOPE_CONDITIONS: Tuple[str, ...] = (
    "SPEC §8 step 1 — LLM audit checklist (not run here)",
    "SPEC §8 step 7 — Prosecutor's material objections answered in writing "
    "(not run here)",
    "SPEC §8 step 8 — locked holdout, consistent with in-sample direction "
    "(RULES §1: read once, at graduation)",
    "RULES §2 — positive expected net edge under the Arena cost model at "
    "intended size (not evaluated here)",
)


def worst(statuses: Iterable[GateStatus]) -> GateStatus:
    """The most severe status in ``statuses`` (PASS if empty is not allowed)."""
    items = list(statuses)
    if not items:
        raise ValueError("no gate statuses to aggregate")
    return max(items, key=lambda s: _SEVERITY[s])


@dataclass(frozen=True)
class Threshold:
    """The rule a gate was judged against, quoted from the binding document.

    ``rule`` is verbatim text — never a paraphrase, and never a number lifted
    out of its sentence. ``pre_registered`` is False when the binding document
    states a *qualitative* condition that this pipeline had to operationalize
    (RULES §2's "no catastrophic single-regime failure" is the only such
    case); ``operationalization`` then carries the concrete test applied, and
    the verdict flags it so a reader knows which numbers are pre-registered
    and which are this pipeline's construction.
    """

    statistic: str
    rule: str
    source: str
    bands: Optional[str] = None
    bands_source: Optional[str] = None
    operationalization: Optional[str] = None
    pre_registered: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "statistic": self.statistic,
            "rule": self.rule,
            "source": self.source,
            "bands": self.bands,
            "bands_source": self.bands_source,
            "operationalization": self.operationalization,
            "pre_registered": self.pre_registered,
        }


# ---------------------------------------------------------------------------
# The pre-registered thresholds, quoted. These constants are the single place
# the gauntlet reads its bars from; every gate cites one.
# ---------------------------------------------------------------------------

PURGED_CV_THRESHOLD = Threshold(
    statistic="purged K-fold CV with embargo",
    rule=(
        "Purged K-fold CV with embargo (implemented from López de Prado, AFML "
        "ch.7): purge overlapping label windows; embargo period after each "
        "test fold >= label horizon."
    ),
    source="SPEC §8 step 2",
    bands=(
        "No numeric bar is pre-registered for step 2: it is a protocol, and "
        "the returns it produces are what steps 3-4 judge. This gate is "
        "therefore structural — it certifies the protocol was applied and "
        "reports how much data purging removed."
    ),
    bands_source="SPEC §8 step 2",
)

DSR_THRESHOLD = Threshold(
    statistic="Deflated Sharpe Ratio",
    rule=(
        "DSR >= 0.80 with N = full MLflow trial count for its family+district "
        "scope (>=0.95 = strong)"
    ),
    source="RULES §2",
    bands="DSR >= 0.95 -> strong; 0.80-0.95 -> conditional (more data -> Cryochamber); < 0.80 -> fail",
    bands_source="SPEC §8 step 3",
)

PBO_THRESHOLD = Threshold(
    statistic="Probability of Backtest Overfitting (CSCV)",
    rule="PBO < 0.20",
    source="RULES §2",
    bands="PBO < 0.20 pass; 0.20-0.50 conditional; > 0.50 fail (and > 0.5 is a Graveyard offense, SPEC §9)",
    bands_source="SPEC §8 step 4",
)

REGIME_THRESHOLD = Threshold(
    statistic="per-regime return distribution",
    rule="no catastrophic single-regime failure",
    source="RULES §2",
    bands=(
        "must not lose catastrophically in any major regime; single-regime-only "
        "profits -> Cryochamber with regime predicate, not victory"
    ),
    bands_source="SPEC §8 step 5",
    operationalization=(
        "NOT pre-registered as a number. This pipeline operationalizes "
        "'catastrophic' as a regime whose Sharpe t-statistic (Sharpe * "
        "sqrt(n_obs)) is at or below the configured floor — a loss too large "
        "to be noise, in units that do not depend on the return frequency — "
        "and 'single-regime-only profits' as at most one regime with a "
        "positive Sharpe among regimes holding at least the configured "
        "minimum observations. Both numbers are caller-configurable "
        "(gamemaker.gauntlet.RegimePolicy) and are reported on every verdict."
    ),
    pre_registered=False,
)

PLATEAU_THRESHOLD = Threshold(
    statistic="parameter plateau",
    rule=(
        "parameter plateau (max Sharpe within 30% of neighborhood median under "
        "+/-50% perturbation)"
    ),
    source="RULES §2",
    bands=(
        "Amendment 3 (2026-08-05, BINDING): the plateau test passes only if the "
        "neighbourhood median Sharpe is positive, in addition to max <= 1.3 x median"
    ),
    bands_source="RULES Amendment 3",
)


@dataclass(frozen=True)
class GateResult:
    """One gate's outcome, with everything needed to re-derive it by hand."""

    gate: str
    spec_step: int
    status: GateStatus
    threshold: Threshold
    comparison: str
    reason: str = ""
    value: Optional[float] = None
    detail: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gate": self.gate,
            "spec_step": self.spec_step,
            "status": self.status.value,
            "value": _jsonable(self.value),
            "comparison": self.comparison,
            "reason": self.reason,
            "threshold": self.threshold.to_dict(),
            "detail": _jsonable(dict(self.detail)),
        }


@dataclass(frozen=True)
class Verdict:
    """The gauntlet's structured judgment over SPEC §8 steps 2–6.

    Never a graduation. :attr:`status` is the worst gate status; ``PASS`` means
    "cleared every statistical gate this pipeline runs", which is a necessary
    and *not* sufficient condition for RULES §2's ALIVE.
    """

    tribute_id: str
    gates: Tuple[GateResult, ...]
    n_trials: int
    holdout_status: str = HOLDOUT_NOT_RUN
    graduation_blocked_by: Tuple[str, ...] = OUT_OF_SCOPE_CONDITIONS
    metadata: Mapping[str, Any] = field(default_factory=dict)
    #: The exact per-period series the DSR gate scored (purged OOS when the
    #: protocol ran, else in-sample — ``metadata["dsr_returns_source"]`` says
    #: which). Carried so the funnel can persist it for the RULES §2 standing
    #: re-check (D-185/D-198). Deliberately NOT part of :meth:`to_dict`,
    #: ``repr`` or equality: the serialized verdict is unchanged, and no gate
    #: reads it back.
    dsr_returns: Optional[Tuple[float, ...]] = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.gates:
            raise ValueError("a verdict with no gates is not a verdict")
        if self.holdout_status != HOLDOUT_NOT_RUN:
            raise ValueError(
                "holdout_status is a constant: this pipeline stops at SPEC §8 "
                "step 6 and never reads the locked holdout (RULES §1)"
            )
        if not self.graduation_blocked_by:
            # Mirrors the holdout guard above (red-team H1, D-115): no verdict
            # this pipeline can produce has cleared the locked holdout, so an
            # empty blocker list is a forged "graduated" artifact, not a
            # judgment. The runner always stamps at least the out-of-scope
            # conditions; this makes that invariant structural rather than a
            # property of one call site.
            raise ValueError(
                "graduation_blocked_by must never be empty: nothing this "
                "pipeline produces has cleared the locked holdout (RULES §1), "
                "so a blocker-free verdict cannot exist (red-team H1, D-115)"
            )

    # -- aggregate ---------------------------------------------------------

    @property
    def status(self) -> GateStatus:
        return worst(g.status for g in self.gates)

    @property
    def failed_gates(self) -> Tuple[GateResult, ...]:
        return tuple(g for g in self.gates if g.status is GateStatus.FAIL)

    @property
    def unproven_gates(self) -> Tuple[GateResult, ...]:
        """Gates that are neither a clean pass nor an outright fail."""
        return tuple(
            g
            for g in self.gates
            if g.status in (GateStatus.CONDITIONAL, GateStatus.NOT_RUN)
        )

    def gate(self, name: str) -> GateResult:
        for g in self.gates:
            if g.gate == name:
                return g
        raise KeyError(f"no gate named {name!r}; have {[g.gate for g in self.gates]}")

    @property
    def disposition(self) -> str:
        """Where SPEC §9 sends this result — stated only where §9 states it.

        §9 names exactly one statistical outcome as permanent death: PBO > 0.5.
        Every other failure here is a *statistical* failure, which §9 lists
        under conditional death ("insufficient data for significance", "wrong
        regime"). Graveyard-vs-Cryochamber for those is a §9 judgment made by
        the integrator with the step 1/7 memos in hand — this module does not
        pretend to make it.
        """
        pbo = next((g for g in self.gates if g.gate == "pbo"), None)
        if pbo is not None and pbo.status is GateStatus.FAIL:
            return (
                "graveyard — PBO > 0.5 is permanent death (SPEC §9), no revival"
            )
        if self.status is GateStatus.FAIL:
            return (
                "cryochamber — statistical failure at SPEC §8 steps 2-6; "
                "Graveyard-vs-Cryochamber is the integrator's §9 call"
            )
        if self.status is GateStatus.PASS:
            return (
                "continues to SPEC §8 step 7 (Prosecutor); not alive until "
                "every RULES §2 condition holds"
            )
        return (
            "not established — one or more gates unproven; no graduation, and "
            "no §9 death claimed on this evidence"
        )

    # -- serialization -----------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tribute_id": self.tribute_id,
            "status": self.status.value,
            "disposition": self.disposition,
            "n_trials": self.n_trials,
            "scope": "SPEC §8 steps 2-6 (purged CV, DSR, PBO, regimes, plateau)",
            "holdout": self.holdout_status,
            "graduation_blocked_by": list(self.graduation_blocked_by),
            "gates": [g.to_dict() for g in self.gates],
            "metadata": _jsonable(dict(self.metadata)),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=False)

    def render(self) -> str:
        """Human-readable audit block: status, number, rule, in that order."""
        lines = [
            f"VERDICT {self.tribute_id}: {self.status.value}",
            f"  scope    SPEC §8 steps 2-6 · N = {self.n_trials} trials",
            f"  holdout  {self.holdout_status}",
            "",
        ]
        for g in self.gates:
            flag = "" if g.threshold.pre_registered else "  [threshold NOT pre-registered]"
            lines.append(f"  [{g.status.value:11s}] step {g.spec_step} · {g.gate}{flag}")
            lines.append(f"      {g.comparison}")
            lines.append(f"      rule: \"{g.threshold.rule}\" — {g.threshold.source}")
            if g.reason:
                lines.append(f"      note: {g.reason}")
        lines.append("")
        lines.append(f"  disposition: {self.disposition}")
        lines.append("  still required for RULES §2 ALIVE:")
        for item in self.graduation_blocked_by:
            lines.append(f"    - {item}")
        return "\n".join(lines)


def _jsonable(value: Any) -> Any:
    """Best-effort conversion of numpy/pandas scalars into JSON-safe values."""
    if isinstance(value, float):
        # -inf shows up in degenerate Sharpe records; keep the JSON valid.
        return value if np.isfinite(value) else str(value)
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, GateStatus):
        return value.value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        v = float(value)
        return v if np.isfinite(v) else str(v)
    if isinstance(value, np.ndarray):
        return [_jsonable(v) for v in value.tolist()]
    if isinstance(value, abc.Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in value]
    if isinstance(value, abc.Sequence) and not isinstance(value, (str, bytes)):
        return [_jsonable(v) for v in value]
    return str(value)
