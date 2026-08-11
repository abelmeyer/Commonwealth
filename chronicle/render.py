"""Pure Markdown renderers over :class:`chronicle.records.ChronicleEntry`.

Every function here takes the *complete* sequence of entries (or gates) it is
handed and iterates over all of them — none of these functions accepts a
status filter, and none contains a branch that can skip an entry or a gate
because of its outcome. That is the honesty property (see the package
docstring in ``chronicle/__init__.py``), and it is enforced by construction:
read this module and there is nowhere for a silent drop to hide. Selection of
*which* entries go to a given page (e.g. "graveyard + cryo only" for the kill
list) happens once, at the call site in :mod:`chronicle.generator`, by
building the input list — never inside a renderer.

The one renderer that selects is :func:`render_discrepancies`, and it selects
in the safe direction: it is an *extra* report of anomalies (a status that
needed normalizing, a status that disagrees with its own verdict), rendered in
addition to the pages that already show every entry. Nothing appears only
there, so nothing can be dropped by it — and it renders to the empty string
when there is nothing to report, which keeps a clean Chronicle byte-identical
to a pre-C7 one.

No side effects: every function returns a string. Nothing here opens a file.
"""
from __future__ import annotations

from typing import Optional, Sequence

from chronicle.frontmatter import build_frontmatter
from chronicle.records import CRYO, GRAVEYARD, ChronicleEntry, GateRecord, VerdictRecord

# SPEC §7 manifest status enum, in the order the log presents them —
# imported nowhere else in this module; this is display order only.
_STATUS_ORDER = ("victor", "bench", "judged", "in_arena", "draft", "cryo", "graveyard")


def _status_rank(status: Optional[str]) -> int:
    try:
        return _STATUS_ORDER.index(status)
    except ValueError:
        return len(_STATUS_ORDER)


def tribute_page_path(tribute_id: str) -> str:
    return f"tributes/{tribute_id}.md"


def render_gate_table(gates: Sequence[GateRecord]) -> str:
    """A Markdown table of every gate in ``gates``, PASS through FAIL alike."""
    if not gates:
        return "_No Gamemaker gates on record for this verdict._\n"
    lines = [
        "| step | gate | status | value | comparison |",
        "|---|---|---|---|---|",
    ]
    for g in gates:
        value = "" if g.value is None else f"{g.value:.4f}" if isinstance(g.value, float) else str(g.value)
        comparison = (g.comparison or "").replace("|", "\\|")
        lines.append(f"| {g.spec_step or ''} | {g.gate} | **{g.status}** | {value} | {comparison} |")
    return "\n".join(lines) + "\n"


def render_verdict_block(verdict: Optional[VerdictRecord]) -> str:
    """The full verdict section for a tribute page: status, holdout, every gate."""
    if verdict is None:
        return "_No Gamemaker verdict on record yet._\n"
    lines = [
        f"**Verdict status:** {verdict.status or 'UNKNOWN'}",
        f"**Disposition:** {verdict.disposition or 'not established'}",
        f"**N trials at judgment:** {verdict.n_trials if verdict.n_trials is not None else 'unknown'}",
        f"**Holdout:** {verdict.holdout or 'not run'}",
        "",
        render_gate_table(verdict.gates),
    ]
    if verdict.graduation_blocked_by:
        lines.append("**Still required for RULES §2 ALIVE:**")
        for item in verdict.graduation_blocked_by:
            lines.append(f"- {item}")
        lines.append("")
    return "\n".join(lines)


