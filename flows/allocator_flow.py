"""Allocator/Report loop (SPEC §16 loop 5, §11, §12) — wired, proposal-only.

``allocator/`` and ``reconcile/`` are both fully built (Track AB, merged
D-104; the reconciliation package). This module is the orchestration one
level up: read every pod's settled live track record and its latest SPEC
§12 reconciliation report, call ``allocator.allocate`` to compute target
weights, and render the morning report. It never reads a Sharpe ratio or a
return series itself — every number in the report comes from
``allocator.LiveTrackRecord``/``allocator.allocate``, which is the only
accepted carrier of performance (SPEC §11, Track AB deliverable 4).

**This loop proposes; it never applies.** ``allocator.allocate`` returns an
:class:`~allocator.AllocationResult` — a set of numbers plus their audit
trail — and this module's job stops at rendering that into text. There is no
order placement, no exchange client, no write path to any allocation table
anywhere in this file: per CLAUDE.md, "only the allocator + human approval
move capital", and this loop is the reporting half of that sentence, not the
approval. ``tests/flows/test_allocator_flow.py`` proves it the way
``tests/allocator/test_no_capital_access.py`` proves the allocator itself —
scanning the source for the verbs that would indicate otherwise.

**Reconciliation gates visibility, not computation.** SPEC §12: "any
mismatch alerts and halts new orders." This loop alerts loudly the moment
any pod's ``ReconciliationReport.halt_trading`` is true, and the rendered
report always lists exactly which pods are halted — but it still computes
and reports a proposed allocation across every pod with a live track
record, halted or not. Withholding the proposal on a reconciliation break
would just be a different way of failing to say what happened; degrading
the halted pod's own allocation (via the SPEC §11 drawdown ladder, or a
human reading this report) is a separate, deliberate decision this module
does not make on anyone's behalf.

**The report is written down, not just announced.** Until now this loop's
whole output was an in-memory string plus one Slack message — nothing an
auditor, the quarterly memo, the paper or the Capitol site could ever read
back, because a chat notification is not a record. ``generate_report`` now
also writes a dated, append-only JSON artifact through
``flows.artifacts.ArtifactStore`` (``capitol/CONTRACT.md`` v1 envelope),
**alongside the alert and never instead of it**. Three properties of that
artifact are load-bearing and are pinned by tests:

* the reconciliation verdict and the SPEC §12 HALT state are first-class
  fields, not prose to be grepped out of a rendered document;
* the allocation half is named ``proposed_allocation`` and carries
  ``is_proposal: true`` / ``applied: false`` / ``requires_human_approval:
  true`` — nothing in the file may read as an allocation that was put into
  effect, because a file outlives the person who knows it was only a
  proposal;
* a failed write is alerted and recorded on the returned report
  (``persist_error``); it never silently produces a run with no record.

Two production wiring pieces do not exist anywhere in this repo yet — see
:func:`default_dependencies` — so, like ``flows/warden.py`` does for
``lifecycle``, they stay duck-typed contracts (``flows.contracts.
LiveRecordSource``, ``ReconciliationSource``) rather than something faked to
look complete.

Alerts are one-way (``flows/__init__.py`` invariant 2) and this module never
touches the recorder (invariant 1) — enforced for every module in this
package by ``tests/flows/test_invariants.py``.
"""
from __future__ import annotations

import datetime as _dt
import logging
from dataclasses import dataclass, field, replace
from typing import Any, Optional, Sequence

from allocator import (
    AllocationPolicy,
    AllocationResult,
    AllocatorError,
    RegimeObservation,
    allocate,
)

from .artifacts import iso_utc, persist_or_alert
from .contracts import Alerter, ArtifactSink, Clock, LiveRecordSource, ReconciliationSource, utc_now
from .skeleton import LoopMeta

log = logging.getLogger("flows.allocator")

ALLOCATOR_LOOP = LoopMeta(
    name="allocator-report",
    spec_ref="SPEC §16 loop 5 (Allocator/Report loop), §11, §12",
    schedule="0 7 * * *",  # daily morning report; reconciliation itself runs hourly (SPEC §12)
    depends_on=("recorder-health", "nightly-qc", "warden-sweep"),
)

