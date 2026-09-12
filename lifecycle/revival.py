"""Revival accounting: re-entry from the Cryochamber (SPEC §9).

SPEC §9: "Revival is re-entry, not resurrection: increments the trial
counter (raises everyone's DSR bar, including its own); full Gamemaker
gauntlet on data including its death period; if graduated, enters live at
minimum allocation regardless of prior record."

This module owns the first two of those three: the trial-counter increment
and the death-period data-window check that gate a ``cryo -> in_arena``
transition. It calls ``cornucopia.trials.TrialRegistry`` — the trial
counter itself is cornucopia-owned (D-003); this package only invokes it
with ``kind="revival"``, which ``TrialRegistry`` already recognizes (see
``cornucopia.trials.TRIAL_KINDS``). Running the actual gauntlet and
handling graduation into live trading are out of this package's scope
(gamemaker/, arena/, and Victors' Village respectively) — this module hands
back a tribute in ``in_arena`` status, ready for those to run.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Any

from lifecycle.cryo import CryoRecord
from lifecycle.states import transition


class RevivalError(ValueError):
    """Raised when a revival request is invalid."""


def _parse_iso_date(name: str, value: str) -> _dt.date:
    try:
        return _dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise RevivalError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from None


def validate_revival_window(frozen: str, data_start: str, data_end: str) -> None:
    """The death-period data-window check: ``data_start <= frozen <= data_end``.

    A revival that evaluates the gauntlet only on data AFTER the freeze
    would never re-test the exact conditions that killed the tribute —
    exactly the blind spot RULES.md closes by requiring the death period
    inside the re-run window.
    """
    frozen_date = _parse_iso_date("frozen", frozen)
    start_date = _parse_iso_date("data_start", data_start)
    end_date = _parse_iso_date("data_end", data_end)
    if end_date < start_date:
        raise RevivalError(f"data_end {data_end} precedes data_start {data_start}")
    if not (start_date <= frozen_date <= end_date):
        raise RevivalError(
            f"revival window [{data_start}, {data_end}] does not include the "
            f"death period ({frozen}) — SPEC §9 requires the full gauntlet to "
            "re-run on data that includes the death period"
        )


@dataclass(frozen=True)
class RevivalResult:
    """One completed revival: the new trial and the tribute's new status."""

    tribute_id: str
    run_id: str
    new_status: str
    trial_count: int


def revive(
    record: CryoRecord,
    *,
    family: str,
    district: str,
    git_sha: str,
    data_start: str,
    data_end: str,
    registry: Any,
) -> RevivalResult:
    """Re-enter a frozen tribute into the Arena.

    ``registry`` is a ``cornucopia.trials.TrialRegistry`` (or a test double
    with the same surface — see ``tests/lifecycle/test_revival.py``).
    Raises ``RevivalError`` if the data window omits the death period, and
    ``lifecycle.states.IllegalTransitionError`` if called on anything other
    than a legitimate cryo re-entry (defense in depth — every caller in this
    codebase should already only call this from ``cryo``).
    """
    transition("cryo", "in_arena")
    validate_revival_window(record.frozen, data_start, data_end)

    run_id = registry.register_trial(
        tribute_id=record.tribute_id,
        family=family,
        district=district,
        kind="revival",
        git_sha=git_sha,
        data_start=data_start,
        data_end=data_end,
    )
    trial_count = registry.trial_count(family=family, district=district)
    return RevivalResult(
        tribute_id=record.tribute_id,
        run_id=run_id,
        new_status="in_arena",
        trial_count=trial_count,
    )


# ---------------------------------------------------------------------------
# The Warden's reviver (flows.contracts.Reviver)
# ---------------------------------------------------------------------------


class RevivalWindowNotConfigured(RevivalError):
    """No gauntlet data window has been stated, so nothing can be revived.

    SPEC §9 requires the re-run to cover "data including its death period",
    and :func:`validate_revival_window` enforces that — but it can only
    enforce a window someone supplies. Where the window *starts* is a
    methodological choice about how much history a re-entry is judged on; it
    is not derivable from the manifest, and inventing one (say, "a year back
    from tonight") would be exactly the guess CLAUDE.md forbids, made
    invisibly, in the one code path that spends a RULES §7 trial.

    So it is required and unset by default. A Warden that cannot revive
    raises here, the sweep records the tribute as failed, the alert fires, and
    the tribute stays frozen — recoverable, and loud. The fix is an operator
    setting ``WARDEN_REVIVAL_DATA_START`` (see ``docs/runbook.md``), not a
    default in this file.
    """