def render_tribute_page(entry: ChronicleEntry) -> str:
    """The per-tribute page: frontmatter, mechanism, death/cryo, full verdict."""
    t = entry.tribute
    fm_fields = {
        "id": t.id,
        "name": t.name,
        "district": t.district,
        "family": t.family,
        "author": t.author,
        "status": t.status,
        "trials_at_entry": t.trials_at_entry,
    }
    if t.status_was_normalized:
        # Only when they differ: a field that always repeated the status would
        # be noise, and this one is meant to be conspicuous.
        fm_fields["status_as_recorded"] = t.status_as_recorded
    if t.death is not None:
        fm_fields["death_cause"] = t.death.cause
        fm_fields["death_date"] = t.death.date
    if t.cryo is not None:
        fm_fields["cryo_frozen"] = t.cryo.frozen
        fm_fields["cryo_reasons"] = list(t.cryo.reasons)

    parts = [build_frontmatter(fm_fields), "\n"]
    parts.append(f"# {t.name or t.id}\n\n")
    parts.append(f"**Status:** {t.status or 'unknown'} · **District:** {t.district or '?'} "
                 f"· **Family:** {t.family or '?'} · **Trials at entry:** "
                 f"{t.trials_at_entry if t.trials_at_entry is not None else '?'}\n\n")

    if t.status_was_normalized or entry.status_disagreement:
        # On the tribute's own page as well as in the index: whoever opens this
        # page to read the cause of death is the person who most needs to know
        # the status it was filed under is not what the source said.
        parts.append("> **Source discrepancy.** ")
        if t.status_was_normalized:
            parts.append(
                f"Status as recorded was `{t.status_as_recorded!r}`, read as "
                f"`{t.status}` after case/whitespace normalization. "
            )
        if entry.status_disagreement:
            parts.append(f"{entry.status_disagreement}. ")
        parts.append("Reported here rather than corrected away (RULES §7).\n\n")

    parts.append("## Mechanism\n\n")
    parts.append((t.mechanism or "_No mechanism on record — SPEC §7 requires one at intake; "
                  "this record predates or bypassed that gate and should be flagged._") + "\n\n")

    if t.death is not None:
        parts.append("## Cause of death\n\n")
        parts.append(f"- **Cause:** {t.death.cause or 'unrecorded'}\n")
        parts.append(f"- **Date:** {t.death.date or 'unrecorded'}\n")
        if t.death.prosecutor_memo:
            parts.append(f"- **Prosecutor memo:** {t.death.prosecutor_memo}\n")
        parts.append("\n")

    if t.cryo is not None:
        parts.append("## Cryochamber\n\n")
        parts.append(f"- **Frozen:** {t.cryo.frozen or 'unrecorded'}\n")
        if t.cryo.reasons:
            parts.append(f"- **Reasons:** {', '.join(t.cryo.reasons)}\n")
        if t.cryo.revival_predicates:
            parts.append("- **Revival predicates:**\n")
            for pred in t.cryo.revival_predicates:
                parts.append(f"  - `{pred.get('metric')} {pred.get('op')} {pred.get('value')}`\n")
        parts.append("\n")

    parts.append("## Verdict\n\n")
    parts.append(render_verdict_block(entry.latest_verdict))

    if len(entry.verdicts) > 1:
        parts.append(f"\n_{len(entry.verdicts) - 1} earlier verdict(s) on record "
                      f"(re-entry per SPEC §9 — every judgment is kept, none overwritten)._\n")

    return "".join(parts)


def render_roster(entries: Sequence[ChronicleEntry]) -> str:
    """The full roster: every entry handed in, one row each, no exceptions.

    This is the page the honesty test reads: if an entry is missing here, it
    was dropped before reaching this function, which is exactly what this
    package's tests exist to catch.
    """
    lines = [
        "| id | name | status | district | family | trials at entry | verdict status |",
        "|---|---|---|---|---|---|---|",
    ]
    ordered = sorted(entries, key=lambda e: (_status_rank(e.tribute.status), e.tribute.id))
    for e in ordered:
        t = e.tribute
        v = e.latest_verdict
        v_status = v.status if v is not None else "—"
        lines.append(
            f"| [[{tribute_page_path(t.id)}\\|{t.id}]] | {t.name or ''} | {t.status or ''} "
            f"| {t.district or ''} | {t.family or ''} "
            f"| {t.trials_at_entry if t.trials_at_entry is not None else ''} | {v_status} |"
        )
    return "\n".join(lines) + "\n"