#: Artifact name under ``data/flows/`` (``flows.artifacts``).
ARTIFACT_NAME = "morning_report"

#: The sentence that has to survive contact with a file nobody remembers
#: writing. Repeated as a field rather than left to the rendered markdown so
#: a machine reader cannot miss it either.
PROPOSAL_DISCLAIMER = (
    "PROPOSAL ONLY — these weights were computed and written down; they were NOT put into "
    "effect. Nothing in this loop places, sizes, cancels or approves an order. Only the "
    "allocator plus explicit human approval move capital (CLAUDE.md)."
)

#: Same sentence for the run as a whole.
ACTION_TAKEN = "none: this loop reads, proposes and records; it takes no trading action"


@dataclass(frozen=True)
class PodReconciliationStatus:
    """One pod's SPEC §12 status, as of this report."""

    pod_id: str
    clean: bool
    halt_trading: bool
    discrepancy_count: int

    @classmethod
    def from_report(cls, pod_id: str, report: Any) -> "PodReconciliationStatus":
        return cls(
            pod_id=pod_id,
            clean=bool(report.clean),
            halt_trading=bool(report.halt_trading),
            discrepancy_count=len(report.discrepancies),
        )

    def as_record(self) -> "dict[str, Any]":
        return {
            "pod_id": self.pod_id,
            "clean": self.clean,
            "halt_trading": self.halt_trading,
            "new_orders_blocked": self.halt_trading,  # SPEC §12, spelled out
            "discrepancy_count": self.discrepancy_count,
        }


