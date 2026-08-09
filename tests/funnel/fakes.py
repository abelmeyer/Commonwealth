"""Rigging for the funnel tests. Every fake here is the canonical one.

* MLflow — ``tests.cornucopia.test_trials.FakeMlflowClient``, the fake the
  trial counter's own contract tests use. Imported, never copied: a second
  copy could drift from the counting semantics N depends on.
* Supabase — ``tests.intake.fakes.FakeSupabaseClient``, extended by exactly
  one method (see :class:`AppendingFakeSupabaseClient`).
* The cheap-model LLM — ``funnel.rehearsal.ScriptedAuditClient``, same
  ``complete(prompt) -> str`` surface as ``tests.audits.fakes.FakeLlmClient``,
  with the prompt log the holdout tests read.
* The Prosecutor's LLM — ``prosecutor.ScriptedLlmClient`` / ``RaisingLlmClient``,
  the ones that package ships.

No test in this package touches a live API, a live database, an MLflow server
or recorded market data.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Mapping, Optional

from cornucopia.trials import TrialRegistry, TrialsConfig
from tests.cornucopia.test_trials import FakeMlflowClient
from tests.intake.fakes import FakeQuery, FakeSupabaseClient

from funnel.rehearsal import (
    REHEARSAL_BENCHMARK_SHARPE,
    REHEARSAL_BETA,
    REHEARSAL_COSTS,
    RehearsalSweep,
    ScriptedAuditClient,
    audit_response,
    write_manifest,
)
from funnel.runner import FunnelConfig, TributeFunnel

#: A fixed clock so records, memos and death dates are byte-stable in tests.
FIXED_CLOCK = lambda: "2026-08-09T12:00:00+00:00"  # noqa: E731 - test determinism
FIXED_DATE = "2026-08-09"
GIT_SHA = "deadbee"


# ---------------------------------------------------------------------------
# Supabase
# ---------------------------------------------------------------------------


class AppendingFakeQuery(FakeQuery):
    """``insert`` appends, matching an identity-primary-key table.

    ``tests.intake.fakes.FakeQuery.insert`` dedups on the ``id`` column, which
    is right for ``public.tributes`` (a text primary key the client supplies)
    and wrong for ``public.verdicts`` and ``public.lifecycle_events``, whose
    ids are ``generated always as identity`` — the client never sends one, so
    every such row would collide on ``id is None`` and the second insert would
    raise. Postgres appends; so does this.
    """

    def execute(self) -> SimpleNamespace:
        if self._pending_write is not None and self._pending_write[0] == "insert":
            _, row, _ = self._pending_write
            table = self._store.setdefault(self._table_name, [])
            table.append(row)
            return SimpleNamespace(data=[row])
        return super().execute()


class AppendingFakeSupabaseClient(FakeSupabaseClient):
    """The canonical Supabase fake with append-on-insert semantics."""

    def table(self, name: str) -> AppendingFakeQuery:
        return AppendingFakeQuery(self._store, name)


# ---------------------------------------------------------------------------
# One assembled funnel run
# ---------------------------------------------------------------------------


@dataclass
class Rig:
    """Everything one funnel run was built from, kept for assertions."""

    funnel: TributeFunnel
    registry: TrialRegistry
    mlflow: FakeMlflowClient
    audit_client: ScriptedAuditClient
    manifest_path: Path
    tribute_id: str
    supabase: Optional[AppendingFakeSupabaseClient] = None

    def run(self):
        return self.funnel.run()


def make_registry() -> "tuple[TrialRegistry, FakeMlflowClient]":
    fake = FakeMlflowClient()
    return TrialRegistry(config=TrialsConfig(), client=fake), fake


def build_rig(
    tmp_path: Path,
    *,
    sweep: Optional[RehearsalSweep] = None,
    runner_factory: Any = None,
    tribute_id: str = "T-0001",
    audit: Optional[str] = None,
    manifest: Optional[Mapping[str, Any]] = None,
    with_store: bool = False,
    **config_kwargs: Any,
) -> Rig:
    """Assemble a funnel over a rehearsal sweep, or over any runner.

    ``runner_factory`` is called with ``(registry, tribute_id)`` so a
    frame-based runner gets the same counter the funnel reads — a run whose
    sweep registers trials somewhere other than where the funnel counts them
    would test nothing.
    """
    if (sweep is None) == (runner_factory is None):
        raise ValueError("supply exactly one of sweep= or runner_factory=")

    manifest_kwargs: Dict[str, Any] = {"tribute_id": tribute_id}
    manifest_kwargs.update(manifest or {})
    path = write_manifest(tmp_path, **manifest_kwargs)

    registry, mlflow = make_registry()
    runner = (
        runner_factory(registry, tribute_id)
        if runner_factory is not None
        else sweep.runner(registry=registry, tribute_id=tribute_id)
    )
    audit_client = ScriptedAuditClient(audit if audit is not None else audit_response())

    supabase = AppendingFakeSupabaseClient() if with_store else None
    if supabase is not None:
        from funnel.store import SupabaseArtifactStore

        config_kwargs.setdefault("store", SupabaseArtifactStore(supabase))

    config = FunnelConfig(
        git_sha=config_kwargs.pop("git_sha", GIT_SHA),
        costs=config_kwargs.pop("costs", REHEARSAL_COSTS),
        benchmark_sharpe=config_kwargs.pop("benchmark_sharpe", REHEARSAL_BENCHMARK_SHARPE),
        beta_to_benchmark=config_kwargs.pop("beta_to_benchmark", REHEARSAL_BETA),
        clock=config_kwargs.pop("clock", FIXED_CLOCK),
        **config_kwargs,
    )
    return Rig(
        funnel=TributeFunnel(
            path,
            audit_client=audit_client,
            sweep_runner=runner,
            registry=registry,
            config=config,
        ),
        registry=registry,
        mlflow=mlflow,
        audit_client=audit_client,
        manifest_path=path,
        tribute_id=tribute_id,
        supabase=supabase,
    )
