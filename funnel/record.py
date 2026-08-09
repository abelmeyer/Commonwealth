"""The tribute record: everything one funnel run produced, in one auditable object.

RULES §7 governs this file more than any other: every judged tribute is
reported — alive, cryo or dead — with its trial count. So the record is
built to be complete rather than convenient. It carries every stage
(including the ones that never ran and why), every artifact each stage filed,
every trial that was registered, the §9 disposition with the sentence it
rests on, the lifecycle transitions that were applied, and the list of things
still standing between this tribute and RULES §2 ALIVE.

**The holdout is a constant here, exactly as it is on ``gamemaker.Verdict``.**
:data:`HOLDOUT_NOT_RUN` is imported from ``gamemaker.verdict`` rather than
restated, and :class:`TributeRecord` rejects any other value at construction.
There is no argument, no setter and no branch through which a holdout result
could reach this object — which is the structural form of RULES §1's "never
loaded, plotted, summarized or referenced before a tribute's single final
judgment run".

**A record can never say "graduated".** :attr:`TributeRecord.graduation_blockers`
is non-empty for every run this package can produce, because the holdout
blocker is always on it, and :attr:`can_graduate` reads it rather than
carrying an independent flag that could drift.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from gamemaker.verdict import HOLDOUT_NOT_RUN
from lifecycle.cryo import CryoRecord
from lifecycle.graveyard import DeathRecord
from lifecycle.states import STATUSES, Transition

from funnel.disposition import Destination, Disposition
from funnel.errors import HoldoutReachError
from funnel.stages import StageName, StageResult
from funnel.sweeps import TrialRef

#: File extension per artifact kind, used to build the stored reference.
_EXTENSIONS = {"json": "json", "markdown": "md"}


@dataclass(frozen=True)
class Artifact:
    """One thing a stage filed, plus the reference stored on the record.

    ``ref`` is the path a ``death.prosecutor_memo`` link (SPEC §7) or a
    ``verdicts.prosecutor_memo`` column points at. This package does not write
    files — the reference is the record's stable name for the artifact, and
    persistence is :mod:`funnel.store`'s and the caller's business.
    """

    key: str
    kind: str  # "json" | "markdown"
    stage: StageName
    payload: Any
    tribute_id: str

    def __post_init__(self) -> None:
        if self.kind not in _EXTENSIONS:
            raise ValueError(
                f"artifact kind {self.kind!r} must be one of {sorted(_EXTENSIONS)}"
            )
        if not self.key.strip():
            raise ValueError("artifact key is empty")

    @property
    def ref(self) -> str:
        return f"artifacts/{self.tribute_id}/{self.key}.{_EXTENSIONS[self.kind]}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "kind": self.kind,
            "stage": self.stage.value,
            "ref": self.ref,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class TributeRecord:
    """One tribute's complete walk through the gauntlet.

    ``entered_status`` is the manifest's status when the funnel started;
    ``final_status`` is where it ended. They are equal exactly when the funnel
    halted on a BLOCKED disposition — a tribute that needs work is not moved,
    because there is nowhere honest to move it to.
    """

    tribute_id: str
    tribute_name: str
    manifest: Mapping[str, Any]
    entered_status: str
    final_status: str
    disposition: Disposition
    stages: Tuple[StageResult, ...] = ()
    artifacts: Tuple[Artifact, ...] = ()
    trials: Tuple[TrialRef, ...] = ()
    transitions: Tuple[Transition, ...] = ()
    graduation_blockers: Tuple[str, ...] = ()
    trial_count_before: Optional[int] = None
    trial_count_after: Optional[int] = None
    death: Optional[DeathRecord] = None
    cryo: Optional[CryoRecord] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    #: What reached the system of record, and what could not — see
    #: :class:`funnel.store.StoreReceipt`. Kept on the record so a write the
    #: schema made impossible is visible to whoever reads the run, rather than
    #: only to whoever was watching when it happened.
    store_receipt: Optional[Any] = None
    holdout_status: str = HOLDOUT_NOT_RUN

    def __post_init__(self) -> None:
        for name in ("stages", "artifacts", "trials", "transitions", "graduation_blockers"):
            object.__setattr__(self, name, tuple(getattr(self, name)))

        if self.holdout_status != HOLDOUT_NOT_RUN:
            raise HoldoutReachError(
                "holdout_status is a constant on this record: the funnel stops at "
                "SPEC §8 step 7 and never reads the locked holdout (RULES §1)"
            )
        for status in (self.entered_status, self.final_status):
            if status not in STATUSES:
                raise ValueError(f"unknown lifecycle status {status!r}; expected one of {STATUSES}")

        if not self.graduation_blockers:
            # Mirrors the holdout guard above (red-team H1, D-115). The class
            # docstring promises "a record can never say 'graduated'", and
            # ``can_graduate`` derives from this list — so an empty list is the
            # one state that could break the promise, and it is only ever
            # produced by hand-building a record outside the runner (which
            # always stamps at least the locked-holdout blocker). Refuse it at
            # construction; the ``()`` field default exists only so the field
            # can sit among the other defaulted fields, and omitting it is an
            # error by design, not a convenience.
            raise ValueError(
                "graduation_blockers must never be empty: a record can never "
                "say 'graduated', and the runner always names at least the "
                "locked holdout — an empty list is a hand-built forgery "
                "(red-team H1, D-115)"
            )

        keys = [a.key for a in self.artifacts]
        if len(set(keys)) != len(keys):
            raise ValueError(f"duplicate artifact keys on the record: {sorted(keys)}")

        destination = self.disposition.destination
        if destination is Destination.GRAVEYARD:
            if self.death is None:
                raise ValueError("a Graveyard disposition needs a DeathRecord on the record")
            if self.final_status != "graveyard":
                raise ValueError(
                    f"Graveyard disposition but final_status={self.final_status!r}"
                )
        elif destination is Destination.CRYO:
            if self.cryo is None:
                raise ValueError("a Cryochamber disposition needs a CryoRecord on the record")
            if self.final_status != "cryo":
                raise ValueError(f"Cryochamber disposition but final_status={self.final_status!r}")
        elif destination is Destination.JUDGED:
            if self.final_status != "judged":
                raise ValueError(f"JUDGED disposition but final_status={self.final_status!r}")
        elif destination is Destination.BLOCKED:
            if self.final_status != self.entered_status:
                raise ValueError(
                    "a BLOCKED tribute keeps the status it entered with "
                    f"({self.entered_status!r}), got {self.final_status!r}"
                )

    # -- reading the record ---------------------------------------------------

    @property
    def can_graduate(self) -> bool:
        """Always False for any record this package produces.

        Derived from :attr:`graduation_blockers` rather than stored, so it
        cannot drift from the list a reader sees. The locked holdout is on
        that list for every run, which is the point: graduation is a decision
        taken elsewhere, after the one holdout read RULES §1 permits.
        """
        return not self.graduation_blockers

    @property
    def n_trials_registered(self) -> int:
        return len(self.trials)

    def stage(self, name: StageName) -> StageResult:
        for result in self.stages:
            if result.stage is name:
                return result
        raise KeyError(f"no stage {name!r} on this record; have {[s.stage.value for s in self.stages]}")

    def artifact(self, key: str) -> Artifact:
        for artifact in self.artifacts:
            if artifact.key == key:
                return artifact
        raise KeyError(f"no artifact {key!r}; have {sorted(a.key for a in self.artifacts)}")

    def artifact_ref(self, key: str) -> Optional[str]:
        """The stored reference for ``key``, or None when it was never filed."""
        try:
            return self.artifact(key).ref
        except KeyError:
            return None

    # -- serialization --------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tribute_id": self.tribute_id,
            "tribute_name": self.tribute_name,
            "entered_status": self.entered_status,
            "final_status": self.final_status,
            "holdout": self.holdout_status,
            "can_graduate": self.can_graduate,
            "disposition": self.disposition.to_dict(),
            "graduation_blockers": list(self.graduation_blockers),
            "trial_count_before": self.trial_count_before,
            "trial_count_after": self.trial_count_after,
            "n_trials_registered": self.n_trials_registered,
            "trials": [t.to_dict() for t in self.trials],
            "stages": [s.to_dict() for s in self.stages],
            "artifacts": [
                {"key": a.key, "kind": a.kind, "stage": a.stage.value, "ref": a.ref}
                for a in self.artifacts
            ],
            "transitions": [
                {"from": t.from_status, "to": t.to_status} for t in self.transitions
            ],
            "death": (
                None
                if self.death is None
                else {
                    "date": self.death.date,
                    "cause": self.death.cause,
                    "prosecutor_memo": self.death.prosecutor_memo,
                }
            ),
            "cryo": (
                None
                if self.cryo is None
                else {
                    "frozen": self.cryo.frozen,
                    "reasons": list(self.cryo.reasons),
                    "revival_predicates": [
                        {"metric": p.metric, "op": p.op, "value": p.value}
                        for p in self.cryo.predicates
                    ],
                }
            ),
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "store_receipt": (
                None if self.store_receipt is None else self.store_receipt.to_dict()
            ),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=False, default=str)

    def render(self) -> str:
        """The human read: what happened, where it went, what still blocks it."""
        lines: List[str] = [
            f"FUNNEL {self.tribute_id} ({self.tribute_name}): "
            f"{self.entered_status} -> {self.final_status}",
            f"  disposition  {self.disposition.destination.value}"
            + (f" · cause: {self.disposition.cause}" if self.disposition.cause else ""),
            f"  reason       {self.disposition.reason}",
            f"  rule         {self.disposition.rule}"
            + ("" if self.disposition.pre_registered else "   [NOT pre-registered]"),
            f"  holdout      {self.holdout_status}",
            f"  trials       {self.n_trials_registered} registered this run "
            f"(counter {self.trial_count_before} -> {self.trial_count_after})",
            "",
        ]
        for result in self.stages:
            lines.append(f"  [{result.outcome.value:8s}] {result.stage.value}")
            lines.append(f"      {result.summary}")
            if result.artifact_keys:
                lines.append(f"      filed: {', '.join(result.artifact_keys)}")
        lines.append("")
        lines.append("  still required for RULES §2 ALIVE:")
        if self.graduation_blockers:
            lines.extend(f"    - {item}" for item in self.graduation_blockers)
        else:  # pragma: no cover - unreachable: the holdout blocker is always present
            lines.append("    - (none listed — this should be impossible; see RULES §1)")
        return "\n".join(lines)


__all__ = ["Artifact", "TributeRecord"]
