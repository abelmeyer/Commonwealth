"""The hourly reconciliation loop (SPEC §12).

What this suite pins down is mostly what the loop REFUSES to do: it never
reports an unknown reconciliation state as clean, it never halts anything
itself, and its production dependency is still the loud placeholder — because
the venue-statement source that a real hourly check needs does not exist in
this repo, and a loop that reconciled an empty statement would report "all
clear" every hour forever.

``reconcile/`` is real and tested, so these tests build real
``ReconciliationReport`` objects; only the persistence source (where reports
come FROM) is faked.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from reconcile import Discrepancy, DiscrepancyCategory, ReconciliationReport

from flows.artifacts import ArtifactStore
from flows.reconcile_flow import (
    ARTIFACT_NAME,
    RECONCILE_LOOP,
    ReconcileFlowConfig,
    ReconciliationSweepError,
    default_dependencies,
    run_once,
    sweep_once,
    _run_cli,
)
from tests.flows.fakes import FakeAlerter, FakeArtifactSink, FakeReconciliationSource, fixed_clock

CLEAN = ReconciliationReport()
BROKEN = ReconciliationReport(
    position_discrepancies=(
        Discrepancy(
            category=DiscrepancyCategory.QUANTITY_MISMATCH,
            symbol="BTC-USD",
            key="pod-b",
            detail="internal 1.0 vs venue 0.98",
        ),
    )
)


def test_module_declares_the_hourly_cadence_spec_12_asks_for():
    assert RECONCILE_LOOP.name == "reconciliation-sweep"
    assert RECONCILE_LOOP.schedule == "0 * * * *"
    assert "SPEC §12" in RECONCILE_LOOP.spec_ref


def test_a_clean_hour_alerts_only_the_record_and_halts_nothing():
    alerter = FakeAlerter()

    result = run_once(
        FakeReconciliationSource({"pod-a": CLEAN, "pod-b": CLEAN}), alerter, clock=fixed_clock()
    )

    assert result.clean
    assert result.halted_pods == ()
    assert alerter.sent == []  # nothing to say, and nothing invented to say it about


def test_any_mismatch_alerts_within_the_hour_and_names_the_halted_pods():
    alerter = FakeAlerter()

    result = sweep_once(
        FakeReconciliationSource({"pod-a": CLEAN, "pod-b": BROKEN}), alerter, clock=fixed_clock()
    )

    assert result.halted_pods == ("pod-b",)
    assert not result.clean
    alert = next(a for a in alerter.sent if a["title"].startswith("Reconciliation break"))
    assert alert["severity"] == "error"
    assert "pod-b" in alert["message"]
    assert "SPEC §12" in alert["message"]


def test_an_unreadable_report_is_an_unknown_state_and_never_a_clean_one():
    """The most dangerous thing this loop could do is treat "we could not
    read the report" as "the report was clean"."""
    alerter = FakeAlerter()

    class _Malformed:
        @property
        def clean(self):
            raise ValueError("truncated report")

    result = sweep_once(
        FakeReconciliationSource({"pod-a": CLEAN, "pod-b": _Malformed()}),
        alerter,
        clock=fixed_clock(),
    )

    assert result.failed == ("pod-b",)
    assert not result.ok
    assert [s.pod_id for s in result.statuses] == ["pod-a"]  # pod-a still got read
    alert = next(a for a in alerter.sent if "unreadable" in a["title"].lower())
    assert "UNKNOWN" in alert["message"]

    with pytest.raises(ReconciliationSweepError):
        run_once(
            FakeReconciliationSource({"pod-b": _Malformed()}), FakeAlerter(), clock=fixed_clock()
        )


def test_a_source_that_cannot_be_read_at_all_propagates_rather_than_sweeping_clean():
    class _Unreachable:
        def latest_reports(self):
            raise RuntimeError("reconciliation store unreachable")

    with pytest.raises(RuntimeError, match="unreachable"):
        sweep_once(_Unreachable(), FakeAlerter(), clock=fixed_clock())


