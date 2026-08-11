"""Pure Markdown renderers for the quarterly memo (SPEC §13, Track BC).

Same discipline as ``chronicle.render``: every function here takes the
*complete* sequence of records it is handed and renders all of it — nothing
in this module filters a row out because of its status. Every function also
handles the empty-sequence case explicitly and produces a valid, non-broken
section rather than an empty string or a crash, because the first quarter's
memo — with no regime history, no tilt proposals, no ledger entries, and
nothing frozen — is the ordinary case this module is tested against, not an
edge case to special-case later.

No side effects: every function returns a string. Nothing here opens a file
or calls a clock.
"""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from observatory.engine import RegimeReading
from observatory.memo_records import NEAR_TRIPPING_THRESHOLD, PredicateGauge, TiltProposal
from observatory.regime_records import RegimeRecord


def _fmt_float(value: float) -> str:
    if isinstance(value, float) and math.isnan(value):
        return "NaN"
    return f"{value:.6g}"


def _known_ts(reading) -> object:
    """When this reading became KNOWN, if it says.

    Read structurally rather than by type so this renderer takes either an
    ``observatory.regime_journal`` record (which carries ``known_ts``) or a
    bare ``RegimeReading`` handed straight from the engine (which does not).
    ``None`` renders as an explicit em dash, never as the ``as_of`` — a
    reading with no recorded knowledge time is not a reading known at the
    time it describes.
    """
    return getattr(reading, "known_ts", None)


def render_world_thesis_stub() -> str:
    """The SPEC §13 part-1/part-2 placeholder this track deliberately does not fill.

    SPEC §13 (per D-020) calls for a standing, human-authored world thesis
    stated as falsifiable claims with milestone verdicts carried forward
    memo to memo, plus a thesis-layer mapping built on top of it. Both are
    subjective, human-authored content — not something derivable from
    records — and this track ships with **no LLM anywhere**
    (docs/parallel-tracks.md Track BC), so fabricating either section here
    would be exactly the dishonesty this project's Chronicle/Bursar
    packages exist to prevent elsewhere. The section is present, titled,
    and explicit about why it is empty, rather than silently missing.
    """
    return (
        "## World thesis & falsification milestones\n\n"
        "_Not generated here. SPEC §13 (D-020) calls for a standing, "
        "human-authored macro thesis stated as falsifiable claims, with "
        "milestone verdicts (held / broken / pending) reviewed and carried "
        "forward every quarter — subjective content this track's generator "
        "does not fabricate (no LLM anywhere in this track, "
        "docs/parallel-tracks.md Track BC). Author it by hand and paste it "
        "in above the sections below._\n\n"
        "## Thesis-layer mapping\n\n"
        "_Depends on the world thesis above — fill in once one is authored "
        "(SPEC §13: every macro view and allocator tilt mapped to a "
        "supply-chain/thesis layer, sector/country risks and opportunities "
        "per layer, every claim backed by a chart from our own pipeline)._\n"
    )


