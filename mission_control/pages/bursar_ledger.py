"""The Bursar's Ledger (SPEC §15, D-012): the hardware-decision gate, read live.

``bursar`` parses the append-only cost logs under ``ledger/`` straight off
disk — it has no Supabase table (see ``mission_control.local_sources``'s
module docstring) — so this page reads
:func:`mission_control.local_sources.bursar_summary` instead of
``MissionControlReader``. The path comes from
``MissionControlConfig.ledger_dir`` (default ``"ledger"``, the repo's own
top-level directory), never hardcoded here.

A malformed log line is reported, never dropped silently (``bursar``'s own
invariant) — this page surfaces ``errors`` for exactly that reason.
"""
from __future__ import annotations

import streamlit as st

from mission_control.local_sources import bursar_summary
from mission_control.pages._shared import local_config


def render(summary: dict) -> None:
    st.subheader("The Bursar's Ledger")
    st.caption("Feeds the D-012 hardware-decision gate: >$100/mo LLM spend for 3 consecutive months.")

    gate = summary.get("gate") or {}
    st.metric("Latest month", gate.get("latest_month") or "—")
    st.metric("Monthly LLM run-rate (USD)", gate.get("monthly_run_rate_usd") or "0")
    st.caption(
        f"Threshold: ${gate.get('threshold_usd', '—')}/mo · "
        f"{gate.get('consecutive_months_over_threshold', 0)} of "
        f"{gate.get('consecutive_months_required', '—')} consecutive months over"
    )
    if gate.get("gate_tripped"):
        st.warning("D-012 gate TRIPPED — local-LLM hardware decision is due.")
    else:
        st.caption("Gate not tripped.")

    rows = summary.get("rows") or []
    if rows:
        st.markdown("**Spend by category / month**")
        for row in sorted(rows, key=lambda r: (r["month"], r["category"])):
            st.caption(f"{row['month']} · {row['category']}: ${row['total_usd']} ({row['row_count']} entries)")

    errors = summary.get("errors") or []
    if errors:
        st.markdown("**Malformed log lines (reported, not dropped)**")
        for error in errors:
            st.caption(f"{error['source_file']}:{error['line_no']} — {error['reason']}")


def main() -> None:
    st.set_page_config(page_title="The Ledger — Mission Control", page_icon="🧾", layout="centered")
    summary = bursar_summary(local_config().ledger_dir)
    render(summary)


if __name__ == "__main__":
    main()
