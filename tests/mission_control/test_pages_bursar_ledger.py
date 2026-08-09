"""The Bursar's Ledger page: D-012 gate, read live off a real ``ledger/`` dir."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="streamlit is mission_control's UI dep — requirements-missioncontrol.txt")

from mission_control.local_sources import bursar_summary  # noqa: E402
from mission_control.pages.bursar_ledger import render  # noqa: E402


def test_render_smoke_over_a_real_bursar_summary(tmp_path):
    (tmp_path / "2026-08.md").write_text(
        "| date | category | amount_usd | notes |\n|---|---|---:|---|\n"
        "| 2026-08-01 | llm_api | 150 | over threshold |\n"
        "| 2026-08-02 | bad_category | 5 | broken |\n",
        encoding="utf-8",
    )

    summary = bursar_summary(tmp_path)

    render(summary)  # must not raise, including the malformed-line branch
    assert summary["errors"]
