"""Reconciliation loop (SPEC §12) — hourly, surfacing and recording only.

SPEC §12 requires an hourly internal-position vs. exchange-position check
where "any mismatch alerts and halts new orders". Two halves of that sentence
live in different places, and it matters which one this module is.

**What this loop is.** The hourly job that reads the latest SPEC §12
reconciliation report per pod, alerts the moment any of them halts trading,
and writes the verdict down as a dated artifact so an hour with a break is
still legible tomorrow. Until this existed, the reconciliation verdict was
read once a day, inside the morning report, and stored nowhere at all — so a
break that appeared at 09:00 and was cleared by 06:00 the next morning left
no trace anywhere in the system.

**What this loop is NOT, and will not fake.** It does not *perform* the
comparison and it does not halt anything.

* Performing it means calling ``reconcile.reconcile`` with our internal fills
  and a venue statement. ``reconcile/`` is built and tested, but a venue
  statement source needs live exchange credentials and the Victors' Village
  execution shell, neither of which exists in this repo. Rather than invent a
  fetcher, this loop reads through the ``flows.contracts.
  ReconciliationSource`` seam the package already had for exactly this case,
  and :func:`default_dependencies` leaves the production implementation as
  the loud ``NotImplementedError`` placeholder ``flows/allocator_flow.py``
  and ``flows/mentor_flow.py`` already use. Scheduling this loop against a
  real Prefect server before that is wired will fail every hour, loudly and
  visibly, which is the correct behaviour for a safety check that is not
  actually running — the failure mode a fabricated "all clear" would hide.
* Halting is an execution-shell action. ``reconcile/`` says it itself: the
  report's ``halt_trading`` flag "is a signal for a caller to act on, not an
  action taken here". Nothing in ``flows/`` may write orders, allocations or
  risk config (CLAUDE.md), so this loop cannot be the caller that acts. It
  makes the halt *impossible to miss* — an error alert within the hour and a
  permanent record — and that is the whole of its job.

Per-pod isolation, mirroring the other loops here: one pod's malformed
report is recorded against that pod and the sweep continues, because a sweep
that aborts on the first bad report is a sweep that hides every other pod's
halt state. Only a genuinely unexpected per-pod exception makes
:func:`run_once` raise, and only after every pod has been read.

Alerts are one-way (``flows/__init__.py`` invariant 2) and nothing here
touches the recorder (invariant 1).

``python -m flows.reconcile_flow`` is the standing-unit entry point
(``deploy/commonwealth-reconcile.{service,timer}``): see :func:`_main` /
:func:`_run_cli` at the bottom of this module for the CLI and its exit-code
contract, and :class:`ReconcileFlowConfig` for the environment it reads.
"""
from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass, field, replace
from typing import Any, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from .allocator_flow import PodReconciliationStatus
from .artifacts import iso_utc, persist_or_alert
from .contracts import Alerter, ArtifactSink, Clock, ReconciliationSource, utc_now
from .skeleton import LoopMeta

log = logging.getLogger("flows.reconcile")


class ReconcileFlowConfig(BaseSettings):
    """Runtime configuration for ``python -m flows.reconcile_flow`` — same
    pydantic-settings pattern as ``cornucopia.kalshi.config.KalshiPollerConfig``
    (prefix, ``.env``, unknown keys ignored). Read once at CLI/deployment-
    definition start; every function above takes its dependencies as call
    arguments and never reads the environment itself.

    Same variable and same name :func:`default_dependencies` already read via
    raw ``os.environ`` before this class existed.
    """

    model_config = SettingsConfigDict(env_prefix="RECONCILE_", env_file=".env", extra="ignore")

    slack_webhook_url: Optional[str] = Field(default=None)

RECONCILE_LOOP = LoopMeta(
    name="reconciliation-sweep",
    spec_ref="SPEC §12 (hourly reconciliation; any mismatch alerts and halts new orders)",
    schedule="0 * * * *",  # hourly, as SPEC §12 requires
    depends_on=(),  # reads persisted reconciliation reports; no other loop feeds it
)

#: Artifact name under ``data/flows/`` (``flows.artifacts``).
ARTIFACT_NAME = "reconciliation"

#: Said on the run as a whole, because a file that records a halt must not be
#: mistaken for the thing that performed one.
ACTION_TAKEN = (
    "none: this loop reads reconciliation reports, alerts and records them; halting new "
    "orders is the execution shell's action, not this loop's"
)


