"""Village audit ledger (SPEC §12/§15, D-030): every gate decision, read live.

``village.ledger.AuditLedger`` is a hash-chained, append-only JSONL file, not
a Supabase table (see ``mission_control.local_sources``'s module docstring),
so this page reads it by path — ``MissionControlConfig.village_audit_ledger_path``
— rather than through ``MissionControlReader``. There is no default path:
the audit ledger's location is deploy-specific (``village/`` ships no
convention either, per its own README), so an unconfigured deploy renders an
honest "not configured" message instead of guessing a path.

Reading the ledger is itself read-only: :meth:`AuditLedger.read_records` and
:meth:`AuditLedger.verify` only open the file for reading and never write to
it (enforced by ``tests/village/test_no_execution_capability.py`` on the
``village`` side, and by this package's own recursive read-only guard on
whatever calls them here).
"""
from __future__ import annotations

import streamlit as st

from mission_control.local_sources import village_audit_records, village_audit_verification
from mission_control.pages._shared import local_config


def render(path: "str | None") -> None:
    st.subheader("Village audit ledger")
    st.caption("Append-only record of every pre-trade gate decision (SPEC §12, D-030).")

    if not path:
        st.caption(
            "Not configured — set MC_VILLAGE_AUDIT_LEDGER_PATH to the pod's "
            "audit-ledger file to see gate decisions here."
        )
        return

    verification = village_audit_verification(path)
    if verification.ok:
        st.caption(f"Chain verified: {verification.entries} record(s), no tampering detected.")
    else:
        st.error(f"Chain verification FAILED: {verification.reason}")

    records = village_audit_records(path)
    if not records:
        st.caption("No gate decisions recorded yet.")
        return

    denied = sum(1 for r in records if not r.get("allowed"))
    st.metric("Decisions recorded", len(records))
    st.metric("Denied", denied)

    for record in reversed(records):
        with st.container(border=True):
            verdict = "ALLOWED" if record.get("allowed") else "DENIED"
            st.markdown(f"**{verdict}** — {record.get('order_id', '—')} @ {record.get('decided_at', '—')}")
            st.caption(
                f"{record.get('pod_id', '—')} · {record.get('instrument', '—')} · "
                f"{record.get('side', '—')} {record.get('quantity', '—')}"
            )
            if record.get("codes"):
                st.caption(f"Codes: {', '.join(record['codes'])}")
            if record.get("reason"):
                st.caption(f"Reason: {record['reason']}")


def main() -> None:
    st.set_page_config(page_title="Village Audit — Mission Control", page_icon="🛡️", layout="centered")
    render(local_config().village_audit_ledger_path)


if __name__ == "__main__":
    main()
