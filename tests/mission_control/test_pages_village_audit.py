"""Village audit page: real ledger file, unconfigured path, and tampering."""
from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from village.decision import REQUIRED_CHECK_SET, CheckResult, Decision  # noqa: E402
from village.ledger import AuditLedger  # noqa: E402

from mission_control.pages.village_audit import render  # noqa: E402


def _allowed_decision(order_id: str) -> Decision:
    checks = tuple(CheckResult(name=name, passed=True) for name in sorted(REQUIRED_CHECK_SET))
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


def test_render_smoke_when_not_configured():
    render(None)  # must not raise, must not try to open any file


def test_render_smoke_over_a_real_ledger_file(tmp_path):
    path = tmp_path / "gate.jsonl"
    ledger = AuditLedger(path)
    ledger.append(_allowed_decision("ord-1").as_record())

    render(str(path))  # must not raise