def render_kill_list(dead_and_frozen: Sequence[ChronicleEntry]) -> str:
    """The Graveyard + Cryochamber page: every entry it is handed, with cause.

    The caller selects which entries are "dead or frozen" (see
    :func:`chronicle.generator.select_kill_list`); this function does not
    filter by status itself — it renders every entry in the sequence,
    unconditionally, which is what makes "the caller forgot to include one"
    the only way a tribute could go missing, not "the renderer decided to
    drop it".
    """
    if not dead_and_frozen:
        return "_Nobody has died yet._\n"

    # Grouped by ``classification`` (status ∪ verdict disposition), not by the
    # raw status string: a death whose status is miscased, padded, or stale
    # against its own verdict lands in the right section instead of falling
    # through to "Other" (C7). The disagreement is still reported, below.
    graveyard = [e for e in dead_and_frozen if e.classification == GRAVEYARD]
    cryo = [e for e in dead_and_frozen if e.classification == CRYO]
    other = [e for e in dead_and_frozen if e.classification is None]

    lines = ["## Graveyard (permanent death, SPEC §9)\n"]
    if graveyard:
        lines.append("| id | name | cause | date | trials at entry |")
        lines.append("|---|---|---|---|---|")
        for e in sorted(graveyard, key=lambda e: e.tribute.id):
            t = e.tribute
            cause = t.death.cause if t.death else "unrecorded"
            date = t.death.date if t.death else "unrecorded"
            lines.append(
                f"| [[{tribute_page_path(t.id)}\\|{t.id}]] | {t.name or ''} | {cause} | {date} "
                f"| {t.trials_at_entry if t.trials_at_entry is not None else ''} |"
            )
    else:
        lines.append("_None yet._")
    lines.append("")

    lines.append("## Cryochamber (conditional death, SPEC §9)\n")
    if cryo:
        lines.append("| id | name | reasons | frozen | trials at entry |")
        lines.append("|---|---|---|---|---|")
        for e in sorted(cryo, key=lambda e: e.tribute.id):
            t = e.tribute
            reasons = ", ".join(t.cryo.reasons) if t.cryo and t.cryo.reasons else "unrecorded"
            frozen = t.cryo.frozen if t.cryo else "unrecorded"
            lines.append(
                f"| [[{tribute_page_path(t.id)}\\|{t.id}]] | {t.name or ''} | {reasons} | {frozen} "
                f"| {t.trials_at_entry if t.trials_at_entry is not None else ''} |"
            )
    else:
        lines.append("_None yet._")
    lines.append("")

    if other:
        # Defensive: a caller error passed a non-dead/frozen entry through.
        # Still rendered, never dropped — visible as a data-quality flag.
        lines.append("## Other (unexpected status in the kill list input)\n")
        lines.append("| id | name | status |")
        lines.append("|---|---|---|")
        for e in sorted(other, key=lambda e: e.tribute.id):
            lines.append(f"| {e.tribute.id} | {e.tribute.name or ''} | {e.tribute.status} |")
        lines.append("")

    lines.extend(_discrepancy_lines(dead_and_frozen))
    return "\n".join(lines)


def render_discrepancies(entries: Sequence[ChronicleEntry]) -> str:
    """Every source anomaly the Chronicle noticed while classifying ``entries``.

    Two kinds, both from ``docs/redteam-report.md`` §6:

    * a status that had to be normalized (miscased, padded) before it matched
      anything — storable only by a writer that bypassed the
      ``tributes.status`` CHECK constraint, so its presence is itself a finding;
    * a status that disagrees with its own verdict's disposition.

    Normalizing quietly would fix the omission and hide the cause. Printing the
    row *as recorded* next to what it was read as keeps both.
    """
    rows = [e for e in entries if e.tribute.status_was_normalized or e.status_disagreement]
    if not rows:
        return ""
    out = [
        "## Source discrepancies (RULES §7 — reported, not corrected away)\n",
        "| id | status as recorded | read as | note |",
        "|---|---|---|---|",
    ]
    for e in sorted(rows, key=lambda e: e.tribute.id):
        note = e.status_disagreement or "status normalized (case/whitespace) before classification"
        note = note.replace("|", "\\|")
        # Quoted with !r so invisible damage — padding, a newline — is visible
        # in the published table rather than being swallowed by Markdown.
        out.append(
            f"| {e.tribute.id} | `{e.tribute.status_as_recorded!r}` | {e.tribute.status or ''} "
            f"| {note} |"
        )
    out.append("")
    return "\n".join(out)


def _discrepancy_lines(entries: Sequence[ChronicleEntry]) -> "list[str]":
    """The discrepancy table as lines, or nothing at all when the data is clean.

    Nothing at all, deliberately: a clean Chronicle renders byte-identically to
    the way it did before C7, so this section appearing in a diff always means
    something real was found.
    """
    text = render_discrepancies(entries)
    return text.split("\n") if text else []