class CryochamberReviver:
    """``revive(tribute_id)`` for the nightly sweep — the one call SPEC §9's
    trip path makes, and the only thing in this package that touches the trial
    counter.

    Satisfies ``flows.contracts.Reviver``. Assembles :func:`revive`'s
    arguments from sources that can each be pointed at a fake:

    * the frozen record, its ``family`` and its ``district`` — from the
      Cryochamber registry (``lifecycle.warden.CryochamberRegistry``), i.e.
      from the committed manifest;
    * ``git_sha`` — ``funnel.assembly.git_state``, the repo's existing answer
      to "which commit is this trial reproducible from", reused rather than
      reimplemented;
    * ``data_start``/``data_end`` — a stated window (see
      :class:`RevivalWindowNotConfigured`);
    * the trial registry — ``cornucopia.trials.TrialRegistry``, imported
      lazily at call time so building this object needs no MLflow (D-112).

    Atomicity is ``lifecycle.revival.revive``'s contract, not this class's:
    every check that can fail runs *before* the single
    ``registry.register_trial`` call, so a refusal leaves the tribute exactly
    as frozen as it was, which is what ``flows.warden.sweep_once`` promises
    its callers.
    """

    def __init__(
        self,
        registry: Any = None,
        *,
        window_resolver: Any = None,
        trial_registry_factory: Any = None,
        git_sha_resolver: Any = None,
    ) -> None:
        self._registry = registry
        self._window_resolver = window_resolver or env_revival_window
        self._trial_registry_factory = trial_registry_factory or _default_trial_registry
        self._git_sha_resolver = git_sha_resolver or _default_git_sha

    def _cryochamber(self) -> Any:
        if self._registry is None:
            from lifecycle.warden import CryochamberRegistry  # lazy: avoids an import cycle

            self._registry = CryochamberRegistry()
        return self._registry

    def revive(self, tribute_id: str) -> None:
        """Re-enter one frozen tribute. Returns ``None``; raises on anything
        it cannot establish, and never half-applies."""
        tribute = self._cryochamber().get(tribute_id)
        record = tribute.cryo_record()

        family, district = getattr(tribute, "family", None), getattr(tribute, "district", None)
        if not family or not district:
            raise RevivalError(
                f"{tribute_id}: the manifest does not state both family and district "
                f"(got family={family!r}, district={district!r}); both are mandatory "
                "trial tags (cornucopia.trials) and a trial cannot be registered without "
                "them"
            )

        data_start, data_end = self._window_resolver(tribute)
        validate_revival_window(record.frozen, data_start, data_end)

        revive(
            record,
            family=str(family),
            district=str(district),
            git_sha=self._git_sha_resolver(),
            data_start=data_start,
            data_end=data_end,
            registry=self._trial_registry_factory(),
        )


def env_revival_window(tribute: Any) -> "tuple[str, str]":
    """``(data_start, data_end)`` for a revival, from the environment.

    ``WARDEN_REVIVAL_DATA_START`` is required — see
    :class:`RevivalWindowNotConfigured`. ``WARDEN_REVIVAL_DATA_END`` defaults
    to today (UTC), which is a statement of when the run happened rather than
    a choice about methodology; :func:`validate_revival_window` still checks
    that the death period falls inside the result, so a window that would skip
    it is refused whatever the environment says.
    """
    import os

    data_start = (os.environ.get("WARDEN_REVIVAL_DATA_START") or "").strip()
    if not data_start:
        tribute_id = getattr(tribute, "id", tribute)
        raise RevivalWindowNotConfigured(
            f"{tribute_id}: WARDEN_REVIVAL_DATA_START is not set, so the gauntlet window "
            "for this revival is unknown. SPEC §9 re-runs the full gauntlet on data "
            "INCLUDING the death period; where that window starts is an operator "
            "decision and is never defaulted here. The tribute stays frozen"
        )
    data_end = (os.environ.get("WARDEN_REVIVAL_DATA_END") or "").strip()
    if not data_end:
        data_end = _dt.datetime.now(tz=_dt.timezone.utc).date().isoformat()
    return data_start, data_end


def _default_trial_registry() -> Any:
    from cornucopia.trials import TrialRegistry  # lazy: mlflow is a services-node dep

    return TrialRegistry()


def _default_git_sha() -> str:
    from funnel.assembly import git_state  # lazy: the reuse point for trial provenance

    return git_state().sha
