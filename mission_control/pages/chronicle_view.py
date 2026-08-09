"""Chronicle view (SPEC §15/§19, RULES §7): the public research log, read live.

``chronicle.generator`` renders ``chronicle.records.ChronicleEntry`` objects
to markdown for publication; this page skips the markdown step and renders
the SAME typed objects straight from the tribute/verdict rows Mission
Control already reads via :class:`mission_control.data.MissionControlReader`
— one Supabase round-trip, reshaped two ways, never a second client.

The honesty property Chronicle exists to enforce (RULES §7) carries over
unchanged here: ``chronicle.records.build_entries`` never drops a tribute row
for lacking a verdict, so a tribute with no judgment yet still gets a row
that says so, and a dead tribute's cause is read from the same ``raw``
frontmatter every other page uses — nothing here can show a partial picture.
"""
from __future__ import annotations

import streamlit as st

from mission_control.data import MissionControlReader
from mission_control.local_sources import chronicle_entries
from mission_control.pages._shared import reader, status_badge


def render(reader_: MissionControlReader) -> None:
    st.subheader("Chronicle")
    st.caption("The public research log (RULES §7), rendered live from the same records it publishes.")

    entries = chronicle_entries(reader_.tributes(), reader_.verdicts())
    if not entries:
        st.caption("No tributes registered yet.")
        return

    for entry in entries:
        tribute = entry.tribute
        with st.container(border=True):
            st.markdown(f"**{status_badge(tribute.status or '')} {tribute.id} — {tribute.name or '—'}**")
            st.caption(f"{tribute.district or '—'} · {tribute.family or '—'} · {tribute.status or '—'}")
            if tribute.mechanism:
                st.markdown(f"*Mechanism:* {tribute.mechanism}")
            if tribute.death is not None:
                st.markdown(f"*Cause of death:* {tribute.death.cause or 'unknown'}")

            verdict = entry.latest_verdict
            if verdict is None:
                st.caption("No verdict on record yet.")
                continue

            st.caption(
                f"Disposition: {verdict.disposition or '—'} · holdout: {verdict.holdout or 'not run'} · "
                f"n_trials at judgment: {verdict.n_trials if verdict.n_trials is not None else '—'}"
            )
            if verdict.graduation_blocked_by:
                st.caption(f"Graduation blocked by: {', '.join(verdict.graduation_blocked_by)}")
            col_raw, col_dsr = st.columns(2)
            col_raw.metric("Raw Sharpe", verdict.raw_sharpe if verdict.raw_sharpe is not None else "—")
            col_dsr.metric("Deflated Sharpe (DSR)", verdict.deflated_sharpe if verdict.deflated_sharpe is not None else "—")
            for gate in verdict.gates:
                st.caption(f"· {gate.gate}: {gate.status}" + (f" — {gate.reason}" if gate.reason else ""))


def main() -> None:
    st.set_page_config(page_title="Chronicle — Mission Control", page_icon="📰", layout="centered")
    render(reader())


if __name__ == "__main__":
    main()
