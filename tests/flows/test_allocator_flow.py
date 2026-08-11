"""The Allocator/Report loop (SPEC §11, §12, §16 loop 5): reads live records
+ reconciliation reports, PROPOSES an allocation, never applies one, and
alerts loudly the moment any pod is halted for new orders.

``allocator/`` and ``reconcile/`` are real and already fully tested
(tests/allocator/, tests/reconcile/), so these tests build real
``LiveTrackRecord``/``ReconciliationReport`` instances rather than faking an
already-built package — only the two genuinely-unbuilt sources (where live
records and reconciliation reports come FROM) and the alerter are faked
here, mirroring tests/flows/test_warden.py's approach to ``lifecycle``.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
from pathlib import Path

from allocator import AllocationPolicy, LiveReturnObservation, live_track_record
from reconcile import Discrepancy, DiscrepancyCategory, ReconciliationReport

from flows.allocator_flow import ALLOCATOR_LOOP, ARTIFACT_NAME, generate_report
from flows.artifacts import ArtifactStore
from tests.flows.fakes import (
    FakeAlerter,
    FakeArtifactSink,
    FakeLiveRecordSource,
    FakeReconciliationSource,
    fixed_clock,
)

EPOCH = dt.date(2026, 1, 1)


def _track(returns, pod, start=EPOCH):
    obs = [
        LiveReturnObservation(start + dt.timedelta(days=i), float(r), f"recon-{pod}-{i}")
        for i, r in enumerate(returns)
    ]
    return live_track_record(pod, obs)


CLEAN_REPORT = ReconciliationReport()

HALTED_REPORT = ReconciliationReport(
    position_discrepancies=(
        Discrepancy(
            category=DiscrepancyCategory.QUANTITY_MISMATCH,
            symbol="BTC-USD",
            key="pod-b",
            detail="internal 1.0 vs venue 0.98",
        ),
    )
)


def test_module_declares_its_metadata():
    assert ALLOCATOR_LOOP.name == "allocator-report"
    assert ALLOCATOR_LOOP.schedule
    assert set(ALLOCATOR_LOOP.depends_on) == {"recorder-health", "nightly-qc", "warden-sweep"}


def test_clean_reconciliation_produces_a_proposed_allocation_and_one_alert():
    records = [_track([0.001, 0.002, -0.0005, 0.0015], "pod-a"), _track([0.0008, 0.001, 0.0012, -0.0003], "pod-b")]
    live_source = FakeLiveRecordSource(records)
    recon_source = FakeReconciliationSource({"pod-a": CLEAN_REPORT, "pod-b": CLEAN_REPORT})
    alerter = FakeAlerter()

    report = generate_report(
        live_source, recon_source, alerter, policy=AllocationPolicy(), clock=fixed_clock()
    )

    assert report.reconciliation_clean
    assert report.halted_pods == ()
    assert report.allocation is not None
    assert report.allocation_error is None
    assert set(report.allocation.pod_ids) == {"pod-a", "pod-b"}

    # exactly one alert: the routine morning report. No halt alert, no error.
    assert len(alerter.sent) == 1
    assert alerter.sent[0]["title"] == "Morning report"
    assert alerter.sent[0]["severity"] == "info"


def test_halted_pod_alerts_loudly_and_allocation_still_computed_for_all_pods():
    records = [_track([0.001, 0.002, -0.0005, 0.0015], "pod-a"), _track([0.0008, 0.001, 0.0012, -0.0003], "pod-b")]
    live_source = FakeLiveRecordSource(records)
    recon_source = FakeReconciliationSource({"pod-a": CLEAN_REPORT, "pod-b": HALTED_REPORT})
    alerter = FakeAlerter()

    report = generate_report(live_source, recon_source, alerter, clock=fixed_clock())

    assert not report.reconciliation_clean
    assert report.halted_pods == ("pod-b",)
    # a reconciliation break does not withhold the proposal
    assert report.allocation is not None
    assert set(report.allocation.pod_ids) == {"pod-a", "pod-b"}

    titles = [a["title"] for a in alerter.sent]
    assert "Reconciliation break — new orders halted" in titles
    assert "Morning report" in titles
    halt_alert = next(a for a in alerter.sent if a["title"].startswith("Reconciliation break"))
    assert halt_alert["severity"] == "error"
    assert "pod-b" in halt_alert["message"]


def test_no_live_records_still_renders_a_report_instead_of_crashing():
    live_source = FakeLiveRecordSource([])
    recon_source = FakeReconciliationSource({"pod-a": CLEAN_REPORT})
    alerter = FakeAlerter()

    report = generate_report(live_source, recon_source, alerter, clock=fixed_clock())

    assert report.allocation is None
    assert "no live track records" in report.allocation_error
    assert len(alerter.sent) == 1  # still gets the routine morning report


def test_no_jointly_observed_dates_is_caught_as_an_allocation_error_not_a_crash():
    """Two pods with disjoint calendars can't be allocated across — scenarios_from_live
    raises InsufficientLiveTrackError; the loop must catch it, not propagate it."""
    records = [
        _track([0.001, 0.002], "pod-a", start=EPOCH),
        _track([0.001, 0.002], "pod-b", start=EPOCH + dt.timedelta(days=365)),
    ]
    live_source = FakeLiveRecordSource(records)
    recon_source = FakeReconciliationSource({})
    alerter = FakeAlerter()

    report = generate_report(live_source, recon_source, alerter, clock=fixed_clock())

    assert report.allocation is None
    assert report.allocation_error is not None


def test_render_states_proposal_only_and_lists_halted_pods():
    records = [_track([0.001, 0.002, -0.0005, 0.0015], "pod-a"), _track([0.0008, 0.001, 0.0012, -0.0003], "pod-b")]
    live_source = FakeLiveRecordSource(records)
    recon_source = FakeReconciliationSource({"pod-a": CLEAN_REPORT, "pod-b": HALTED_REPORT})

    report = generate_report(live_source, recon_source, FakeAlerter(), clock=fixed_clock())
    text = report.render()

    assert "PROPOSAL ONLY" in text
    assert "human approval" in text.lower()
    assert "pod-b" in text


def test_empty_reconciliation_sources_render_clean_with_no_reports():
    live_source = FakeLiveRecordSource([])
    recon_source = FakeReconciliationSource({})

    report = generate_report(live_source, recon_source, FakeAlerter(), clock=fixed_clock())

    assert report.reconciliation == ()
    assert report.reconciliation_clean  # vacuously — nothing halted


# -- the report is written down, not just announced --------------------------


def _records():
    return [
        _track([0.001, 0.002, -0.0005, 0.0015], "pod-a"),
        _track([0.0008, 0.001, 0.0012, -0.0003], "pod-b"),
    ]


def _run(store, *, reports=None, records=None, alerter=None):
    return generate_report(
        FakeLiveRecordSource(_records() if records is None else records),
        FakeReconciliationSource(reports if reports is not None else {"pod-a": CLEAN_REPORT}),
        alerter or FakeAlerter(),
        policy=AllocationPolicy(),
        store=store,
        clock=fixed_clock(),
    )


def test_the_report_is_persisted_alongside_the_alert_not_instead_of_it():
    store, alerter = FakeArtifactSink(), FakeAlerter()

    report = _run(store, alerter=alerter)

    assert store.only()["name"] == ARTIFACT_NAME
    assert report.persisted_path == "data/flows/morning_report/fake.json"
    assert report.persist_error is None
    # the alert still went out, unchanged
    assert [a["title"] for a in alerter.sent] == ["Morning report"]
    assert "PROPOSAL ONLY" in alerter.sent[0]["message"]


def test_the_artifact_records_the_date_the_verdict_and_the_full_rendered_report():
    store = FakeArtifactSink()

    _run(store)

    data = store.only()["data"]
    assert data["date"] == "2026-08-07"
    assert data["ran_at_utc"] == "2026-08-07T04:00:00Z"
    assert data["reconciliation"]["clean"] is True
    assert data["reconciliation"]["reports_read"] == 1
    assert "PROPOSAL ONLY" in data["rendered_report"]


def test_a_halt_is_a_first_class_field_not_prose_to_be_grepped_out():
    store = FakeArtifactSink()

    _run(store, reports={"pod-a": CLEAN_REPORT, "pod-b": HALTED_REPORT})

    data = store.only()["data"]
    recon = data["reconciliation"]
    assert recon["halted"] is True
    assert recon["halted_pods"] == ["pod-b"]
    assert recon["new_orders_blocked_for"] == ["pod-b"]
    assert recon["clean"] is False
    halted_pod = next(p for p in recon["pods"] if p["pod_id"] == "pod-b")
    assert halted_pod["halt_trading"] is True
    assert halted_pod["new_orders_blocked"] is True
    assert halted_pod["discrepancy_count"] == 1
    # SPEC §12 halts NEW ORDERS; it does not withhold the proposal, and the
    # artifact has to show both facts at once.
    assert data["proposed_allocation"]["computed"] is True


def test_nothing_in_the_artifact_can_be_read_as_an_executed_allocation():
    """THE claim of this track's allocator half. A record outlives everyone
    who remembers the context in which it was written, so the file itself has
    to be unambiguous: the weights were proposed and were NOT put into effect.
    """
    store = FakeArtifactSink()

    _run(store, reports={"pod-a": CLEAN_REPORT, "pod-b": HALTED_REPORT})

    data = store.only()["data"]
    proposal = data["proposed_allocation"]

    # four independent ways to reach the same fact
    assert "weights" not in proposal and "allocation" not in data
    assert set(proposal["proposed_weights"]) == {"pod-a", "pod-b"}
    assert proposal["is_proposal"] is True
    assert proposal["applied"] is False
    assert proposal["requires_human_approval"] is True
    assert "PROPOSAL ONLY" in proposal["disclaimer"]
    assert data["action_taken"].startswith("none:")

    # and nothing anywhere in the document says otherwise
    text = json.dumps(data).lower()
    for forbidden in ("executed", "was applied", "applied allocation", "orders placed", "rebalanced"):
        assert forbidden not in text, f"artifact text contains {forbidden!r}"
    assert '"applied": true' not in text


def test_the_proposal_omits_numbers_it_could_not_compute_rather_than_inventing_zeros():
    store = FakeArtifactSink()

    _run(store, records=[])

    proposal = store.only()["data"]["proposed_allocation"]
    assert proposal["computed"] is False
    assert "no live track records" in proposal["not_computed_because"]
    for absent in ("proposed_weights", "proposed_cash_weight", "proposed_total_allocated"):
        assert absent not in proposal
    assert proposal["applied"] is False  # still says it, with nothing to show


def test_a_run_with_nothing_to_say_is_empty_with_a_note_never_live():
    store = FakeArtifactSink()

    _run(store, records=[], reports={})

    written = store.only()
    assert written["status"] == "empty"
    assert "no reconciliation reports and no live track records" in written["note"]


def test_a_run_with_a_reconciliation_report_is_live_even_with_no_allocation():
    store = FakeArtifactSink()

    _run(store, records=[], reports={"pod-a": HALTED_REPORT})

    assert store.only()["status"] == "live"


def test_a_failed_write_is_alerted_and_surfaced_and_never_silently_swallowed():
    store = FakeArtifactSink(raises=OSError("read-only file system"))
    alerter = FakeAlerter()

    report = _run(store, alerter=alerter)

    assert report.persisted_path is None
    assert "read-only file system" in report.persist_error
    titles = [a["title"] for a in alerter.sent]
    assert "The morning report NOT recorded" in titles
    assert "Morning report" in titles  # the day's information still goes out


def test_end_to_end_against_the_real_store_on_disk(tmp_path):
    store = ArtifactStore(tmp_path)

    report = _run(store, reports={"pod-b": HALTED_REPORT})

    written = Path(report.persisted_path)
    assert written.exists()
    envelope = json.loads(written.read_text(encoding="utf-8"))
    assert envelope["name"] == ARTIFACT_NAME
    assert envelope["data"]["reconciliation"]["halted_pods"] == ["pod-b"]
    assert envelope["data"]["proposed_allocation"]["applied"] is False


def test_no_store_means_no_write_and_no_extra_alert():
    """The store is optional so the function stays a pure computation for a
    caller that wants one — but then nothing survives the run, which is the
    condition this loop was fixed to stop being the default."""
    alerter = FakeAlerter()
    report = _run(None, alerter=alerter)

    assert report.persisted_path is None and report.persist_error is None
    assert [a["title"] for a in alerter.sent] == ["Morning report"]


# -- structural proof: this module never moves capital -----------------------


FORBIDDEN_CALL_NAMES = (
    "submit_order",
    "place_order",
    "create_order",
    "cancel_order",
    "modify_order",
    "send_order",
    "flatten",
    "close_position",
    "market_order",
    "limit_order",
    "insert",
    "update",
    "upsert",
    "delete",
    "rpc",
)


def _forbidden_calls(source: str) -> "list[str]":
    return [
        name for name in FORBIDDEN_CALL_NAMES
        if f".{name}(" in source or f" {name}(" in source or f"\n{name}(" in source
    ]


def test_allocator_flow_module_contains_no_capital_moving_calls():
    source = Path("flows/allocator_flow.py").read_text()
    hits = _forbidden_calls(source)
    assert hits == [], (
        f"flows/allocator_flow.py calls {hits}; this loop proposes an allocation and "
        "renders a report, nothing else — turning weights into orders is a separate, "
        "human-approved step outside this package."
    )


def test_forbidden_call_guard_bites_on_a_planted_call(tmp_path):
    source = Path("flows/allocator_flow.py").read_text() + "\n\n_client = None\n_client.submit_order({})\n"
    scratch = tmp_path / "planted.py"
    scratch.write_text(source)
    hits = _forbidden_calls(scratch.read_text())
    assert "submit_order" in hits


def test_allocator_flow_defines_no_module_level_side_effects():
    """Importing this module must not do anything except define names — same
    guard shape as tests/allocator/test_no_capital_access.py."""
    allowed = (
        ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef,
        ast.ClassDef, ast.Assign, ast.AnnAssign, ast.Expr, ast.Pass,
    )
    tree = ast.parse(Path("flows/allocator_flow.py").read_text())
    for node in tree.body:
        assert isinstance(node, allowed), (
            f"flows/allocator_flow.py has a top-level {type(node).__name__} statement"
        )