@dataclass(frozen=True)
class ReconciliationSweepResult:
    ran_at: Any  # pd.Timestamp; left untyped to avoid a hard pandas import here
    statuses: "tuple[PodReconciliationStatus, ...]" = field(default_factory=tuple)
    unreadable: "tuple[tuple[str, str], ...]" = field(default_factory=tuple)  # (pod_id, error)
    persisted_path: Optional[str] = None
    persist_error: Optional[str] = None

    @property
    def halted_pods(self) -> "tuple[str, ...]":
        return tuple(sorted(s.pod_id for s in self.statuses if s.halt_trading))

    @property
    def clean(self) -> bool:
        """Vacuously true with no reports — and the artifact's ``status`` says
        which of "nothing is wrong" and "nothing was read" produced it."""
        return not self.halted_pods

    @property
    def failed(self) -> "tuple[str, ...]":
        return tuple(pod_id for pod_id, _ in self.unreadable)

    @property
    def ok(self) -> bool:
        return not self.unreadable

    def summary(self) -> str:
        return (
            f"reconciliation sweep @ {self.ran_at}: {len(self.statuses)} pod report(s), "
            f"{len(self.halted_pods)} halted, {len(self.unreadable)} unreadable"
        )

    def render(self) -> str:
        lines = [self.summary(), ""]
        if not self.statuses and not self.unreadable:
            lines.append("No reconciliation reports available for this hour.")
        elif self.halted_pods:
            lines.append(
                f"HALTED — new orders must be blocked for {len(self.halted_pods)} pod(s): "
                f"{', '.join(self.halted_pods)} (SPEC §12: any mismatch halts new orders)."
            )
        else:
            lines.append(f"All {len(self.statuses)} pod(s) reconciled clean.")
        for status in sorted(self.statuses, key=lambda s: s.pod_id):
            state = "clean" if status.clean else f"{status.discrepancy_count} discrepancy(ies)"
            lines.append(f"  - {status.pod_id}: {state}")
        for pod_id, error in self.unreadable:
            lines.append(f"  - {pod_id}: UNREADABLE report ({error})")
        lines.append("")
        lines.append(f"Action taken by this loop: {ACTION_TAKEN}.")
        return "\n".join(lines)

    def artifact_data(self) -> "dict[str, Any]":
        stamp = iso_utc(self.ran_at)
        return {
            "date": stamp[:10],
            "ran_at_utc": stamp,
            "spec_ref": "SPEC §12 — any mismatch alerts and halts new orders",
            "action_taken": ACTION_TAKEN,
            "reports_read": len(self.statuses),
            "clean": self.clean,
            "halted": bool(self.halted_pods),
            "halted_pods": list(self.halted_pods),
            "new_orders_blocked_for": list(self.halted_pods),
            "pods": [s.as_record() for s in sorted(self.statuses, key=lambda s: s.pod_id)],
            "unreadable": [{"pod_id": pod_id, "error": error} for pod_id, error in self.unreadable],
            "rendered_report": self.render(),
        }

    def artifact_status(self) -> "tuple[str, Optional[str]]":
        if self.statuses:
            return "live", None
        if self.unreadable:
            return "unavailable", (
                f"{len(self.unreadable)} pod report(s) could not be read and no pod reported "
                "cleanly: this hour's reconciliation state is UNKNOWN, which is not the same "
                "as clean"
            )
        return "empty", (
            "no pod has a reconciliation report yet: reconciliation compares internal fills "
            "against a venue statement, and no pod is trading real capital"
        )


class ReconciliationSweepError(RuntimeError):
    """Raised by :func:`run_once` (not :func:`sweep_once`) when one or more
    pod reports could not be read, after every pod was given a turn. An
    unreadable report is NOT treated as clean anywhere in this module.
    """

    def __init__(self, result: ReconciliationSweepResult) -> None:
        super().__init__(
            f"{len(result.unreadable)} pod reconciliation report(s) could not be read: "
            f"{result.failed}"
        )
        self.result = result


def sweep_once(
    reconciliation_source: ReconciliationSource,
    alerter: Alerter,
    *,
    store: Optional[ArtifactSink] = None,
    clock: Clock = utc_now,
) -> ReconciliationSweepResult:
    """One hourly pass: read every pod's latest report, alert on any halt,
    record the verdict. Never raises on one pod's malformed report — that pod
    becomes an ``unreadable`` entry and the sweep continues. Use
    :func:`run_once` to turn a non-empty ``unreadable`` into a hard failure
    for Prefect.

    A failure of the SOURCE ITSELF is not caught here and propagates: if we
    cannot even ask what the reconciliation state is, there is no partial
    answer to record, and a silent empty sweep would be indistinguishable
    from "every pod is clean" — the single most dangerous thing this loop
    could report.
    """
    ran_at = clock()
    reports = dict(reconciliation_source.latest_reports())

    statuses: "list[PodReconciliationStatus]" = []
    unreadable: "list[tuple[str, str]]" = []
    for pod_id, report in sorted(reports.items()):
        try:
            statuses.append(PodReconciliationStatus.from_report(pod_id, report))
        except Exception as exc:  # noqa: BLE001 - isolate this pod, keep sweeping
            log.exception("reconciliation loop: could not read the report for %s", pod_id)
            unreadable.append((pod_id, repr(exc)))

    result = ReconciliationSweepResult(
        ran_at=ran_at, statuses=tuple(statuses), unreadable=tuple(unreadable)
    )

    if result.halted_pods:
        alerter.send(
            title="Reconciliation break — new orders halted",
            message=(
                f"{len(result.halted_pods)} pod(s) failed reconciliation and are halted for new "
                f"orders (SPEC §12, any mismatch): {', '.join(result.halted_pods)}."
            ),
            severity="error",
        )
    if unreadable:
        alerter.send(
            title="Reconciliation report unreadable",
            message=(
                f"{len(unreadable)} pod(s) have a reconciliation report this loop could not "
                f"read: {', '.join(result.failed)}. An unreadable report is an UNKNOWN "
                "reconciliation state, not a clean one."
            ),
            severity="error",
        )

    if store is not None:
        status, note = result.artifact_status()
        path, error = persist_or_alert(
            store,
            alerter,
            ARTIFACT_NAME,
            result.artifact_data(),
            ran_at=ran_at,
            status=status,
            source="flows.reconcile_flow.sweep_once (SPEC §12)",
            what="The reconciliation sweep",
            note=note,
        )
        result = replace(result, persisted_path=path, persist_error=error)

    return result


