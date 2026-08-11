"""Assemble the quarterly top-down memo into one Markdown document (SPEC §13).

Mirrors ``chronicle.generator``'s split: :func:`generate_memo` is pure (every
input is already-fetched/computed data; no I/O, no clock read, no LLM call —
docs/parallel-tracks.md Track BC: "No LLM anywhere in this track") and
:func:`write_memo` is the thin filesystem wrapper around it. Frontmatter is
built with ``chronicle.frontmatter.build_frontmatter`` (Dataview-valid YAML,
CLAUDE.md item 6) rather than reimplemented here. Spend data is read via
``bursar.report.mission_control_summary``, re-exported below as
:func:`spend_from_ledger`, so a caller never has to import ``bursar``
directly to assemble one memo.
"""
from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd

from bursar.report import mission_control_summary as spend_from_ledger
from chronicle.frontmatter import build_frontmatter

from observatory.engine import RegimeReading
from observatory.memo_records import NEAR_TRIPPING_THRESHOLD, PredicateGauge, TiltProposal
from observatory.regime_records import RegimeRecord
from observatory.memo_render import (
    render_cryo_predicates,
    render_regime_history,
    render_spend,
    render_tilt_history,
    render_world_thesis_stub,
)

__all__ = ["quarter_label", "generate_memo", "write_memo", "spend_from_ledger"]


def quarter_label(ts: pd.Timestamp) -> str:
    """A ``"2026-Q3"``-style label, purely derived from ``ts``.

    Never reads the wall clock: the quarter is a deterministic function of
    the memo's caller-supplied ``generated_at``, not a second input that
    could disagree with it.
    """
    return f"{ts.year}-Q{(ts.month - 1) // 3 + 1}"


def generate_memo(
    *,
    generated_at: pd.Timestamp,
    spend_summary: Mapping,
    regime_history: "Sequence[RegimeReading | RegimeRecord]" = (),
    tilt_history: Sequence[TiltProposal] = (),
    cryo_gauges: Sequence[PredicateGauge] = (),
    near_tripping_threshold: float = NEAR_TRIPPING_THRESHOLD,
) -> str:
    """Render the quarterly top-down memo (SPEC §13) as one Markdown string.

    Pure: every sequence defaults to empty, and every section renders a
    valid, non-broken block at that default — a memo with zero regime
    history, zero tilt proposals, zero ledger rows, and nothing frozen is
    the ordinary first-quarter case this function is tested against, not
    an edge case handled separately. ``spend_summary`` is required (not
    defaulted) because its shape comes from
    ``bursar.report.mission_control_summary``, which already handles an
    empty or missing ledger directory honestly (see its own tests) — this
    function does not invent a second, hand-rolled "empty spend" default
    that could drift from bursar's.

    ``regime_history`` is normally
    ``observatory.regime_journal.RegimeJournal(...).records(start=..., end=...)``
    — the persisted, append-only series. Those records also carry
    ``known_ts``, which the renderer shows as its own column; a bare
    ``RegimeReading`` handed straight from the engine still renders, without
    it. An empty sequence renders as "no history yet", never as a regime.
    """
    if generated_at.tzinfo is None:
        raise ValueError("generated_at must be tz-aware (UTC)")

    quarter = quarter_label(generated_at)
    tripped_gauges = [g for g in cryo_gauges if g.tripped]
    near_gauges = [
        g for g in cryo_gauges
        if g.proximity is not None and g.proximity >= near_tripping_threshold and not g.tripped
    ]
    rotations = [t for t in tilt_history if t.rotated]
    gate = dict(spend_summary.get("gate") or {})

    frontmatter = build_frontmatter(
        {
            "type": "observatory-memo",
            "quarter": quarter,
            "generated_at": generated_at.isoformat(),
            "n_regime_readings": len(regime_history),
            "current_regime": regime_history[-1].label if regime_history else None,
            "n_tilt_proposals": len(tilt_history),
            "n_tilt_rotations": len(rotations),
            "n_cryo_predicates_tracked": len(cryo_gauges),
            "n_cryo_tripped": len(tripped_gauges),
            "n_cryo_near_tripping": len(near_gauges),
            "spend_latest_month": gate.get("latest_month"),
            "spend_monthly_run_rate_usd": gate.get("monthly_run_rate_usd"),
            "hardware_gate_tripped": bool(gate.get("gate_tripped", False)),
            "n_ledger_parse_errors": len(spend_summary.get("errors") or []),
        }
    )

    parts = [
        frontmatter,
        "\n",
        f"# Quarterly top-down memo — {quarter}\n\n",
        (
            f"_Generated {generated_at.isoformat()} by "
            "`observatory.memo_generator` — deterministic, no LLM anywhere "
            "in this track (CLAUDE.md, docs/parallel-tracks.md Track BC). "
            "Every section below is assembled from records; nothing is "
            "drafted or summarized by a model._\n\n"
        ),
        render_world_thesis_stub(),
        "\n",
        render_regime_history(regime_history),
        "\n",
        render_tilt_history(tilt_history),
        "\n",
        render_spend(spend_summary),
        "\n",
        render_cryo_predicates(cryo_gauges, near_threshold=near_tripping_threshold),
    ]
    return "".join(parts)


def write_memo(path: "str | Path", **kwargs) -> Path:
    """Render and write the memo to ``path``. Thin I/O wrapper — see :func:`generate_memo`."""
    text = generate_memo(**kwargs)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target