def render_regime_history(readings: "Sequence[RegimeReading | RegimeRecord]") -> str:
    """Every regime reading handed in, with its full feature evidence.

    The summary table alone (as-of/label/confidence/explanation) already
    names the one feature that won; the per-reading evidence blocks below
    it show every feature the engine computed, winner or not — SPEC §13's
    "no black-box labels" applied to the memo, not only to
    ``RegimeReading`` itself.

    Readings read from ``observatory.regime_journal`` also carry ``known_ts``
    — when the system actually formed that belief, as against ``as of``, the
    period the belief is about. When present it gets its own column, because
    a label produced by a backfill months later is a different piece of
    evidence from one the system held at the time, and a memo that showed
    only ``as of`` would present them as the same thing.
    """
    lines = ["## Regime history (Observatory, SPEC §13)\n"]
    if not readings:
        lines.append(
            "_No regime readings on record yet — the Observatory has not "
            "been run against real data for this period, or none of its "
            "output has been logged here. `observatory.RegimeEngine.label` "
            "returns a full evidence trail with every call; there is "
            "simply nothing to show for a quarter with zero history, which "
            "is the expected state for the first memo._\n"
        )
        return "\n".join(lines) + "\n"

    show_known = any(_known_ts(r) is not None for r in readings)
    if show_known:
        lines.append(
            "`as of` is the period each reading is **about**; `known` is when "
            "the system actually formed that belief. A `known` far after its "
            "`as of` is a backfilled reading, not a call made at the time.\n"
        )
        lines.append("| as of | known | label | confidence | explanation |")
        lines.append("|---|---|---|---|---|")
        for r in readings:
            known = _known_ts(r)
            lines.append(
                f"| {r.as_of} | {known if known is not None else '—'} | {r.label} "
                f"| {r.confidence:.3f} | {r.explanation} |"
            )
    else:
        lines.append("| as of | label | confidence | explanation |")
        lines.append("|---|---|---|---|")
        for r in readings:
            lines.append(f"| {r.as_of} | {r.label} | {r.confidence:.3f} | {r.explanation} |")
    lines.append("")

    lines.append("### Full feature evidence per reading\n")
    lines.append(
        "Every feature computed for that reading, not only the one that "
        "won — a NaN means not enough history existed yet to compute that "
        "feature, never a silent zero (see `observatory.engine`).\n"
    )
    for r in readings:
        known = _known_ts(r)
        known_s = f", known {known}" if known is not None else ""
        lines.append(f"**{r.as_of} — {r.label}** (confidence {r.confidence:.3f}{known_s})\n")
        lines.append("| feature | value | threshold |")
        lines.append("|---|---|---|")
        for metric in sorted(r.features):
            value_s = _fmt_float(r.features[metric])
            threshold = r.thresholds.get(metric)
            threshold_s = "" if threshold is None else _fmt_float(threshold)
            lines.append(f"| {metric} | {value_s} | {threshold_s} |")
        lines.append("")

    return "\n".join(lines) + "\n"


def render_tilt_history(proposals: Sequence[TiltProposal]) -> str:
    """Every allocator/report tilt proposal on record — PROPOSALS ONLY.

    Regime tilts never apply automatically (SPEC §11; ``flows
    .allocator_flow``: "this loop proposes; it never applies"). Moving
    capital on any row here requires the allocator plus explicit human
    approval (CLAUDE.md: "only the allocator + human approval move
    capital") — this section is a monitoring artifact, not an order log.
    """
    lines = ["## Allocator tilt history — PROPOSALS ONLY (SPEC §11)\n"]
    lines.append(
        "Regime tilts never apply automatically. Every row below is what "
        "the allocator/report loop (`flows.allocator_flow`) proposed for "
        "that run; nothing here has moved capital.\n"
    )
    if not proposals:
        lines.append(
            "_No tilt proposals on record yet. By default nothing tilts —"
            " `allocator.RegimeTiltTable.neutral()` returns a 1.0 "
            "multiplier for every pod until an actual tilt table is "
            "pre-registered in RULES.md (SPEC §11)._\n"
        )
        return "\n".join(lines) + "\n"

    lines.append(
        "| as of | effective regime | candidate regime | rotated | "
        "preregistration ref | reason |"
    )
    lines.append("|---|---|---|---|---|---|")
    for p in proposals:
        reason = p.reason.replace("|", "\\|")
        lines.append(
            f"| {p.as_of} | {p.effective_regime or '—'} | "
            f"{p.candidate_regime or '—'} | {'yes' if p.rotated else 'no'} "
            f"| {p.preregistration_ref} | {reason} |"
        )
    lines.append("")

    lines.append("### Per-pod tilt weights by proposal\n")
    for p in proposals:
        weights = ", ".join(f"{pod}={w:.4f}" for pod, w in sorted(p.tilt_weights.items()))
        lines.append(f"- **{p.as_of}** ({p.effective_regime or 'no regime'}): {weights or '—'}")
    lines.append("")

    return "\n".join(lines) + "\n"