def run_once(
    reconciliation_source: ReconciliationSource,
    alerter: Alerter,
    *,
    store: Optional[ArtifactSink] = None,
    clock: Clock = utc_now,
) -> ReconciliationSweepResult:
    """:func:`sweep_once` plus turning any unreadable report into a hard
    failure (:class:`ReconciliationSweepError`) once every pod has been read —
    the same split as ``flows.warden.sweep_once``/``run_once``.
    """
    result = sweep_once(reconciliation_source, alerter, store=store, clock=clock)
    if not result.ok:
        raise ReconciliationSweepError(result)
    return result


def default_dependencies(config: Optional[ReconcileFlowConfig] = None):  # pragma: no cover - exercised only against real infra
    """Production dependency bundle.

    The reconciliation source is the SAME genuinely-unbuilt piece
    ``flows.allocator_flow.default_dependencies`` flags: somewhere that
    persists ``reconcile.ReconciliationReport`` runs per pod. It stays a loud
    placeholder here rather than being satisfied by, say, running
    ``reconcile.reconcile`` against an empty venue statement — which would
    reconcile cleanly, every hour, forever, and would be the most damaging
    possible lie this repo could tell about itself.

    The alerter and the artifact store are real and are wired. ``config``
    defaults to :class:`ReconcileFlowConfig` read from the environment/
    ``.env`` — a small, documented seam so ``python -m flows.reconcile_flow``
    (see :func:`_main`) can pass one already-parsed config object instead of
    this function re-reading ``os.environ`` a second time.
    """
    from cornucopia.recorder.alerts import SlackAlerter

    from .artifacts import ArtifactStore

    config = config if config is not None else ReconcileFlowConfig()

    class _NotBuilt:
        """Raises on first use, naming exactly what has no implementation yet."""

        def __init__(self, what: str) -> None:
            self._what = what

        def __getattr__(self, _name: str) -> Any:
            raise NotImplementedError(
                f"{self._what} does not exist in this repo yet. Wire a real implementation "
                "here (flows.reconcile_flow.default_dependencies) before scheduling this loop "
                "against Prefect."
            )

    return {
        "reconciliation_source": _NotBuilt(
            "a source of persisted SPEC §12 ReconciliationReports per pod (the same gap "
            "flows.allocator_flow.default_dependencies flags; Victors' Village "
            "execution/reconciliation persistence, Phase 5/7)"
        ),
        "alerter": SlackAlerter(config.slack_webhook_url),
        "store": ArtifactStore(),
    }


def reconcile_flow(*args, **kwargs):
    """Prefect-facing entry point — thin wrapper over :func:`run_once`."""
    return run_once(*args, **kwargs)


def _run_cli(deps: "dict[str, Any]") -> "tuple[int, str]":
    """Dependencies in, ``(exit code, one summary line)`` out — see
    ``flows.bench_flow._run_cli`` for why this is kept separate from
    :func:`_main`.

    Exit 0: the hour's sweep read at least one pod's reconciliation report.
    Exit 2: honestly nothing to do — no pod has a reconciliation report yet
    (no pod is trading real capital). Exit 1: the sweep failed outright — an
    unbuilt production dependency (:func:`default_dependencies`'s
    ``reconciliation_source`` placeholder raises ``NotImplementedError``) or
    an unreadable pod report (:class:`ReconciliationSweepError` — an
    unreadable report is never scored as clean).
    """
    try:
        result = run_once(deps["reconciliation_source"], deps["alerter"], store=deps.get("store"))
    except (NotImplementedError, ReconciliationSweepError) as exc:
        return 1, f"reconciliation flow FAILED: {exc}"

    status, note = result.artifact_status()
    if status == "empty":
        return 2, f"reconciliation flow: nothing to do -- {note}"
    return 0, f"reconciliation flow done: {result.summary()}"


def _main(argv: Optional["list[str]"] = None) -> int:  # pragma: no cover - exercised only as a systemd ExecStart; _run_cli carries the tested logic
    """Entry point for ``deploy/commonwealth-reconcile.service`` (see
    ``deploy/``): one hourly reconciliation sweep, default (real)
    dependencies built from :class:`ReconcileFlowConfig`. See
    :func:`_run_cli` for the exit codes this returns.
    """
    parser = argparse.ArgumentParser(description="Hourly reconciliation sweep (SPEC §12)")
    parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    code, line = _run_cli(default_dependencies(ReconcileFlowConfig()))
    (log.info if code == 0 else log.error)(line)
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
