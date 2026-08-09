"""Shared fixtures for the adversarial red-team suite (tests/redteam/).

This suite exists to attack main's load-bearing safety claims from angles the
owning workers did not test — the D-085 standard: verify by execution, target
the property that matters rather than re-reading what already passed. A test
here that PASSES is permanent regression armor: it pins a guarantee the
platform genuinely provides. A test marked ``xfail`` records an attack that
SUCCEEDED — a real gap, described in ``docs/redteam-report.md``.

The fixtures below are built valid-and-permissive on purpose, so each attack
breaks exactly one thing and any resulting denial is attributable to it (the
same discipline as ``tests/village/conftest.py``).
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from village.gate import PreTradeGate  # noqa: E402
from village.killswitch import KillSwitch  # noqa: E402
from village.ledger import AuditLedger  # noqa: E402
from village.orders import PortfolioSnapshot, ProposedOrder, StaticPositionSource  # noqa: E402

POD = "victor-test"
INSTRUMENT = "BTC-USD-PERP"
NOW = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)


# --------------------------------------------------------------------------- #
# Trial counter — an injectable in-memory MLflow stand-in.                     #
# --------------------------------------------------------------------------- #


class _Page(list):
    """A list carrying MLflow's ``PagedList.token`` attribute."""

    def __init__(self, items, token=None):
        super().__init__(items)
        self.token = token


class FakeMlflowClient:
    """In-memory stand-in for ``mlflow.tracking.MlflowClient``.

    Same surface as ``tests/cornucopia/test_trials.py``'s fake, plus a
    ``raise_on`` hook so a red-team test can inject a failure at a chosen
    point in ``register_trial`` (metric backend down, termination refused)
    and observe whether the run was already counted.
    """

    def __init__(self, page_size=None, raise_on=None):
        self.experiments = {}
        self.runs = []
        self.page_size = page_size
        self.raise_on = raise_on  # one of {"log_param","log_metric","set_terminated"}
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
            info=SimpleNamespace(
                run_id=f"run-{self._next_id}",
                experiment_id=experiment_id,
                status="RUNNING",
                lifecycle_stage="active",
            ),
            data=SimpleNamespace(tags=dict(tags or {}), params={}, metrics={}),
        )
        self.runs.append(run)
        return run

    def log_param(self, run_id, key, value):
        if self.raise_on == "log_param":
            raise RuntimeError("mlflow param backend unavailable mid-registration")
        self._run(run_id).data.params[key] = value

    def log_metric(self, run_id, key, value):
        if self.raise_on == "log_metric":
            raise RuntimeError("mlflow metric backend unavailable mid-registration")
        self._run(run_id).data.metrics[key] = value

    def set_terminated(self, run_id, status="FINISHED"):
        if self.raise_on == "set_terminated":
            raise RuntimeError("mlflow refused to terminate the run")
        self._run(run_id).info.status = status

    def search_runs(self, experiment_ids, run_view_type=None, max_results=1000, page_token=None):
        matching = [r for r in self.runs if r.info.experiment_id in experiment_ids]
        if run_view_type != 3:  # ViewType.ALL — anything else hides soft-deleted runs
            matching = [r for r in matching if r.info.lifecycle_stage == "active"]
        size = self.page_size or max_results
        start = int(page_token) if page_token else 0
        page = matching[start : start + size]
        next_token = str(start + size) if start + size < len(matching) else None
        return _Page(page, token=next_token)

    def _run(self, run_id):
        return next(r for r in self.runs if r.info.run_id == run_id)


@pytest.fixture
def mlflow_registry():
    """Factory: ``(registry, fake_client)`` sharing an in-memory MLflow store."""
    from cornucopia.trials import TrialRegistry, TrialsConfig

    def build(**kwargs):
        fake = FakeMlflowClient(**kwargs)
        return TrialRegistry(config=TrialsConfig(), client=fake), fake

    return build


# --------------------------------------------------------------------------- #
# Village gate — a valid, permissive gate with one collaborator swappable.     #
# --------------------------------------------------------------------------- #

VALID_MANDATE = {
    "pod_id": POD,
    "instruments": [INSTRUMENT, "ETH-USD-PERP"],
    "max_order_size": 2.0,
    "max_order_notional": 100000.0,
    "max_position": 10.0,
    "max_gross_notional": 500000.0,
    "max_net_notional": 300000.0,
    "max_daily_loss": 5000.0,
}

VALID_RISK_LIMITS = {
    "max_order_notional": 150000.0,
    "max_position_notional": 400000.0,
    "max_gross_notional": 600000.0,
    "max_net_notional": 400000.0,
    "max_daily_loss": 20000.0,
    "max_snapshot_age_seconds": 30.0,
}


@pytest.fixture
def gate_factory(tmp_path):
    """Factory: build a :class:`PreTradeGate` whose every input is valid, with
    a single collaborator (kill switch / position source) overridable.
    """
    (tmp_path / "mandate.yaml").write_text(yaml.safe_dump(VALID_MANDATE), encoding="utf-8")
    (tmp_path / "risk.yaml").write_text(yaml.safe_dump(VALID_RISK_LIMITS), encoding="utf-8")
    default_positions = StaticPositionSource(
        PortfolioSnapshot(
            pod_id=POD,
            as_of=NOW,
            positions={INSTRUMENT: 1.0},
            marks={INSTRUMENT: 50000.0},
            realized_pnl_today=-100.0,
        )
    )

    def build(kill_switch=None, positions=None, ledger=None):
        return PreTradeGate(
            mandate_path=tmp_path / "mandate.yaml",
            risk_limits_path=tmp_path / "risk.yaml",
            kill_switch=kill_switch or KillSwitch(tmp_path / "HALT_TRADING"),
            ledger=ledger or AuditLedger(tmp_path / "audit" / "gate.jsonl"),
            positions=positions if positions is not None else default_positions,
            clock=lambda: NOW,
        )

    build.tmp_path = tmp_path
    build.halt_path = tmp_path / "HALT_TRADING"
    return build


@pytest.fixture
def valid_order():
    """An order comfortably inside every limit in the fixtures above."""
    return ProposedOrder(
        order_id="ord-1",
        pod_id=POD,
        instrument=INSTRUMENT,
        side="buy",
        quantity=1.0,
        limit_price=50000.0,
    )


# --------------------------------------------------------------------------- #
# System-of-record — a real migrated SQLite database.                          #
# --------------------------------------------------------------------------- #


@pytest.fixture
def migrated_db():
    """``(conn, SQLiteSupabaseClient)`` over ``migrations/*.sql`` applied to
    an in-memory SQLite database — the same schema (and CHECK constraints)
    the production Postgres system-of-record carries.
    """
    from tests.migrations.db import SQLiteSupabaseClient, fresh_db

    conn = fresh_db()
    return conn, SQLiteSupabaseClient(conn)