def render_sharpe_comparison(entries: Sequence[ChronicleEntry]) -> str:
    """Raw vs. deflated Sharpe, side by side, for every entry with a DSR gate.

    Includes graveyard and cryo entries exactly like victors — the point of
    showing the pair is to make the deflation's bite visible, which is most
    informative for the tributes it killed, not least.
    """
    rows = []
    for e in entries:
        v = e.latest_verdict
        if v is None:
            continue
        raw = v.raw_sharpe
        deflated = v.deflated_sharpe
        if raw is None and deflated is None:
            continue
        rows.append((e.tribute, raw, deflated, v))

    if not rows:
        return "_No tribute has a Deflated Sharpe Ratio gate on record yet._\n"

    lines = [
        "| id | name | status | raw Sharpe | deflated Sharpe (DSR) | N trials | gate status |",
        "|---|---|---|---|---|---|---|",
    ]
    for t, raw, deflated, v in sorted(rows, key=lambda r: r[0].id):
        raw_s = f"{raw:.4f}" if raw is not None else "—"
        defl_s = f"{deflated:.4f}" if deflated is not None else "—"
        dsr_gate = v.gate("dsr")
        gate_status = dsr_gate.status if dsr_gate else "—"
        lines.append(
            f"| [[{tribute_page_path(t.id)}\\|{t.id}]] | {t.name or ''} | {t.status or ''} "
            f"| {raw_s} | {defl_s} | {v.n_trials if v.n_trials is not None else ''} | {gate_status} |"
        )
    return "\n".join(lines) + "\n"


def render_trial_counter(n_trials_global: int) -> str:
    """The global trial counter (SPEC §2, §8 step 3), quoted as a single fact.

    ``n_trials_global`` is supplied by the caller from the MLflow trial count
    (owned by ``cornucopia.trials``, outside this package's charter) — this
    function never computes it, only reports it, so the number this page
    shows is always the same one the Gamemakers used to set the DSR bar.
    """
    return (
        f"**Global trial counter: {n_trials_global}** — the MLflow-tracked count of every "
        "Arena run, sweep cell, and revived tribute (SPEC §2, §3). Every Deflated Sharpe Ratio "
        "on this log was computed against this count (or the count at the time of its own "
        "judgment), so the bar for victory rises with everything ever tried.\n"
    )


def render_index(entries: Sequence[ChronicleEntry], n_trials_global: int) -> str:
    """The top-level research-log page: counter, kill list link, full roster.

    The death counts are ``classification`` counts, not raw-status counts, so
    the headline number on the front page is the same number the kill list
    lists. Before C7 the two could disagree — the index counted
    ``status == "graveyard"`` while a death could be established by the verdict
    — and a front page understating the graveyard is the specific lie RULES §7
    forbids.
    """
    n_graveyard = sum(1 for e in entries if e.classification == GRAVEYARD)
    n_cryo = sum(1 for e in entries if e.classification == CRYO)
    n_victor = sum(1 for e in entries if e.tribute.status == "victor")
    n_discrepancies = sum(
        1 for e in entries if e.tribute.status_was_normalized or e.status_disagreement
    )

    fm = build_frontmatter({
        "type": "chronicle-index",
        "n_tributes": len(entries),
        "n_graveyard": n_graveyard,
        "n_cryo": n_cryo,
        "n_victor": n_victor,
        "n_trials_global": n_trials_global,
        # Dataview-queryable, and always emitted: "0" is a checked zero, and a
        # field that only appeared when something was wrong would be a field
        # nobody could query for "is this log clean?".
        "n_source_discrepancies": n_discrepancies,
    })

    parts = [fm, "\n# The Chronicle — research log\n\n"]
    parts.append(
        "Per RULES §7: every judged tribute is reported — alive, cryo, or dead — with its "
        "trial count. Nothing here is deleted, re-run to a better seed, or quietly "
        "re-parameterized.\n\n"
    )
    parts.append(render_trial_counter(n_trials_global))
    parts.append(f"\n**{len(entries)} tributes on record** — {n_victor} victor, {n_cryo} "
                 f"cryo, {n_graveyard} graveyard.\n\n")
    parts.append("See [[kill_list.md|the kill list]] for causes of death and "
                  "[[sharpe_comparison.md|raw vs. deflated Sharpe]] for every judged tribute.\n\n")
    parts.append("## Full roster\n\n")
    parts.append(render_roster(entries))
    discrepancies = render_discrepancies(entries)
    if discrepancies:
        parts.append("\n" + discrepancies)
    return "".join(parts)
