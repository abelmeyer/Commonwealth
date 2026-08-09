"""Arena leaderboard (SPEC §15): raw Sharpe NEXT TO deflated Sharpe.

Design rule this page exists to enforce: **a leaderboard that shows raw
Sharpe without the deflated number beside it is a defect, not a styling
choice** — that juxtaposition is the project's thesis (an unadjusted Sharpe
looks good on almost any strategy tested enough times; the point of the
whole Gamemaker gauntlet is the number that survives multiple-testing
correction). Every row therefore renders both, side by side, never one
without the other.

Also per SPEC §15: the **global trial counter** is prominent (it is the
denominator the deflation math runs on — RULES.md and CLAUDE.md both call it
sacred), and **dead tributes are visible** — this page does not filter by
status, so graveyard and cryo entries sit in the same list as victors,
badged rather than hidden.
"""
from __future__ import annotations

from typing import Any, Optional

import streamlit as st

from mission_control.data import MissionControlReader
from mission_control.pages._shared import reader, status_badge


def latest_verdict_by_tribute(verdicts: "list[dict]") -> "dict[str, dict]":
    """The most recent verdict per tribute id.

    ``MissionControlReader.verdicts()`` already orders by ``judged_at`` desc,
    so the first row seen per tribute id is the latest one — this just keeps
    that first occurrence, defensively re-sorting so callers passing
    unordered rows (e.g. a hand-built test fixture) still get the right one.
    """
    ordered = sorted(verdicts, key=lambda v: v.get("judged_at") or "", reverse=True)
    latest: "dict[str, dict]" = {}
    for verdict in ordered:
        latest.setdefault(verdict["tribute_id"], verdict)
    return latest


def raw_sharpe(verdict: Optional[dict]) -> Optional[float]:
    """Raw (undeflated) Sharpe, read from ``verdict.stats.raw_sharpe``.

    Not a schema column today — DSR/PBO/n_trials are, per
    ``supabase/migrations/20260803120000_system_of_record_v1.sql`` — so this
    reads the free-form ``stats`` jsonb the Gamemaker already logs plateau
    checks and regime slices into. Missing key -> ``None``, rendered as "—",
    never a fabricated number.
    """
    if verdict is None:
        return None
    return (verdict.get("stats") or {}).get("raw_sharpe")


def leaderboard_rows(tributes: "list[dict]", verdicts: "list[dict]") -> "list[dict]":
    """One row per tribute, joined to its latest verdict (or none yet).

    Sorted by deflated Sharpe (DSR) descending, undead-and-unjudged tributes
    (no verdict) last — a leaderboard orders by the number it exists to
    protect, not by recency.
    """
    latest = latest_verdict_by_tribute(verdicts)
    rows = []
    for tribute in tributes:
        verdict = latest.get(tribute["id"])
        rows.append({
            "id": tribute["id"],
            "name": tribute["name"],
            "status": tribute["status"],
            "district": tribute["district"],
            "family": tribute["family"],
            "dsr": verdict.get("dsr") if verdict else None,
            "pbo": verdict.get("pbo") if verdict else None,
            "raw_sharpe": raw_sharpe(verdict),
            "n_trials": verdict.get("n_trials") if verdict else None,
        })

    def _sort_key(row: dict) -> tuple:
        dsr = row["dsr"]
        return (0, -dsr) if dsr is not None else (1, 0)

    return sorted(rows, key=_sort_key)


def global_trial_count(trials: "list[dict]") -> int:
    """Size of the Supabase ``trials`` mirror — NOT the counter of record.

    MLflow remains THE trial counter (SPEC §3, CLAUDE.md); this is the
    queryable mirror so the leaderboard can show a number without a live
    MLflow round-trip per page load.
    """
    return len(trials)


def _format_metric(value: Any) -> str:
    return "—" if value is None else f"{value:.2f}" if isinstance(value, (int, float)) else str(value)


def render(reader_: MissionControlReader) -> None:
    st.subheader("Arena leaderboard")
    st.caption(
        "Raw Sharpe next to deflated Sharpe (DSR) — always both, never one alone. "
        "Dead tributes stay visible; they are not filtered off this page."
    )

    trial_count = global_trial_count(reader_.trials())
    st.metric("Global trial counter (MLflow mirror)", trial_count)
    st.caption("MLflow remains the trial counter of record (SPEC §3) — this mirrors it for display.")

    tributes = reader_.tributes()
    if not tributes:
        st.caption("No tributes registered yet.")
        return

    rows = leaderboard_rows(tributes, reader_.verdicts())
    for row in rows:
        with st.container(border=True):
            st.markdown(f"**{status_badge(row['status'])} {row['id']} — {row['name']}**")
            st.caption(f"{row['district']} · {row['family']} · {row['status']}")
            col_raw, col_dsr = st.columns(2)
            col_raw.metric("Raw Sharpe", _format_metric(row["raw_sharpe"]))
            col_dsr.metric("Deflated Sharpe (DSR)", _format_metric(row["dsr"]))
            st.caption(
                f"PBO {_format_metric(row['pbo'])} · "
                f"n_trials at judgment {row['n_trials'] if row['n_trials'] is not None else '—'}"
            )


def main() -> None:
    st.set_page_config(page_title="Arena Leaderboard — Mission Control", page_icon="🏟️", layout="centered")
    render(reader())


if __name__ == "__main__":
    main()
