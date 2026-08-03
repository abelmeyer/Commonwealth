"""The trial counter's contract (SPEC §3 hard rule 2, RULES §2, RULES §7).

Protects three properties the DSR denominator depends on:
(1) nothing registers without the full mandatory tag set and valid enums,
(2) N counts every run — failed, killed, soft-deleted — in the right
    family×district scope, across pagination,
(3) the registry exposes no way to delete or shrink the counter.

All tests use an injected in-memory fake client — no mlflow install, no server.
A separate integration test (test_trials_integration) exercises the real
mlflow client where it is installed.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from cornucopia.trials import TrialRegistry, TrialsConfig


class _Page(list):
    """A list with MLflow's PagedList ``.token`` attribute."""

    def __init__(self, items, token=None):
        super().__init__(items)
        self.token = token


class FakeMlflowClient:
    """In-memory stand-in for mlflow.tracking.MlflowClient.

    Mirrors only the surface TrialRegistry touches: experiments by name,
    create_run with tags, param/metric logging, termination, and paginated
    search_runs honoring run_view_type semantics (ALL returns soft-deleted
    runs too, which is exactly what the counter relies on).
    """

    def __init__(self, page_size=None):
        self.experiments = {}
        self.runs = []
        self.page_size = page_size  # None = single page
        self._next_id = 0

    def get_experiment_by_name(self, name):
        return self.experiments.get(name)

    def create_experiment(self, name):
        exp_id = f"exp-{len(self.experiments)}"
        self.experiments[name] = SimpleNamespace(experiment_id=exp_id, name=name)
        return exp_id

    def create_run(self, experiment_id, tags=None, run_name=None):
        self._next_id += 1
        run = SimpleNamespace(
            info=SimpleNamespace(run_id=f"run-{self._next_id}", experiment_id=experiment_id,
                                 status="RUNNING", lifecycle_stage="active"),
            data=SimpleNamespace(tags=dict(tags or {}), params={}, metrics={}),
        )
        self.runs.append(run)
        return run

    def log_param(self, run_id, key, value):
        self._run(run_id).data.params[key] = value

    def log_metric(self, run_id, key, value):
        self._run(run_id).data.metrics[key] = value

    def set_terminated(self, run_id, status="FINISHED"):
        self._run(run_id).info.status = status

    def search_runs(self, experiment_ids, run_view_type=None, max_results=1000, page_token=None):
        matching = [r for r in self.runs if r.info.experiment_id in experiment_ids]
        if run_view_type != 3:  # ViewType.ALL — anything else hides deleted runs
            matching = [r for r in matching if r.info.lifecycle_stage == "active"]
        size = self.page_size or max_results
        start = int(page_token) if page_token else 0
        page = matching[start : start + size]
        next_token = str(start + size) if start + size < len(matching) else None
        return _Page(page, token=next_token)

    def _run(self, run_id):
        return next(r for r in self.runs if r.info.run_id == run_id)


def make_registry(**kwargs):
    fake = FakeMlflowClient(**kwargs)
    return TrialRegistry(config=TrialsConfig(), client=fake), fake


def register(registry, **overrides):
    kwargs = dict(
        tribute_id="T-0001", family="carry", district="D1", kind="backtest",
        git_sha="abc1234", data_start="2026-08-01", data_end="2026-08-02",
    )
    kwargs.update(overrides)
    return registry.register_trial(**kwargs)


def test_register_sets_all_mandatory_tags_and_terminates():
    registry, fake = make_registry()
    run_id = register(registry, params={"lookback": 24}, metrics={"sharpe": 1.2})
    (run,) = fake.runs
    assert run.info.run_id == run_id
    assert run.data.tags == {
        "tribute_id": "T-0001", "family": "carry", "district": "D1", "kind": "backtest",
        "git_sha": "abc1234", "data_start": "2026-08-01", "data_end": "2026-08-02",
    }
    assert run.data.params == {"lookback": 24}
    assert run.data.metrics == {"sharpe": 1.2}
    assert run.info.status == "FINISHED"


@pytest.mark.parametrize(
    "overrides",
    [
        {"tribute_id": ""},
        {"tribute_id": "   "},
        {"family": "arbitrage"},          # not a SPEC §7 family
        {"district": "D4"},
        {"kind": "exploration"},          # not a registered trial kind
        {"git_sha": ""},
        {"data_start": "yesterday"},
        {"data_end": "2026-13-01"},
        {"data_start": "2026-08-05", "data_end": "2026-08-01"},  # reversed range
    ],
)
def test_register_refuses_invalid_input(overrides):
    registry, fake = make_registry()
    with pytest.raises(ValueError):
        register(registry, **overrides)
    assert fake.runs == []  # nothing was registered, counter untouched


def test_trial_count_scopes_by_family_and_district():
    registry, _ = make_registry()
    register(registry, family="carry", district="D1")
    register(registry, family="carry", district="D1", kind="sweep_cell")
    register(registry, family="momentum", district="D1")
    register(registry, family="carry", district="D2", tribute_id="T-0002")

    assert registry.trial_count(family="carry", district="D1") == 2
    assert registry.trial_count(family="momentum", district="D1") == 1
    assert registry.trial_count(district="D1") == 3
    assert registry.trial_count(family="carry") == 3
    assert registry.trial_count() == 4  # the trials_at_entry global snapshot


def test_trial_count_rejects_unknown_scope():
    registry, _ = make_registry()
    with pytest.raises(ValueError):
        registry.trial_count(family="arbitrage")
    with pytest.raises(ValueError):
        registry.trial_count(district="D9")


def test_failed_and_soft_deleted_runs_still_count():
    """RULES §7: a trial that errored or was hidden in the UI still raised the bar."""
    registry, fake = make_registry()
    register(registry)
    register(registry, kind="sweep_cell")
    fake.runs[0].info.status = "FAILED"
    fake.runs[1].info.lifecycle_stage = "deleted"  # UI soft-delete
    assert registry.trial_count(family="carry", district="D1") == 2


def test_trial_count_walks_every_page():
    registry, _ = make_registry(page_size=2)
    for i in range(5):
        register(registry, tribute_id=f"T-{i:04d}")
    assert registry.trial_count() == 5


def test_registry_exposes_no_delete_api():
    """RULES §7: no result is deleted. The registry must not even offer it."""
    offenders = [name for name in dir(TrialRegistry) if "delete" in name.lower() or "remove" in name.lower()]
    assert offenders == []


def test_tracking_uri_reads_mlflows_own_env_var(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:9999")
    assert TrialsConfig().tracking_uri == "http://127.0.0.1:9999"


# -- integration (real mlflow, no server: direct sqlite backend) --------------

def test_trials_integration_against_real_mlflow(tmp_path):
    """End-to-end against the real client where mlflow is installed.

    Skips on the CI unit-test environment (requirements-dev has no mlflow —
    D-031 keeps the blocking gate lean); runs on services nodes and in the
    container smoke test via requirements-services.txt.
    """
    pytest.importorskip("mlflow", reason="mlflow not installed (services dep, not a dev dep — D-031)")

    config = TrialsConfig(tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}")
    registry = TrialRegistry(config=config)
    register(registry)
    register(registry, family="momentum", tribute_id="T-0002")
    assert registry.trial_count(family="carry", district="D1") == 1
    assert registry.trial_count() == 2
