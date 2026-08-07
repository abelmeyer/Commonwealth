"""Mission Control — Tier-1 Streamlit dashboard (SPEC §15).

Run with:

    streamlit run mission_control/app.py

STRICTLY READ-ONLY: every widget on this page renders data fetched via
:class:`mission_control.data.MissionControlReader`, and live updates arrive
via :class:`mission_control.realtime.RealtimeSubscriber` (subscribe-only).
There is no form, button, or input anywhere in this file that writes back to
Supabase or to any other system of record — that absence is the D-045
invariant made visible in the diff.

Layout is single-column and tab-based (``st.set_page_config(layout="centered")``
plus ``st.tabs``, no wide multi-column grids) so it stays usable on a phone
screen without horizontal scrolling, per D-045's phone-reachable acceptance
criterion.
"""
from __future__ import annotations

import queue
from typing import Any

import streamlit as st

from mission_control.config import CredentialsNotConfigured, MissionControlConfig
from mission_control.data import (
    TRIBUTE_STATUSES,
    MissionControlReader,
    build_client,
    running_total_series,
)
from mission_control.realtime import REALTIME_TABLES, RealtimeSubscriber


@st.cache_resource
def _client() -> Any:
    return build_client(MissionControlConfig())


@st.cache_resource
def _reader() -> MissionControlReader:
    return MissionControlReader(_client())


def _realtime_events() -> "queue.Queue":
    """The current session's inbox for realtime push events (SPEC §16)."""
    if "mc_realtime_events" not in st.session_state:
        st.session_state["mc_realtime_events"] = queue.Queue()
    return st.session_state["mc_realtime_events"]


def _ensure_realtime_subscription() -> None:
    """Open the Realtime channels once per session; a no-op on every rerun after."""
    if st.session_state.get("mc_realtime_subscriber") is not None:
        return
    events = _realtime_events()
    subscriber = RealtimeSubscriber(_client())
    subscriber.subscribe(REALTIME_TABLES, lambda table, payload: events.put((table, payload)))
    st.session_state["mc_realtime_subscriber"] = subscriber


def _drain_events(events: "queue.Queue") -> int:
    """Pop every pending event off the queue, returning how many arrived."""
    count = 0
    while True:
        try:
            events.get_nowait()
        except queue.Empty:
            break
        count += 1
    return count


@st.fragment(run_every=2)
def _live_refresh_watcher() -> None:
    """Checks the local push-event inbox, not Supabase — the dashboard itself
    never polls the database (SPEC §16); this only notices what Realtime's
    websocket already delivered and reruns the page to show it."""
    if _drain_events(_realtime_events()) > 0:
        st.rerun()


def _status_badge(status: str) -> str:
    return {
        "draft": "📝", "in_arena": "⚔️", "judged": "⚖️", "victor": "🏆",
        "bench": "🪑", "cryo": "🧊", "graveyard": "💀",
    }.get(status, "•")


def _status_legend() -> str:
    return "  ".join(f"{_status_badge(s)} {s}" for s in TRIBUTE_STATUSES)


def render_roster(reader: MissionControlReader) -> None:
    st.subheader("Tribute roster")
    st.caption(_status_legend())
    status = st.selectbox("Status", ["all", *TRIBUTE_STATUSES], key="roster_status")
    rows = reader.tributes(status=None if status == "all" else status)
    if not rows:
        st.caption("No tributes.")
        return
    for row in rows:
        with st.container(border=True):
            st.markdown(f"**{_status_badge(row['status'])} {row['id']} — {row['name']}**")
            st.caption(f"{row['district']} · {row['family']} · {row['status']}")


def render_verdicts(reader: MissionControlReader) -> None:
    st.subheader("Verdicts")
    rows = reader.verdicts()
    if not rows:
        st.caption("No verdicts yet.")
        return
    for row in rows:
        with st.container(border=True):
            st.markdown(f"**{row['tribute_id']} — {row['outcome']}**")
            st.metric("DSR", row.get("dsr") if row.get("dsr") is not None else "—")
            st.metric("PBO", row.get("pbo") if row.get("pbo") is not None else "—")
            st.caption(f"n_trials = {row['n_trials']} · judged {row.get('judged_at', '')}")


def render_lifecycle(reader: MissionControlReader) -> None:
    st.subheader("Lifecycle history")
    tribute_id = st.text_input("Filter by tribute id (blank = all)", key="lifecycle_filter")
    rows = reader.lifecycle_events(tribute_id=tribute_id or None)
    if not rows:
        st.caption("No lifecycle events.")
        return
    for row in rows:
        with st.container(border=True):
            arrow = f"{row['from_status'] or 'intake'} → {_status_badge(row['to_status'])} {row['to_status']}"
            st.markdown(f"**{row['tribute_id']}** · {arrow}")
            st.caption(f"{row['reason']} — {row['actor']} @ {row.get('occurred_at', '')}")


def render_graveyard(reader: MissionControlReader) -> None:
    st.subheader("Graveyard 💀")
    st.caption("Dead as visible as alive (SPEC §15 design rule).")
    rows = reader.graveyard()
    if not rows:
        st.caption("Empty — nothing has died yet.")
        return
    for row in rows:
        with st.container(border=True):
            st.markdown(f"**{row['id']} — {row['name']}**")
            st.caption(f"{row['district']} · {row['family']}")


def render_cryochamber(reader: MissionControlReader) -> None:
    st.subheader("Cryochamber 🧊")
    rows = reader.cryochamber()
    if not rows:
        st.caption("Empty — nothing is frozen.")
        return
    for row in rows:
        with st.container(border=True):
            st.markdown(f"**{row['id']} — {row['name']}**")
            st.caption(f"{row['district']} · {row['family']}")


def render_ledger(reader: MissionControlReader) -> None:
    st.subheader("The Ledger")
    st.caption("Feeds the D-012 hardware-decision gate.")
    rows = reader.ledger()
    if not rows:
        st.caption("No ledger entries.")
        return
    total = sum(r["amount_usd"] for r in rows)
    st.metric("Total logged spend (USD)", f"{total:,.2f}")
    series = running_total_series(rows)
    if len(series) > 1:
        st.line_chart(series, x="entry_date", y="running_total_usd")
    for row in rows:
        with st.container(border=True):
            st.markdown(f"**{row['entry_date']} — {row['category']}**: ${row['amount_usd']:,.2f}")
            if row.get("notes"):
                st.caption(row["notes"])


def main() -> None:
    st.set_page_config(page_title="Mission Control", page_icon="🎮", layout="centered")
    st.title("Mission Control")
    st.caption("Read-only system state (D-045 Tier B). Writes happen at the laptop, never here.")

    try:
        reader = _reader()
        _ensure_realtime_subscription()
    except CredentialsNotConfigured as exc:
        st.error(str(exc))
        return

    _live_refresh_watcher()

    tabs = st.tabs(["Roster", "Verdicts", "Lifecycle", "Graveyard", "Cryochamber", "Ledger"])
    with tabs[0]:
        render_roster(reader)
    with tabs[1]:
        render_verdicts(reader)
    with tabs[2]:
        render_lifecycle(reader)
    with tabs[3]:
        render_graveyard(reader)
    with tabs[4]:
        render_cryochamber(reader)
    with tabs[5]:
        render_ledger(reader)


if __name__ == "__main__":
    main()
