"""System map (SPEC §15): the landing page — one screen, whole-system state.

Four panels, each a pure read over a source this package already has a
read-only path to:

* **trial counter** — the Supabase ``trials`` mirror (same number the Arena
  leaderboard shows; MLflow remains the counter of record, SPEC §3).
* **tributes in flight** — tributes currently ``in_arena``.
* **regime state** — the most recent Gamemaker regime-split gate
  (``mission_control.local_sources.latest_regime_gate``); there is no live
  Observatory feed anywhere in the repo yet (see that function's docstring),
  so this is the last regime attribution actually computed and persisted,
  never a fabricated "current" reading.
* **predicates near tripping** — every Cryochamber tribute's revival
  predicates, ranked by proximity (:mod:`mission_control.pages.cryochamber`'s
  own gauge math, reused rather than reimplemented).

Nothing here writes anything; nothing here computes a number that is not
already sitting in a real record somewhere.
"""
from __future__ import annotations

from typing import Optional

import streamlit as st

from mission_control.data import MissionControlReader
from mission_control.local_sources import latest_regime_gate
from mission_control.pages._shared import reader, status_badge
from mission_control.pages.cryochamber import (
    current_value,
    predicate_proximity,
    revival_predicates,
)

#: Proximity at or above this is surfaced on the map as "near tripping" —
#: below it, a predicate is just one of many not-yet-close conditions and
#: belongs on the Cryochamber page, not the one-screen summary.
NEAR_TRIPPING_THRESHOLD = 0.7


def near_tripping_predicates(cryo_rows: "list[dict]") -> "list[dict]":
    """Cryo tributes' predicates at or above :data:`NEAR_TRIPPING_THRESHOLD`.

    Sorted by proximity descending — the predicate closest to triggering a
    revival is what the operator most needs to see first. A predicate with
    no current reading (``proximity is None``, i.e. "not live-wired yet")
    never appears here: an unknown is not a near-miss.
    """
    near = []
    for tribute in cryo_rows:
        for predicate in revival_predicates(tribute):
            metric, op, threshold = predicate.get("metric"), predicate.get("op"), predicate.get("value")
            current = current_value(tribute, metric)
            proximity = predicate_proximity(op, threshold, current)
            if proximity is not None and proximity >= NEAR_TRIPPING_THRESHOLD:
                near.append({
                    "tribute_id": tribute["id"],
                    "tribute_name": tribute.get("name"),
                    "metric": metric,
                    "op": op,
                    "threshold": threshold,
                    "current": current,
                    "proximity": proximity,
                })
    return sorted(near, key=lambda p: p["proximity"], reverse=True)


def render(reader_: MissionControlReader) -> None:
    st.subheader("System map")
    st.caption("One screen, whole-system state (SPEC §15 landing page).")

    st.metric("Global trial counter (MLflow mirror)", len(reader_.trials()))
    st.caption("MLflow remains the trial counter of record (SPEC §3) — this mirrors it for display.")

    in_flight = reader_.tributes(status="in_arena")
    st.metric("Tributes in flight", len(in_flight))
    for row in in_flight:
        st.caption(f"{status_badge(row['status'])} {row['id']} — {row['name']}")

    st.divider()
    st.markdown("**Regime state**")
    regime_gate = latest_regime_gate(reader_.verdicts())
    if regime_gate is None:
        st.caption("No regime-split gate on record yet — nothing judged past SPEC §8 step 5.")
    else:
        st.caption(
            f"Last computed for {regime_gate['tribute_id']} at {regime_gate.get('judged_at') or '—'} "
            f"— status {regime_gate.get('status', 'NOT_RUN')}"
        )
        for regime in (regime_gate.get("detail") or {}).get("regimes", []):
            st.caption(f"{regime.get('regime')}: Sharpe {regime.get('sharpe')} over {regime.get('n_obs')} obs")

    st.divider()
    st.markdown("**Predicates near tripping**")
    near = near_tripping_predicates(reader_.cryochamber())
    if not near:
        st.caption("Nothing within range — see Cryochamber for every frozen tribute's predicates.")
    else:
        for predicate in near:
            st.progress(
                predicate["proximity"],
                text=(
                    f"{predicate['tribute_id']} — {predicate['metric']} {predicate['op']} "
                    f"{predicate['threshold']} (current {predicate['current']}, "
                    f"{predicate['proximity']:.0%})"
                ),
            )


def main() -> None:
    st.set_page_config(page_title="System Map — Mission Control", page_icon="🗺️", layout="centered")
    render(reader())


if __name__ == "__main__":
    main()
