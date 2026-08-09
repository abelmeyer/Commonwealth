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
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

from allocator import (
    AllocationPolicy,
    AllocationResult,
    AllocatorError,
    RegimeObservation,
    allocate,
)

from .contracts import Alerter, Clock, LiveRecordSource, ReconciliationSource, utc_now
from .skeleton import LoopMeta

log = logging.getLogger("flows.allocator")

ALLOCATOR_LOOP = LoopMeta(
    name="allocator-report",
    spec_ref="SPEC §16 loop 5 (Allocator/Report loop), §11, §12",
    schedule="0 7 * * *",  # daily morning report; reconciliation itself runs hourly (SPEC §12)
    depends_on=("recorder-health", "nightly-qc", "warden-sweep"),
)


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
    clock: Clock = utc_now,
) -> MorningReport:
    """One Allocator/Report pass: read, propose, render, alert. Never raises
    on a missing or degenerate allocation input — that becomes
    ``allocation_error`` in the report rather than an aborted run, because a
    reconciliation break is exactly the morning a human most needs the report
    to still show up.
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

    alerter.send(title="Morning report", message=report.render(), severity="info")

    return report


def default_dependencies():  # pragma: no cover - exercised only against real infra
    """Production dependency bundle. Two pieces genuinely do not exist
    anywhere in this repo yet, and this function says so loudly instead of
    stubbing something that looks like it works: a place that persists
    settled ``LiveReturnObservation``s per pod, and a place that persists
    ``reconcile.ReconciliationReport`` runs per pod (both are Phase 5/7
    Victors' Village execution-shell work). The alerter IS wireable today
    and is wired here.
    """
    import os

    from cornucopia.recorder.alerts import SlackAlerter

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
    }


def allocator_flow(*args, **kwargs):
    """Prefect-facing entry point — thin wrapper over ``generate_report``."""
    return generate_report(*args, **kwargs)
