"""Filing the run to the system of record (Supabase, SPEC §16 / D-017).

The tribute record is the complete artifact; this module writes the parts of
it the shared database has columns for, through the same ``supabase-py``
query-builder shape ``intake.registrar`` already uses. It creates no schema,
runs no DDL, and imports the tribute write path from ``intake`` rather than
reimplementing it — "no mechanism, no entry" gets exactly one implementation.

**Nothing here is on a hot path.** The funnel is a judgment-time pipeline, so
these writes are ordinary synchronous calls; CLAUDE.md's rule that Supabase
must never sit on the order path or block a risk check is satisfied by there
being no order path within a hundred miles of this package.

**A write this module cannot honestly perform is reported, never skipped
silently.** :class:`StoreReceipt` lists what was written *and* what was not,
with the reason. The one live example was ``judged``: the v1 schema constrained
``public.verdicts.outcome`` to ``victor|bench|cryo|graveyard``, so the verdict
of every tribute that PASSED the gauntlet had no row it could legally occupy —
the successful runs were the ones missing from the system of record, inverting
RULES §7. The ``verdict_evidence`` migration closed the schema half on
2026-09-06 and :data:`VERDICT_OUTCOMES` closes this half; both sides must list
the same set or the refusal simply moves from the database to Python.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from intake.manifest import ValidatedManifest
from intake.registrar import TributeRegistrar

from funnel.record import TributeRecord

#: The outcomes ``public.verdicts.outcome`` admits
#: (``20260811120000_verdict_evidence.sql``, applied 2026-09-06). ``judged`` is
#: the destination a CLEAN gauntlet run produces; ``blocked`` stays out because
#: no transition is applied for it, so there is no verdict to file.
VERDICT_OUTCOMES = frozenset({"judged", "victor", "bench", "cryo", "graveyard"})

#: Who the lifecycle_events rows are attributed to. SPEC §16's column allows
#: human | gamemaker | warden | allocator; the funnel runs the Gamemaker
#: gauntlet, so it files as ``gamemaker`` rather than inventing an actor.
DEFAULT_ACTOR = "gamemaker"


@dataclass(frozen=True)
class StoreReceipt:
    """What reached the system of record, and what did not.

    ``skipped`` is not an error list — it is the record of writes the schema
    or the run's own state made impossible, each with the reason. A caller
    that wants those to be failures can read it and raise; the funnel reports
    it on the record.
    """

    written: Mapping[str, int] = field(default_factory=dict)
    skipped: Tuple[Tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "written", dict(self.written))
        object.__setattr__(self, "skipped", tuple(self.skipped))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "written": dict(self.written),
            "skipped": [{"table": t, "reason": r} for t, r in self.skipped],
        }


class NullStore:
    """The default: keep everything on the returned record, write nothing.

    A funnel run is meaningful without a database — the record is the
    artifact. This exists so "no store configured" is an explicit object
    rather than a ``None`` check scattered through the runner.
    """

    def register_tribute(self, validated: ValidatedManifest) -> Optional[Dict[str, Any]]:
        return None

    def file_run(self, record: TributeRecord, **_: Any) -> StoreReceipt:
        return StoreReceipt(
            written={},
            skipped=(("*", "no store configured; the tribute record is the artifact"),),
        )


class SupabaseArtifactStore:
    """Writes a funnel run to ``public.{tributes,trials,verdicts,lifecycle_events}``.

    ``client`` is a ``supabase-py`` client or anything with the same
    ``.table(name).upsert(row, on_conflict=...).execute()`` /
    ``.table(name).insert(row).execute()`` chain (``tests/intake/fakes.py``),
    so tests never touch a live database.
    """

    def __init__(self, client: Any, *, actor: str = DEFAULT_ACTOR) -> None:
        self._client = client
        self._registrar = TributeRegistrar(client)
        self._actor = actor

    # -- intake ---------------------------------------------------------------

    def register_tribute(self, validated: ValidatedManifest) -> Dict[str, Any]:
        """The SPEC §7 row, written through ``intake`` and nowhere else."""
        return self._registrar.register(validated)

    # -- the run --------------------------------------------------------------

    def file_run(
        self,
        record: TributeRecord,
        *,
        family: str,
        district: str,
        git_sha: str,
        data_start: Optional[str] = None,
        data_end: Optional[str] = None,
        dsr: Optional[float] = None,
        pbo: Optional[float] = None,
        stats: Optional[Mapping[str, Any]] = None,
    ) -> StoreReceipt:
        written: Dict[str, int] = {}
        skipped: List[Tuple[str, str]] = []

        written["trials"] = self._file_trials(
            record,
            family=family,
            district=district,
            git_sha=git_sha,
            data_start=data_start,
            data_end=data_end,
            skipped=skipped,
        )
        written["lifecycle_events"] = self._file_lifecycle_events(record)
        written["verdicts"] = self._file_verdict(
            record, dsr=dsr, pbo=pbo, stats=stats, skipped=skipped
        )
        return StoreReceipt(written=written, skipped=tuple(skipped))

    # -- pieces ---------------------------------------------------------------

    def _file_trials(
        self,
        record: TributeRecord,
        *,
        family: str,
        district: str,
        git_sha: str,
        data_start: Optional[str],
        data_end: Optional[str],
        skipped: List[Tuple[str, str]],
    ) -> int:
        """Mirror the registered MLflow runs. Never the counter (SPEC §3).

        ``public.trials`` is a metadata mirror for joins and Realtime; N is
        read from MLflow and only from MLflow. Upserted on ``mlflow_run_id``
        so re-filing a run cannot duplicate a trial — or, more importantly,
        inflate anything that looks like a count.
        """
        if not record.trials:
            return 0
        if not (data_start and data_end):
            skipped.append(
                ("trials", "no data window on the run — trials rows require data_start/data_end")
            )
            return 0
        count = 0
        for trial in record.trials:
            self._client.table("trials").upsert(
                {
                    "mlflow_run_id": trial.run_id,
                    "tribute_id": record.tribute_id,
                    "family": family,
                    "district": district,
                    "kind": trial.kind,
                    "git_sha": git_sha,
                    "data_start": data_start,
                    "data_end": data_end,
                },
                on_conflict="mlflow_run_id",
            ).execute()
            count += 1
        return count

    def _file_lifecycle_events(self, record: TributeRecord) -> int:
        """Append-only: how the tribute got to the status it now holds."""
        count = 0
        for transition in record.transitions:
            self._client.table("lifecycle_events").insert(
                {
                    "tribute_id": record.tribute_id,
                    "from_status": transition.from_status,
                    "to_status": transition.to_status,
                    "reason": record.disposition.reason,
                    "actor": self._actor,
                }
            ).execute()
            count += 1
        return count

    def _file_verdict(
        self,
        record: TributeRecord,
        *,
        dsr: Optional[float],
        pbo: Optional[float],
        stats: Optional[Mapping[str, Any]],
        skipped: List[Tuple[str, str]],
    ) -> int:
        outcome = record.disposition.destination.value
        if outcome not in VERDICT_OUTCOMES:
            skipped.append(
                (
                    "verdicts",
                    f"outcome {outcome!r} is outside the v1 schema's "
                    f"check constraint {sorted(VERDICT_OUTCOMES)}. RULES §7 wants "
                    "every judged tribute reported with its trial count; the "
                    "tribute record carries that, and the verdicts table cannot "
                    "yet hold it. Schema change needed — not made here.",
                )
            )
            return 0

        n_trials = record.trial_count_after or record.trial_count_before or 0
        if n_trials < 1:
            skipped.append(
                (
                    "verdicts",
                    "the trial counter reported 0 trials in scope; "
                    "public.verdicts.n_trials requires > 0",
                )
            )
            return 0

        self._client.table("verdicts").insert(
            {
                "tribute_id": record.tribute_id,
                "outcome": outcome,
                "dsr": dsr,
                "pbo": pbo,
                "n_trials": int(n_trials),
                "stats": dict(stats or {}),
                "prosecutor_memo": record.artifact_ref("prosecution.memo")
                or record.artifact_ref("kill.memo"),
            }
        ).execute()
        return 1


__all__ = [
    "DEFAULT_ACTOR",
    "NullStore",
    "StoreReceipt",
    "SupabaseArtifactStore",
    "VERDICT_OUTCOMES",
]