# -- the hour is written down -------------------------------------------------


def test_the_halt_state_is_recorded_as_a_field_so_a_cleared_break_still_has_a_trace():
    store = FakeArtifactSink()

    sweep_once(
        FakeReconciliationSource({"pod-a": CLEAN, "pod-b": BROKEN}),
        FakeAlerter(),
        store=store,
        clock=fixed_clock(),
    )

    written = store.only()
    assert written["name"] == ARTIFACT_NAME
    assert written["status"] == "live"
    data = written["data"]
    assert data["halted"] is True
    assert data["halted_pods"] == ["pod-b"] == data["new_orders_blocked_for"]
    assert data["clean"] is False
    assert data["reports_read"] == 2
    assert data["action_taken"].startswith("none:")


def test_no_reports_is_empty_but_unreadable_reports_are_unavailable():
    """capitol/CONTRACT.md §3: "nothing happened" and "we could not look" are
    different facts, and for a safety check the difference is the whole
    point."""

    class _Malformed:
        @property
        def clean(self):
            raise ValueError("truncated")

    empty_store, unavailable_store = FakeArtifactSink(), FakeArtifactSink()

    sweep_once(FakeReconciliationSource({}), FakeAlerter(), store=empty_store, clock=fixed_clock())
    sweep_once(
        FakeReconciliationSource({"pod-b": _Malformed()}),
        FakeAlerter(),
        store=unavailable_store,
        clock=fixed_clock(),
    )

    assert empty_store.only()["status"] == "empty"
    assert "no pod is trading real capital" in empty_store.only()["note"]
    assert unavailable_store.only()["status"] == "unavailable"
    assert "UNKNOWN" in unavailable_store.only()["note"]


def test_end_to_end_against_the_real_store_on_disk(tmp_path):
    result = sweep_once(
        FakeReconciliationSource({"pod-b": BROKEN}),
        FakeAlerter(),
        store=ArtifactStore(tmp_path),
        clock=fixed_clock(),
    )

    envelope = json.loads(Path(result.persisted_path).read_text(encoding="utf-8"))
    assert envelope["data"]["halted_pods"] == ["pod-b"]
    assert envelope["provenance"]["status"] == "live"


def test_a_failed_write_is_alerted_and_surfaced():
    alerter = FakeAlerter()

    result = sweep_once(
        FakeReconciliationSource({"pod-a": CLEAN}),
        alerter,
        store=FakeArtifactSink(raises=OSError("read-only file system")),
        clock=fixed_clock(),
    )

    assert result.persisted_path is None
    assert "read-only file system" in result.persist_error
    assert "The reconciliation sweep NOT recorded" in [a["title"] for a in alerter.sent]


# -- python -m flows.reconcile_flow (deploy/commonwealth-reconcile.{service,timer}) --


def test_reconcile_flow_config_reads_the_documented_environment_variable(monkeypatch):
    monkeypatch.setenv("RECONCILE_SLACK_WEBHOOK_URL", "https://example.invalid/hook")

    config = ReconcileFlowConfig()

    assert config.slack_webhook_url == "https://example.invalid/hook"


def test_reconcile_flow_config_ignores_unrelated_environment_variables(monkeypatch):
    monkeypatch.setenv("BENCH_SLACK_WEBHOOK_URL", "https://example.invalid/other-hook")
    monkeypatch.delenv("RECONCILE_SLACK_WEBHOOK_URL", raising=False)

    config = ReconcileFlowConfig()  # must not raise on the unrelated (extra="ignore") variable

    assert config.slack_webhook_url is None


def test_cli_reports_nothing_to_do_and_exits_2_when_no_pod_has_a_report():
    deps = {"reconciliation_source": FakeReconciliationSource({}), "alerter": FakeAlerter(), "store": None}

    code, line = _run_cli(deps)

    assert code == 2
    assert "nothing to do" in line
    assert "no pod is trading real capital" in line


