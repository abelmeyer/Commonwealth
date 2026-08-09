"""Tribute detail (SPEC §15): manifest, verdict, gate table, prosecution & defense.

The manifest fields (mechanism, predicted_sign, kill_criteria, ...) mirror
the git manifest per SPEC §7; ``tributes.frontmatter`` carries the full
parsed YAML losslessly, so anything not promoted to its own column (cryo
predicates, death cause) is still readable from there.

The **gate table** walks the SPEC §8 gauntlet in order (LLM audit -> purged
CV -> DSR -> PBO -> regime splits -> sensitivity -> Prosecutor -> holdout).
Per-gate detail is read from ``verdicts.stats.gates`` (a Gamemaker-authored
jsonb map) when present; DSR and PBO fall back to the verdict's own typed
columns even if the ``gates`` map hasn't been populated, since those two are
never lost. A gate this page cannot find data for renders "—", never a
fabricated PASS.
"""
from __future__ import annotations

from typing import Any, Optional

import streamlit as st

from mission_control.data import MissionControlReader
from mission_control.pages._shared import reader, status_badge

# SPEC §8, run in this order; keys match what the Gamemaker is expected to
# log under verdicts.stats.gates (a Gamemaker convention, not a DB contract).
GATES = (
    ("llm_audit", "LLM audit checklist"),
    ("purged_cv", "Purged K-fold CV with embargo"),
    ("dsr", "Deflated Sharpe Ratio"),
    ("pbo", "Probability of Backtest Overfitting"),
    ("regime_splits", "Regime splits"),
    ("sensitivity", "Sensitivity surface (plateau)"),
    ("prosecutor", "The Prosecutor"),
    ("holdout", "Final holdout"),
)


def latest_verdict(verdicts: "list[dict]") -> Optional[dict]:
    ordered = sorted(verdicts, key=lambda v: v.get("judged_at") or "", reverse=True)
    return ordered[0] if ordered else None


def gate_rows(verdict: Optional[dict]) -> "list[dict]":
    """One row per SPEC §8 gate, defensive against a missing/partial ``stats.gates``."""
    gates_map = (verdict.get("stats") or {}).get("gates") or {} if verdict else {}
    rows = []
    for key, label in GATES:
        entry = gates_map.get(key) or {}
        result = entry.get("result")
        detail = entry.get("detail")
        if result is None and verdict is not None:
            if key == "dsr" and verdict.get("dsr") is not None:
                result, detail = None, f"DSR = {verdict['dsr']}"
            elif key == "pbo" and verdict.get("pbo") is not None:
                result, detail = None, f"PBO = {verdict['pbo']}"
        rows.append({"gate": label, "result": result or "—", "detail": detail or "—"})
    return rows


def prosecution_and_defense(verdict: Optional[dict]) -> "dict[str, Optional[str]]":
    """Prosecutor memo is a typed column; the defense answer (SPEC §8.7:
    "the tribute's author must answer in writing") lives alongside it in
    ``stats.defense_memo`` until it earns its own column."""
    if verdict is None:
        return {"prosecutor_memo": None, "defense_memo": None}
    return {
        "prosecutor_memo": verdict.get("prosecutor_memo"),
        "defense_memo": (verdict.get("stats") or {}).get("defense_memo"),
    }


def render(reader_: MissionControlReader, tribute_id: str) -> None:
    tribute = reader_.tribute(tribute_id)
    if tribute is None:
        st.warning(f"No tribute with id {tribute_id!r}.")
        return

    st.subheader(f"{status_badge(tribute['status'])} {tribute['id']} — {tribute['name']}")
    st.caption(f"{tribute['district']} · {tribute['family']} · {tribute['status']} · author {tribute.get('author', '—')}")

    st.markdown("**Manifest**")
    st.markdown(f"*Mechanism:* {tribute.get('mechanism', '—')}")
    col_a, col_b, col_c = st.columns(3)
    col_a.metric("Predicted sign", tribute.get("predicted_sign") or "—")
    col_b.metric("Horizon", tribute.get("horizon") or "—")
    col_c.metric("Trials at entry", tribute.get("trials_at_entry") if tribute.get("trials_at_entry") is not None else "—")
    st.caption(f"Universe: {tribute.get('universe') or '—'} · Sizing: {tribute.get('sizing') or '—'}")
    if tribute.get("kill_criteria"):
        st.markdown("*Kill criteria (pre-committed at entry):*")
        st.json(tribute["kill_criteria"])

    verdict = latest_verdict(reader_.verdicts(tribute_id=tribute_id))
    st.markdown("**Verdict**")
    if verdict is None:
        st.caption("Not yet judged.")
    else:
        col_dsr, col_pbo, col_n = st.columns(3)
        col_dsr.metric("DSR", verdict.get("dsr") if verdict.get("dsr") is not None else "—")
        col_pbo.metric("PBO", verdict.get("pbo") if verdict.get("pbo") is not None else "—")
        col_n.metric("n_trials", verdict["n_trials"])
        st.caption(f"Outcome: {verdict['outcome']} · judged {verdict.get('judged_at', '—')}")

    st.markdown("**Gate table (SPEC §8 gauntlet, in order)**")
    for row in gate_rows(verdict):
        with st.container(border=True):
            st.markdown(f"**{row['gate']}** — {row['result']}")
            st.caption(row["detail"])

    st.markdown("**Prosecution and defense**")
    memos = prosecution_and_defense(verdict)
    st.markdown(f"*Prosecutor:* {memos['prosecutor_memo'] or '—'}")
    st.markdown(f"*Defense:* {memos['defense_memo'] or '—'}")


def main() -> None:
    st.set_page_config(page_title="Tribute Detail — Mission Control", page_icon="📜", layout="centered")
    reader_ = reader()
    ids = [t["id"] for t in reader_.tributes()]
    tribute_id = st.selectbox("Tribute", ids) if ids else st.text_input("Tribute id")
    if tribute_id:
        render(reader_, tribute_id)
    else:
        st.caption("No tributes registered yet.")


if __name__ == "__main__":
    main()
