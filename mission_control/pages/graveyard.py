"""Graveyard (SPEC §15): filterable by cause of death — "the screenshot page".

SPEC §7's manifest schema puts cause of death under
``death.cause: lookahead|no_mechanism|failed_holdout|pbo|leakage|other`` in
the YAML frontmatter; ``tributes.frontmatter`` carries that YAML losslessly
(the row itself has no ``cause`` column), so that is where this page reads
it from. Dead as visible as alive (SPEC §15 design rule) — nothing here
hides a tribute; the filter only narrows which cause you're looking at.
"""
from __future__ import annotations

from typing import Optional

import streamlit as st

from mission_control.data import MissionControlReader
from mission_control.pages._shared import reader

UNKNOWN_CAUSE = "unknown"


def cause_of_death(tribute: dict) -> str:
    """``frontmatter.death.cause``, or ``"unknown"`` if not yet recorded."""
    frontmatter = tribute.get("frontmatter") or {}
    death = frontmatter.get("death") or {}
    return death.get("cause") or UNKNOWN_CAUSE


def causes_present(tributes: "list[dict]") -> "list[str]":
    """Every distinct cause of death in this Graveyard, sorted for a stable filter list."""
    return sorted({cause_of_death(t) for t in tributes})


def filter_by_cause(tributes: "list[dict]", cause: Optional[str]) -> "list[dict]":
    if cause is None:
        return list(tributes)
    return [t for t in tributes if cause_of_death(t) == cause]


def render(reader_: MissionControlReader) -> None:
    st.subheader("Graveyard 💀")
    st.caption("Dead as visible as alive (SPEC §15 design rule) — the screenshot page.")

    rows = reader_.graveyard()
    if not rows:
        st.caption("Empty — nothing has died yet.")
        return

    causes = causes_present(rows)
    choice = st.selectbox("Cause of death", ["all", *causes], key="graveyard_cause")
    filtered = filter_by_cause(rows, None if choice == "all" else choice)

    st.caption(f"{len(filtered)} of {len(rows)} tribute(s)")
    for row in filtered:
        with st.container(border=True):
            st.markdown(f"**💀 {row['id']} — {row['name']}**")
            st.caption(f"{row['district']} · {row['family']} · cause: {cause_of_death(row)}")
            frontmatter = row.get("frontmatter") or {}
            death = frontmatter.get("death") or {}
            if death.get("date"):
                st.caption(f"Date: {death['date']}")
            if death.get("prosecutor_memo"):
                st.markdown(f"*Prosecutor memo:* {death['prosecutor_memo']}")


def main() -> None:
    st.set_page_config(page_title="Graveyard — Mission Control", page_icon="💀", layout="centered")
    render(reader())


if __name__ == "__main__":
    main()
