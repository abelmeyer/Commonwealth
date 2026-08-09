"""Cryochamber (SPEC §15): frozen tributes with live gauges of predicate proximity.

SPEC §7's manifest schema puts a cryo'd tribute's revival predicates under
``cryo.revival_predicates: [{metric, op, value}, ...]`` in the YAML
frontmatter (machine-checkable by the Warden, SPEC §9) —
``tributes.frontmatter`` carries that YAML losslessly. The Warden's own
current readings for each metric are not yet a Supabase column or table (the
Warden loop itself ships in Phase 6, SPEC §18); when present they are read
from the same optional ``cryo.current_values`` map. Until the Warden is
wired, proximity renders as "not live-wired yet" rather than a fabricated
number — an empty gauge is honest, a guessed one is not.
"""
from __future__ import annotations

import operator
from typing import Optional

import streamlit as st

from mission_control.data import MissionControlReader
from mission_control.pages._shared import reader

_OPS = {"<=": operator.le, "<": operator.lt, ">=": operator.ge, ">": operator.gt, "==": operator.eq}


def revival_predicates(tribute: dict) -> "list[dict]":
    """``frontmatter.cryo.revival_predicates``, or ``[]`` if none recorded."""
    frontmatter = tribute.get("frontmatter") or {}
    cryo = frontmatter.get("cryo") or {}
    return cryo.get("revival_predicates") or []


def current_value(tribute: dict, metric: str) -> Optional[float]:
    """The Warden's latest reading for ``metric``, if the optional
    ``frontmatter.cryo.current_values`` map carries one."""
    frontmatter = tribute.get("frontmatter") or {}
    cryo = frontmatter.get("cryo") or {}
    return (cryo.get("current_values") or {}).get(metric)

def predicate_proximity(op: str, threshold: Optional[float], current: Optional[float]) -> Optional[float]:
    """How close ``current`` is to tripping ``op``/``threshold``, in [0, 1].

    ``1.0`` means the predicate is already satisfied (the Warden would trip
    it tonight); ``0.0`` means far from tripping. Returns ``None`` when there
    is no current reading to gauge against — the caller must render that as
    "not live-wired yet", never as a fabricated 0.
    """
    if current is None or threshold is None or op not in _OPS:
        return None
    if _OPS[op](current, threshold):
        return 1.0
    scale = abs(threshold) if threshold else 1.0
    distance = abs(current - threshold) / scale
    # Capped below 1.0: this branch is reached only when NOT tripped (e.g. a
    # strict `<` sitting exactly on the boundary), so 1.0 stays reserved for
    # an actual trip — a gauge reading 100% while still frozen would be a lie.
    return max(0.0, min(0.99, 1.0 - min(distance, 1.0)))


def render(reader_: MissionControlReader) -> None:
    st.subheader("Cryochamber 🧊")
    st.caption("Frozen tributes with live gauges of predicate proximity (SPEC §15).")

    rows = reader_.cryochamber()
    if not rows:
        st.caption("Empty — nothing is frozen.")
        return

    for row in rows:
        with st.container(border=True):
            st.markdown(f"**🧊 {row['id']} — {row['name']}**")
            st.caption(f"{row['district']} · {row['family']}")
            frontmatter = row.get("frontmatter") or {}
            cryo = frontmatter.get("cryo") or {}
            if cryo.get("reasons"):
                st.caption(f"Frozen for: {', '.join(cryo['reasons'])}")

            predicates = revival_predicates(row)
            if not predicates:
                st.caption("No machine-checkable revival predicates recorded yet.")
                continue

            for predicate in predicates:
                metric, op, threshold = predicate.get("metric"), predicate.get("op"), predicate.get("value")
                current = current_value(row, metric)
                proximity = predicate_proximity(op, threshold, current)
                st.markdown(f"*{metric}* {op} {threshold}")
                if proximity is None:
                    st.caption(f"Current: — (not live-wired yet; the Warden loop ships in Phase 6)")
                else:
                    st.progress(proximity, text=f"current {current} — {proximity:.0%} toward tripping")


def main() -> None:
    st.set_page_config(page_title="Cryochamber — Mission Control", page_icon="🧊", layout="centered")
    render(reader())


if __name__ == "__main__":
    main()