@dataclass(frozen=True)
class MorningReport:
    """The whole loop's output: reconciliation status per pod, plus the
    proposed (never-applied) allocation. Both halves render into one
    markdown document for Mission Control / the operator.
    """

    ran_at: Any  # pd.Timestamp; left untyped to avoid a hard pandas import here
    reconciliation: "tuple[PodReconciliationStatus, ...]" = field(default_factory=tuple)
    allocation: Optional[AllocationResult] = None
    allocation_error: Optional[str] = None
    #: Where this report was written down, once it has been. ``None`` with a
    #: ``persist_error`` means the run happened and the record did not — the
    #: one outcome this loop must never report as success.
    persisted_path: Optional[str] = None
    persist_error: Optional[str] = None

    @property
    def halted_pods(self) -> "tuple[str, ...]":
        return tuple(sorted(s.pod_id for s in self.reconciliation if s.halt_trading))

    @property
    def reconciliation_clean(self) -> bool:
        return not self.halted_pods

    def render(self) -> str:
        lines = [f"# Morning report — {self.ran_at}", ""]

        lines.append("## Reconciliation (SPEC §12)")
        if not self.reconciliation:
            lines.append("No reconciliation reports available for this run.")
        elif self.reconciliation_clean:
            lines.append(f"All {len(self.reconciliation)} pod(s) reconciled clean.")
        else:
            lines.append(
                f"HALTED — new orders blocked for {len(self.halted_pods)} pod(s): "
                f"{', '.join(self.halted_pods)}"
            )
        for status in sorted(self.reconciliation, key=lambda s: s.pod_id):
            state = "clean" if status.clean else f"{status.discrepancy_count} discrepancy(ies)"
            lines.append(f"  - {status.pod_id}: {state}")

        lines.append("")
        lines.append(
            "## Proposed allocation (SPEC §11) — PROPOSAL ONLY, "
            "requires explicit human approval to apply (CLAUDE.md)"
        )
        if self.allocation is not None:
            lines.append(self.allocation.explain())
        else:
            lines.append(f"No allocation computed this run: {self.allocation_error}")

        return "\n".join(lines)

    # -- the durable record ---------------------------------------------------

    def proposal_record(self) -> "dict[str, Any]":
        """The allocation half of the artifact.

        Four flags carry the same fact in four ways — key name
        (``proposed_weights``, never ``weights``), ``is_proposal``,
        ``applied``, ``requires_human_approval`` — because this file will
        eventually be read by someone who was not here today, and by a site
        that renders it. A reader who checks any one of them gets the truth.
        """
        record: "dict[str, Any]" = {
            "is_proposal": True,
            "applied": False,
            "requires_human_approval": True,
            "disclaimer": PROPOSAL_DISCLAIMER,
            "computed": self.allocation is not None,
        }
        if self.allocation is None:
            record["not_computed_because"] = self.allocation_error or "unknown"
            return record

        allocation = self.allocation
        record["method"] = str(allocation.policy.method)
        record["pod_ids"] = list(allocation.pod_ids)
        record["proposed_weights"] = {
            pod: float(weight) for pod, weight in sorted(allocation.weights.items())
        }
        record["proposed_cash_weight"] = float(allocation.cash_weight)
        record["proposed_total_allocated"] = float(allocation.total_allocated)
        record["ladder_rungs"] = {
            pod: rung.value for pod, rung in sorted(allocation.rungs.items())
        }
        record["regime_reason"] = str(allocation.regime_decision.reason)
        record["reasoning"] = allocation.explain()
        if allocation.as_of is not None:
            record["as_of"] = allocation.as_of.isoformat()
        if allocation.shrinkage is not None:
            record["shrinkage"] = float(allocation.shrinkage)
        return record

    def artifact_data(self) -> "dict[str, Any]":
        """The ``data`` half of the ``capitol/CONTRACT.md`` envelope."""
        stamp = iso_utc(self.ran_at)
        return {
            "date": stamp[:10],
            "ran_at_utc": stamp,
            "action_taken": ACTION_TAKEN,
            "reconciliation": {
                "spec_ref": "SPEC §12 — any mismatch alerts and halts new orders",
                "reports_read": len(self.reconciliation),
                "clean": self.reconciliation_clean,
                "halted": bool(self.halted_pods),
                "halted_pods": list(self.halted_pods),
                "new_orders_blocked_for": list(self.halted_pods),
                "pods": [
                    status.as_record()
                    for status in sorted(self.reconciliation, key=lambda s: s.pod_id)
                ],
            },
            "proposed_allocation": self.proposal_record(),
            "rendered_report": self.render(),
        }

    def artifact_status(self) -> "tuple[str, Optional[str]]":
        """``(status, note)`` per ``capitol/CONTRACT.md`` §3.

        ``live`` needs something real in the file. A run with neither a
        reconciliation report nor a computed proposal is ``empty`` — the loop
        ran and there was truthfully nothing to say — and the note names what
        would fill it. Neither is ever reported as the other.
        """
        if self.reconciliation or self.allocation is not None:
            return "live", None
        return "empty", (
            "no reconciliation reports and no live track records yet: this loop reports on "
            "pods trading real capital, and none exist before the first victor is funded "
            f"(no allocation this run because {self.allocation_error or 'no inputs'})"
        )


