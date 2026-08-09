"""Wiring tests for the non-Supabase sources (Track AN): bursar, village,
chronicle, and the regime-gate lookup.

These exercise ``mission_control.local_sources`` against the SAME fixtures
its underlying packages already use for themselves (a real ``bursar`` file
parse, a real ``village`` audit ledger on disk) so the wiring is proven
against real record shapes, not a second layer of fakes.
"""
from __future__ import annotations

from pathlib import Path

from village.decision import Decision

from mission_control.local_sources import (
    bursar_summary,
    chronicle_entries,
    latest_regime_gate,
    village_audit_records,
    village_audit_verification,
)


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_bursar_summary_reads_the_real_ledger_dir(tmp_path):
    _write(
        tmp_path / "2026-08.md",
        "| date | category | amount_usd | notes |\n|---|---|---:|---|\n"
        "| 2026-08-01 | llm_api | 150 | over threshold |\n",
    )

    summary = bursar_summary(tmp_path)

    assert summary["gate"]["latest_month"] == "2026-08"
    assert summary["gate"]["monthly_run_rate_usd"] == "150"
    assert summary["rows"][0]["category"] == "llm_api"
    assert summary["errors"] == []


def test_bursar_summary_surfaces_malformed_lines_not_drops_them(tmp_path):
    _write(
        tmp_path / "2026-08.md",
        "| date | category | amount_usd | notes |\n|---|---|---:|---|\n"
        "| not-a-date | llm_api | 150 | broken |\n",
    )

    summary = bursar_summary(tmp_path)

    assert len(summary["errors"]) == 1
    assert summary["errors"][0]["source_file"].endswith("2026-08.md")


def _decision(order_id: str, allowed: bool) -> Decision:
    from village.decision import REQUIRED_CHECK_SET, CheckResult

    if allowed:
        checks = tuple(CheckResult(name=name, passed=True) for name in sorted(REQUIRED_CHECK_SET))
    else:
        checks = tuple(
            CheckResult(name=name, passed=(name != sorted(REQUIRED_CHECK_SET)[0]), code="OVER_LIMIT", detail="d")
            for name in sorted(REQUIRED_CHECK_SET)
        )

    return Decision(
        decided_at="2026-08-09T00:00:00Z",
        order_id=order_id,
        pod_id="pod-1",
        instrument="BTC-USD-PERP",
        side="buy",
        quantity=1.0,
        limit_price=100.0,
        checks=checks,
    )


def test_village_audit_records_reads_a_real_ledger_file(tmp_path):
    from village.ledger import AuditLedger

    path = tmp_path / "gate.jsonl"
    ledger = AuditLedger(path)
    ledger.append(_decision("ord-1", allowed=True).as_record())
    ledger.append(_decision("ord-2", allowed=False).as_record())

    records = village_audit_records(path)

    assert [r["order_id"] for r in records] == ["ord-1", "ord-2"]
    assert records[1]["allowed"] is False


def test_village_audit_records_on_a_missing_file_is_an_empty_list(tmp_path):
    assert village_audit_records(tmp_path / "does-not-exist.jsonl") == []


def test_village_audit_verification_detects_tampering(tmp_path):
    from village.ledger import AuditLedger

    path = tmp_path / "gate.jsonl"
    ledger = AuditLedger(path)
    ledger.append(_decision("ord-1", allowed=True).as_record())

    ok = village_audit_verification(path)
    assert ok.ok is True

    path.write_text(path.read_text().replace("ord-1", "ord-9"), encoding="utf-8")
    tampered = village_audit_verification(path)
    assert tampered.ok is False


def test_chronicle_entries_reshapes_real_tribute_and_verdict_rows():
    tributes = [{"id": "t-1", "name": "Alpha", "status": "judged", "mechanism": "carry"}]
    verdicts = [{
        "tribute_id": "t-1",
        "status": "judged",
        "disposition": "victor",
        "n_trials": 5,
        "holdout": "not run",
        "graduation_blocked_by": ["holdout"],
        "gates": [{"gate": "dsr", "status": "PASS", "value": 0.7, "detail": {"sharpe": 1.2}}],
        "judged_at": "2026-08-01T00:00:00Z",
    }]

    entries = chronicle_entries(tributes, verdicts)

    assert len(entries) == 1
    entry = entries[0]
    assert entry.tribute.id == "t-1"
    assert entry.latest_verdict.disposition == "victor"
    assert entry.latest_verdict.deflated_sharpe == 0.7
    assert entry.latest_verdict.raw_sharpe == 1.2


def test_chronicle_entries_never_drops_a_tribute_without_a_verdict():
    tributes = [{"id": "t-1", "name": "Alpha"}, {"id": "t-2", "name": "Beta"}]

    entries = chronicle_entries(tributes, [])

    assert {e.tribute.id for e in entries} == {"t-1", "t-2"}
    assert all(e.latest_verdict is None for e in entries)


def test_latest_regime_gate_returns_the_most_recent_one():
    verdicts = [
        {
            "tribute_id": "t-1",
            "judged_at": "2026-08-01T00:00:00Z",
            "gates": [{"gate": "regimes", "status": "PASS", "detail": {"regimes": [{"regime": "calm"}]}}],
        },
        {
            "tribute_id": "t-2",
            "judged_at": "2026-08-05T00:00:00Z",
            "gates": [{"gate": "regimes", "status": "FAIL", "detail": {"regimes": [{"regime": "vol_spike"}]}}],
        },
    ]

    latest = latest_regime_gate(verdicts)

    assert latest["tribute_id"] == "t-2"
    assert latest["status"] == "FAIL"


def test_latest_regime_gate_is_none_when_no_verdict_has_run_it():
    verdicts = [{"tribute_id": "t-1", "judged_at": "2026-08-01T00:00:00Z", "gates": [{"gate": "dsr"}]}]

    assert latest_regime_gate(verdicts) is None
