"""Attack: spend a trial without the counter seeing it (RULES §2, SPEC §3).

The trial counter is the DSR denominator N; an under-count silently inflates
every DSR the project ever computes, so this is the sharpest number in the
system. D-085 already proved a ``SystemExit`` mid-*sweep* cannot lose the
count. These attacks come at ``register_trial`` itself, and at the two things
the charter named specifically — *exception paths* and *the mirror* — plus a
methodological under-count the counter cannot see at all.

What HELD (armor below):
  * a crash AFTER the run is created (metric/termination backend down) leaves
    the run counted — the increment is ``create_run``, before any metric;
  * ``trial_count`` counts every lifecycle state, including soft-deleted;
  * the Supabase ``trials`` mirror is not the counter and cannot feed a DSR.

What is only as good as honest tagging (see docs/redteam-report.md):
  * the family×district DSR denominator can be starved by registering
    exploratory trials under a *different valid scope* than the tribute
    eventually submitted; ``register_trial`` cannot verify declared scope.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.trials import TrialRegistry, TrialsConfig  # noqa: E402


def _register(registry, **overrides):
    kwargs = dict(
        tribute_id="T-0001",
        family="carry",
        district="D1",
        kind="backtest",
        git_sha="abc1234",
        data_start="2026-08-01",
        data_end="2026-08-02",
    )
    kwargs.update(overrides)
    return registry.register_trial(**kwargs)


# --------------------------------------------------------------------------- #
# HELD — exception paths after the increment still count.                      #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("raise_on", ["log_param", "log_metric", "set_terminated"])
def test_crash_after_create_run_still_counts_the_trial(mlflow_registry, raise_on):
    """A backend failure while logging params/metrics/termination raises to the
    caller — but the run already exists and is counted. The counter can only
    over-count on this path, never under-count, which is the safe direction:
    a trial that "committed to running" has raised the bar even if its metrics
    never landed.
    """
    registry, fake = mlflow_registry(raise_on=raise_on)
    assert registry.trial_count() == 0
    with pytest.raises(RuntimeError):
        _register(registry, params={"lookback": 24}, metrics={"sharpe": 1.5})
    # The run was created (the increment) before the failing metric call.
    assert registry.trial_count() == 1
    assert len(fake.runs) == 1
    # And its mandatory scope tags are intact, so the counted run is not a
    # scope-less orphan invisible to a family×district read.
    assert fake.runs[0].data.tags["family"] == "carry"
    assert fake.runs[0].data.tags["district"] == "D1"


def test_registration_precedes_metrics_structurally(mlflow_registry):
    """The increment is ``create_run``; params/metrics are logged only after.

    Verified by ordering: with the metric call rigged to raise, the run still
    lands, so registration cannot depend on metric logging succeeding. This is
    the structural analogue of D-085's SystemExit finding, one call earlier.
    """
    registry, fake = mlflow_registry(raise_on="log_metric")
    with pytest.raises(RuntimeError):
        _register(registry, metrics={"sharpe": 9.9})
    (run,) = fake.runs
    assert run.data.metrics == {}  # the metric never landed ...
    assert registry.trial_count() == 1  # ... but the trial is counted


# --------------------------------------------------------------------------- #
# HELD — the counter sees every state; there is no shrink API.                 #
# --------------------------------------------------------------------------- #


def test_soft_deleted_runs_still_count(mlflow_registry):
    """A run soft-deleted through the MLflow UI must still raise the bar
    (RULES §7: no result is deleted, re-run, or quietly re-parameterized).
    The counter reads ViewType.ALL; flipping a run to a deleted lifecycle
    stage does not drop it from N.
    """
    registry, fake = mlflow_registry()
    _register(registry)
    _register(registry, tribute_id="T-0002")
    assert registry.trial_count() == 2
    fake.runs[0].info.lifecycle_stage = "deleted"
    assert registry.trial_count() == 2  # ALL view still counts it


def test_registry_exposes_no_shrink_api():
    """There is no public method on the registry that could lower N."""
    forbidden = {"delete", "remove", "archive", "purge", "reset", "decrement"}
    names = {n for n in dir(TrialRegistry) if not n.startswith("_")}
    assert not (names & forbidden), f"registry exposes a shrink-shaped API: {names & forbidden}"


# --------------------------------------------------------------------------- #
# HELD — "the mirror" is not the counter and cannot feed a DSR.                #
# --------------------------------------------------------------------------- #


def test_gauntlet_reads_N_from_the_registry_not_a_mirror(mlflow_registry):
    """The DSR denominator resolves through ``TrialRegistry.trial_count`` — the
    MLflow counter of record — never the Supabase display mirror. A registry
    that under-reports would be caught here; a mirror simply is not consulted.

    ``SweepOutput.resolve_n_trials`` takes a registry (or an int), and the
    number it returns is the live counter, scope-filtered.
    """
    import numpy as np

    from gamemaker.gauntlet import SweepOutput

    registry, _ = mlflow_registry()
    for i in range(4):
        _register(registry, tribute_id=f"T-{i:04d}", family="momentum", district="D2")

    sweep = SweepOutput(
        returns_matrix=np.zeros((5, 2)) + np.array([0.01, 0.02]),
        param_grid=[{"lookback": 10.0}, {"lookback": 20.0}],
        selected_index=0,
        registry=registry,
        family="momentum",
        district="D2",
    )
    assert sweep.resolve_n_trials() == registry.trial_count(family="momentum", district="D2") == 4


def test_funnel_mirror_upsert_cannot_inflate_a_count(migrated_db):
    """The ``public.trials`` mirror is keyed on ``mlflow_run_id``; re-filing the
    same run upserts one row, so the mirror can never be pumped above the true
    run set. (It is display metadata — SPEC §3 keeps N in MLflow — but even as
    metadata it cannot be made to over-report.)
    """
    conn, client = migrated_db
    # trials.tribute_id is a FK to tributes.id — seed the parent row first.
    conn.execute(
        "INSERT INTO tributes (id, name, district, family, author, status, mechanism, "
        "predicted_sign, manifest_path) VALUES (?,?,?,?,?,?,?,?,?)",
        ["T-0001", "x", "D1", "carry", "human", "draft", "A" * 200, "positive", "x.md"],
    )
    conn.commit()
    row = {
        "mlflow_run_id": "run-1",
        "tribute_id": "T-0001",
        "family": "carry",
        "district": "D1",
        "kind": "backtest",
        "git_sha": "abc",
        "data_start": "2026-08-01",
        "data_end": "2026-08-02",
    }
    for _ in range(5):
        client.table("trials").upsert(row, on_conflict="mlflow_run_id").execute()
    (count,) = conn.execute("SELECT count(*) FROM trials").fetchone()
    assert count == 1


# --------------------------------------------------------------------------- #
# TRUST BOUNDARY — scope tagging is load-bearing and unverifiable.             #
# This test PASSES: it pins the *intended* scope-exact behaviour. The finding  #
# reported in docs/redteam-report.md is that this exactness means the DSR      #
# denominator's integrity rests on honest, unenforceable family/district tags. #
# --------------------------------------------------------------------------- #


def test_scope_exact_counting_is_load_bearing_on_honest_tagging(mlflow_registry):
    """Register five *momentum* experiments under the throwaway ``calibration``
    family. The momentum×D1 DSR denominator — the number that would judge a
    momentum tribute — never sees them.

    ``register_trial`` validates that a declared family is a member of the
    enum, and that N only grows; it cannot validate that the declared family
    is the family the strategy was actually run under. So a researcher who
    tags exploratory momentum runs ``calibration`` keeps the momentum bar low.
    This is the same class of limit as the allocator's reconciliation stamp:
    the counter enforces membership and monotonicity, not honesty of scope.
    """
    registry, _ = mlflow_registry()
    for _ in range(5):
        _register(registry, tribute_id="T-explore", family="calibration", district="D1", kind="sweep_cell")
    _register(registry, tribute_id="T-momentum", family="momentum", district="D1")

    assert registry.trial_count() == 6  # global N sees them all
    assert registry.trial_count(family="momentum", district="D1") == 1  # the DSR bar does not
    assert registry.trial_count(family="calibration", district="D1") == 5