def render_spend(summary: Mapping) -> str:
    """The Ledger's spend, and the D-012 hardware decision gate's status.

    ``summary`` is exactly what ``bursar.report.mission_control_summary``
    returns — this function never parses a ledger file or aggregates a
    row itself, matching the memo's "read bursar/" reuse charter.
    """
    lines = ["## Spend — the Ledger (Bursar, D-012 hardware gate)\n"]
    rows = summary.get("rows") or []
    gate = summary.get("gate") or {}
    errors = summary.get("errors") or []

    if not rows:
        lines.append("_No ledger entries on record yet._\n")
    else:
        lines.append("| month | category | total (USD) | rows | estimate? |")
        lines.append("|---|---|---:|---:|---|")
        for row in sorted(rows, key=lambda r: (r["month"], r["category"])):
            lines.append(
                f"| {row['month']} | {row['category']} | {row['total_usd']} "
                f"| {row['row_count']} | {'yes' if row['has_estimate'] else 'no'} |"
            )
        lines.append("")

    lines.append(
        f"**D-012 hardware decision gate:** latest month "
        f"{gate.get('latest_month') or '—'}, LLM run-rate "
        f"${gate.get('monthly_run_rate_usd', '0')} vs "
        f"${gate.get('threshold_usd', '100')} threshold, "
        f"{gate.get('consecutive_months_over_threshold', 0)}/"
        f"{gate.get('consecutive_months_required', 3)} consecutive months "
        f"over — **{'TRIPPED' if gate.get('gate_tripped') else 'not tripped'}**.\n"
    )

    if errors:
        lines.append(
            f"\n**{len(errors)} malformed ledger row(s)** (reported, never "
            "silently dropped — see `bursar.parser`):\n"
        )
        lines.append("| file | line | reason |")
        lines.append("|---|---|---|")
        for e in errors:
            reason = str(e["reason"]).replace("|", "\\|")
            lines.append(f"| {e['source_file']} | {e['line_no']} | {reason} |")
        lines.append("")

    return "\n".join(lines) + "\n"


def render_cryo_predicates(
    gauges: Sequence[PredicateGauge], *, near_threshold: float = NEAR_TRIPPING_THRESHOLD
) -> str:
    """Every Cryochamber predicate gauge handed in, grouped by tribute.

    Nothing is filtered out for sitting far from tripping — "near tripping"
    is a sort order and a status label, not a selection criterion, so a
    predicate nobody expects to trip soon is still on the page (same
    never-silently-drop posture as ``chronicle.render``).
    """
    lines = ["## Cryochamber — predicates near tripping (SPEC §9, §15)\n"]
    if not gauges:
        lines.append(
            "_No Cryochamber predicates on record — either nothing is "
            "frozen, or no live readings snapshot has been gauged against "
            "the frozen tributes' predicates yet._\n"
        )
        return "\n".join(lines) + "\n"

    near = [g for g in gauges if g.proximity is not None and g.proximity >= near_threshold and not g.tripped]
    tripped = [g for g in gauges if g.tripped]
    n_tributes = len({g.tribute_id for g in gauges})
    lines.append(
        f"**{len(gauges)} predicate(s) tracked** across {n_tributes} frozen "
        f"tribute(s) — {len(tripped)} already satisfied, {len(near)} within "
        f"{near_threshold:.0%} of tripping. Revival requires EVERY "
        "predicate on a tribute to hold simultaneously (SPEC §7) — a "
        "single satisfied predicate below does not by itself revive that "
        "tribute.\n"
    )

    by_tribute: "dict[str, list[PredicateGauge]]" = {}
    for g in gauges:
        by_tribute.setdefault(g.tribute_id, []).append(g)

    for tribute_id in sorted(by_tribute):
        tribute_gauges = by_tribute[tribute_id]
        satisfied = sum(1 for g in tribute_gauges if g.tripped)
        lines.append(f"### {tribute_id} — {satisfied}/{len(tribute_gauges)} predicates satisfied\n")
        lines.append("| metric | op | threshold | current | proximity | status |")
        lines.append("|---|---|---|---|---|---|")
        ordered = sorted(tribute_gauges, key=lambda g: (g.proximity is None, -(g.proximity or 0.0)))
        for g in ordered:
            current_s = "—" if g.current is None else _fmt_float(g.current)
            if g.tripped:
                proximity_s, status = "1.00", "TRIPPED"
            elif g.proximity is None:
                proximity_s, status = "—", "no data"
            elif g.proximity >= near_threshold:
                proximity_s, status = f"{g.proximity:.2f}", "near tripping"
            else:
                proximity_s, status = f"{g.proximity:.2f}", "tracking"
            lines.append(
                f"| {g.metric} | {g.op} | {_fmt_float(g.threshold)} | {current_s} "
                f"| {proximity_s} | {status} |"
            )
        lines.append("")

    return "\n".join(lines) + "\n"