def test_cli_runs_and_exits_0_when_at_least_one_pod_reported():
    deps = {
        "reconciliation_source": FakeReconciliationSource({"pod-a": CLEAN}),
        "alerter": FakeAlerter(),
        "store": None,
    }

    code, line = _run_cli(deps)

    assert code == 0
    assert line.startswith("reconciliation flow done:")
    assert "1 pod report" in line


def test_cli_exits_1_and_says_why_when_the_production_source_is_unbuilt():
    deps = default_dependencies()

    code, line = _run_cli(deps)

    assert code == 1
    assert line.startswith("reconciliation flow FAILED:")
    assert "does not exist in this repo yet" in line


def test_cli_exits_1_and_says_why_on_an_unreadable_report():
    class _Malformed:
        @property
        def clean(self):
            raise ValueError("truncated report")

    deps = {
        "reconciliation_source": FakeReconciliationSource({"pod-b": _Malformed()}),
        "alerter": FakeAlerter(),
        "store": None,
    }

    code, line = _run_cli(deps)

    assert code == 1
    assert line.startswith("reconciliation flow FAILED:")
    assert "pod-b" in line


def test_main_help_does_not_touch_any_real_dependency(capsys):
    """``argparse`` is wired: ``--help`` exits 0 without calling
    :func:`default_dependencies` (and therefore without needing a real
    venue-statement source or Slack webhook)."""
    import flows.reconcile_flow as reconcile_flow_module

    with pytest.raises(SystemExit) as excinfo:
        reconcile_flow_module._main(["--help"])

    assert excinfo.value.code == 0
    assert "reconciliation" in capsys.readouterr().out.lower()


# -- what is deliberately NOT wired ------------------------------------------


def test_the_production_source_is_still_the_loud_placeholder_not_a_stub():
    """SPEC §12 wants an hourly internal-vs-venue comparison. No venue
    statement source exists in this repo, so the loop is wired against the
    injected seam and the production dependency raises on first use, naming
    what is missing. It does not quietly reconcile nothing against nothing.
    """
    deps = default_dependencies()

    with pytest.raises(NotImplementedError) as excinfo:
        deps["reconciliation_source"].latest_reports()

    message = str(excinfo.value)
    assert "does not exist in this repo yet" in message
    assert "ReconciliationReport" in message
    assert deps["alerter"] is not None and deps["store"] is not None


def test_the_loop_cannot_halt_or_place_anything_itself():
    """``reconcile/`` says ``halt_trading`` is a signal for a caller to act
    on, not an action. Nothing in flows/ may be that caller."""
    source = Path("flows/reconcile_flow.py").read_text()
    forbidden = (
        "submit_order",
        "place_order",
        "cancel_order",
        "kill_switch",
        "halt_trading(",
        "set_halt",
        "insert",
        "update",
        "upsert",
        "delete",
        "rpc",
    )
    hits = [
        name
        for name in forbidden
        if f".{name}(" in source or f" {name}(" in source or f"\n{name}(" in source
    ]
    assert hits == [], f"flows/reconcile_flow.py calls {hits}"


def _is_main_guard(node: ast.stmt) -> bool:
    """``if __name__ == "__main__":`` — the one top-level ``If`` this module
    is allowed, since it runs no code at import time and only dispatches to
    :func:`flows.reconcile_flow._main` when executed as ``python -m
    flows.reconcile_flow`` (the CLI ``deploy/commonwealth-reconcile.service``
    runs)."""
    return (
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.Eq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "__main__"
    )


def test_reconcile_flow_defines_no_module_level_side_effects():
    allowed = (
        ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef,
        ast.ClassDef, ast.Assign, ast.AnnAssign, ast.Expr, ast.Pass,
    )
    tree = ast.parse(Path("flows/reconcile_flow.py").read_text())
    for node in tree.body:
        if _is_main_guard(node):
            continue
        assert isinstance(node, allowed), (
            f"flows/reconcile_flow.py has a top-level {type(node).__name__} statement"
        )
