"""The Warden loop (SPEC §9, §16 loop 4) — the one standing loop that is
actually complete in this package.

Nightly (Prefect-scheduled, see ``deploy.py``): sweep every Cryochamber
record, evaluate its revival predicates against Cornucopia + Observatory, and
when — and only when — **all** of a tribute's predicates hold simultaneously
(SPEC §7's worked example is explicit: all, not any), alert and re-enter the
tribute via revival. ``sweep_once`` below is the whole loop as a pure
function: no Prefect, no lifecycle import, no network — everything is
injected, so it is deterministic and fully covered under test
(``tests/flows/test_warden.py``). ``deploy.py`` is the only place this logic
is ever wrapped in ``@flow``/``@task``.

``default_dependencies`` is where the loop meets the real system — the
committed Cryochamber, the Observatory's readings, the reviver — and it is
built lazily and inertly so that merely *describing* the deployment needs
none of them (D-112). Two things run it: the Prefect deployment in
``deploy.py``, and ``_main`` below, which is the ``ExecStart`` of
``deploy/commonwealth-warden.service`` — the nightly systemd timer that is
how the droplet actually runs its standing jobs (D-150).

Per-tribute atomicity: each tribute's outcome is decided by at most one call
to ``reviver.revive(tribute_id)``. If that call raises — the production
stand-in for "the sweep crashed mid-transition" — the tribute's own record is
never touched by this module (we hold no partial local state for it, and we
never call anything else on its behalf), it is recorded as failed, and the
sweep moves on to the next tribute rather than aborting outright. A run with
any failures still surfaces as a hard failure via ``WardenSweepError`` after
every tribute has been given a chance, so Prefect sees it and nothing is
silently swallowed — but no revived tribute and no failed tribute is ever
left half-transitioned by *this* module. (Whether ``lifecycle.revival.revive``
itself is atomic on its own side is lifecycle's contract to keep, not this
module's to enforce — this module only ever makes one all-or-nothing call
into it per tribute.)

Hard invariants (see ``flows/__init__.py``): this module never touches the
recorder, and ``Alerter`` here is fire-and-forget — nothing reads a reply.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from .contracts import Alerter, Clock, PredicateChecker, Registry, Reviver, utc_now

log = logging.getLogger("flows.warden")


@dataclass(frozen=True)
class WardenOutcome:
    tribute_id: str
    predicates_checked: int
    predicates_held: int
    revived: bool
    error: Optional[str] = None

    @property
    def all_predicates_held(self) -> bool:
        return self.predicates_checked > 0 and self.predicates_held == self.predicates_checked


@dataclass(frozen=True)
class WardenSweepResult:
    ran_at: Any  # pd.Timestamp; left untyped to avoid a hard pandas import here
    outcomes: "list[WardenOutcome]" = field(default_factory=list)
    revived: "list[str]" = field(default_factory=list)
    failed: "list[str]" = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failed

    def summary(self) -> str:
        return (
            f"warden sweep @ {self.ran_at}: {len(self.outcomes)} evaluated, "
            f"{len(self.revived)} revived, {len(self.failed)} failed"
        )


class WardenSweepError(RuntimeError):
    """Raised by ``run_once`` (not ``sweep_once``) when one or more tributes
    failed evaluation or revival, after every tribute was given a chance.
    Carries the full result so nothing about the successful half is lost.
    """

    def __init__(self, result: WardenSweepResult) -> None:
        super().__init__(
            f"{len(result.failed)} tribute(s) failed Warden evaluation/revival: {result.failed}"
        )
        self.result = result


def sweep_once(
    registry: Registry,
    predicate_checker: PredicateChecker,
    reviver: Reviver,
    alerter: Alerter,
    clock: Clock = utc_now,
) -> WardenSweepResult:
    """One full Warden pass. Never raises on a per-tribute failure — collects
    it into ``result.failed`` and continues, so one bad tribute cannot hide
    the others' outcomes. Use ``run_once`` to turn a non-empty ``failed`` into
    a hard failure for Prefect.
    """
    ran_at = clock()
    outcomes: "list[WardenOutcome]" = []
    revived: "list[str]" = []
    failed: "list[str]" = []

    for tribute in registry.list_cryo_tributes():
        predicates = list(getattr(tribute, "revival_predicates", None) or [])
        tribute_id = tribute.id

        if not predicates:
            # No machine-checkable predicates recorded — nothing to evaluate,
            # nothing to trip. Not a failure; just never revives on its own.
            outcomes.append(WardenOutcome(tribute_id, 0, 0, False))
            continue

        try:
            held_flags = [predicate_checker.holds(tribute_id, p) for p in predicates]
        except Exception as exc:  # noqa: BLE001 - isolate this tribute, keep sweeping
            log.exception("warden: predicate evaluation failed for %s", tribute_id)
            outcomes.append(
                WardenOutcome(tribute_id, len(predicates), 0, False, error=repr(exc))
            )
            failed.append(tribute_id)
            continue

        held_count = sum(1 for held in held_flags if held)
        all_held = held_count == len(predicates)  # ALL, not ANY — SPEC §7 worked example

        if not all_held:
            outcomes.append(WardenOutcome(tribute_id, len(predicates), held_count, False))
            continue

        try:
            reviver.revive(tribute_id)
        except Exception as exc:  # noqa: BLE001 - the tribute stays exactly as it was
            log.exception(
                "warden: revive() raised for %s — left in cryo, not half-transitioned",
                tribute_id,
            )
            outcomes.append(
                WardenOutcome(tribute_id, len(predicates), held_count, False, error=repr(exc))
            )
            failed.append(tribute_id)
            continue

        outcomes.append(WardenOutcome(tribute_id, len(predicates), held_count, True))
        revived.append(tribute_id)
        alerter.send(
            title="Warden: tribute revived",
            message=(
                f"{tribute_id} — all {len(predicates)} revival predicate(s) held; "
                "re-entered the Arena (trial counter incremented, full gauntlet on "
                "data including the death period, SPEC §9)."
            ),
            severity="info",
        )

    return WardenSweepResult(ran_at=ran_at, outcomes=outcomes, revived=revived, failed=failed)


def run_once(
    registry: Registry,
    predicate_checker: PredicateChecker,
    reviver: Reviver,
    alerter: Alerter,
    clock: Clock = utc_now,
) -> WardenSweepResult:
    """``sweep_once`` plus turning any per-tribute failure into a hard failure
    (``WardenSweepError``) once the whole sweep has finished. This is what the
    Prefect task in ``deploy.py`` calls, so a bad predicate lookup or a failed
    revive surfaces as a failed Prefect run (visible, alertable, retryable)
    rather than a quietly incomplete sweep.
    """
    result = sweep_once(registry, predicate_checker, reviver, alerter, clock=clock)
    if not result.ok:
        raise WardenSweepError(result)
    return result


def default_dependencies() -> dict:
    """Production dependency bundle: the real Cryochamber, the real predicate
    evaluator, the real reviver, the real alerter.

    Every heavy import is made inside this function and every object it builds
    is inert until used — no file is opened, no client constructed, no
    credential read — so ``flows.deploy.build_deployments`` can describe the
    nightly deployment on a machine with none of the service dependencies
    installed (D-112, proved by ``tests/flows/test_no_live_infrastructure.py``).

    What each piece is, and where it reads from:

    * ``registry`` — ``lifecycle.warden.CryochamberRegistry``: the tributes
      whose committed manifest says ``status: cryo`` (SPEC §7). The manifests,
      not Supabase, because a revival predicate is pre-registration and
      belongs in git where changing it is a reviewable diff.
    * ``predicate_checker`` — ``lifecycle.predicates.PredicateEvaluator``: one
      readings snapshot per sweep, taken from the Observatory's append-only
      regime journal as of the run instant (the two-timestamp rule), and
      evaluated through the existing ``evaluate_predicate``. **Fail closed**:
      a predicate whose reading is missing, unmeasurable, stale or unreadable
      raises rather than answering, ``sweep_once`` records that tribute as
      failed, and nothing is revived on it.
    * ``reviver`` — ``lifecycle.revival.CryochamberReviver``: the single
      all-or-nothing call this module makes per tripped tribute. It refuses
      (``RevivalWindowNotConfigured``) until an operator states the gauntlet
      data window, because SPEC §9's re-run window is a decision, not a
      default.
    * ``alerter`` — the one-way Slack webhook (D-019/D-043).
    """
    import os

    from lifecycle.predicates import PredicateEvaluator
    from lifecycle.revival import CryochamberReviver
    from lifecycle.warden import CryochamberRegistry

    from cornucopia.recorder.alerts import SlackAlerter

    registry = CryochamberRegistry()

    return {
        "registry": registry,
        "predicate_checker": PredicateEvaluator(),
        "reviver": CryochamberReviver(registry),
        "alerter": SlackAlerter(os.environ.get("WARDEN_SLACK_WEBHOOK_URL")),
    }


def _main() -> int:  # pragma: no cover - exercised only as a systemd ExecStart
    """Entry point for ``deploy/commonwealth-warden.service``: one nightly
    sweep against the real Cryochamber, then exit.

    Mirrors ``flows.qc_flow._main``. Uses ``sweep_once`` rather than
    ``run_once`` so the summary is printed for every run — including one with
    failures — and the exit code carries the verdict: 0 iff no tribute failed
    evaluation or revival, so a bad night shows up in ``systemctl --failed``
    and the journal as well as in the one-way alert.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    deps = default_dependencies()
    result = sweep_once(
        deps["registry"], deps["predicate_checker"], deps["reviver"], deps["alerter"]
    )
    print(result.summary())
    for outcome in result.outcomes:
        if outcome.error:
            print(f"  FAILED {outcome.tribute_id}: {outcome.error}")
    return 0 if result.ok else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