def generate_report(
    live_record_source: LiveRecordSource,
    reconciliation_source: ReconciliationSource,
    alerter: Alerter,
    *,
    policy: Optional[AllocationPolicy] = None,
    regime_history: Sequence[RegimeObservation] = (),
    current_regime: Optional[str] = None,
    last_rotation_on: Optional[_dt.date] = None,
    as_of: Optional[_dt.date] = None,
    store: Optional[ArtifactSink] = None,
    clock: Clock = utc_now,
) -> MorningReport:
    """One Allocator/Report pass: read, propose, render, alert, record. Never
    raises on a missing or degenerate allocation input — that becomes
    ``allocation_error`` in the report rather than an aborted run, because a
    reconciliation break is exactly the morning a human most needs the report
    to still show up.

    ``store`` is optional so this function stays a pure computation when a
    caller (or a test) wants one; production wiring always passes one, and a
    run without a store leaves no trace beyond the alert, which is the
    condition this loop was fixed to stop being the default.
    """
    ran_at = clock()

    reports = dict(reconciliation_source.latest_reports())
    reconciliation = tuple(
        PodReconciliationStatus.from_report(pod_id, report)
        for pod_id, report in sorted(reports.items())
    )
    halted = tuple(sorted(s.pod_id for s in reconciliation if s.halt_trading))
    if halted:
        alerter.send(
            title="Reconciliation break — new orders halted",
            message=(
                f"{len(halted)} pod(s) failed reconciliation and are halted for new orders "
                f"(SPEC §12, any mismatch): {', '.join(halted)}."
            ),
            severity="error",
        )

    live_records = tuple(live_record_source.live_track_records())
    allocation: Optional[AllocationResult] = None
    allocation_error: Optional[str] = None
    if not live_records:
        allocation_error = "no live track records available yet"
    else:
        try:
            allocation = allocate(
                live_records,
                policy=policy,
                regime_history=regime_history,
                current_regime=current_regime,
                last_rotation_on=last_rotation_on,
                as_of=as_of,
            )
        except AllocatorError as exc:
            log.warning("allocator loop: could not compute a proposal this run: %s", exc)
            allocation_error = str(exc)

    report = MorningReport(
        ran_at=ran_at,
        reconciliation=reconciliation,
        allocation=allocation,
        allocation_error=allocation_error,
    )

    if store is not None:
        report = _persist(report, store, alerter)

    alerter.send(title="Morning report", message=report.render(), severity="info")

    return report


def _persist(report: MorningReport, store: ArtifactSink, alerter: Alerter) -> MorningReport:
    """Write the report down. A failure here is alerted and recorded on the
    returned report, and does NOT abort the run: the alert below still
    carries the full document, so a broken store loses the archive copy, not
    the morning's information. What it must never do is pass silently — the
    whole point of this artifact is that "we computed it and it's gone" stops
    being an acceptable outcome.
    """
    status, note = report.artifact_status()
    path, error = persist_or_alert(
        store,
        alerter,
        ARTIFACT_NAME,
        report.artifact_data(),
        ran_at=report.ran_at,
        status=status,
        source="flows.allocator_flow.generate_report (SPEC §16 loop 5)",
        what="The morning report",
        note=note,
    )
    return replace(report, persisted_path=path, persist_error=error)


def default_dependencies():  # pragma: no cover - exercised only against real infra
    """Production dependency bundle. Two pieces genuinely do not exist
    anywhere in this repo yet, and this function says so loudly instead of
    stubbing something that looks like it works: a place that persists
    settled ``LiveReturnObservation``s per pod, and a place that persists
    ``reconcile.ReconciliationReport`` runs per pod (both are Phase 5/7
    Victors' Village execution-shell work). The alerter and the artifact
    store ARE wireable today and are wired here — the store is a directory
    and a JSON writer, with no server, credential or client behind it, so
    there is nothing to defer and nothing that can break a deployment
    definition (D-112).
    """
    import os

    from cornucopia.recorder.alerts import SlackAlerter

    from .artifacts import ArtifactStore

    class _NotBuilt:
        """Raises on first use, naming exactly what has no implementation
        yet — see the module docstring's flagged gap."""

        def __init__(self, what: str) -> None:
            self._what = what

        def __getattr__(self, _name: str) -> Any:
            raise NotImplementedError(
                f"{self._what} does not exist in this repo yet. Wire a real implementation "
                "here (flows.allocator_flow.default_dependencies) before scheduling this "
                "loop against Prefect."
            )

    return {
        "live_record_source": _NotBuilt(
            "a source of settled, reconciled LiveReturnObservations per pod "
            "(Victors' Village execution/reconciliation persistence, Phase 5/7)"
        ),
        "reconciliation_source": _NotBuilt(
            "a source of persisted SPEC §12 ReconciliationReports per pod"
        ),
        "alerter": SlackAlerter(os.environ.get("ALLOCATOR_SLACK_WEBHOOK_URL")),
        "store": ArtifactStore(),
    }


def allocator_flow(*args, **kwargs):
    """Prefect-facing entry point — thin wrapper over ``generate_report``."""
    return generate_report(*args, **kwargs)
