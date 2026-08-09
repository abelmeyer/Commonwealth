"""The SPEC §10 hypothesis grammar: signal family x universe x horizon x
conditioning variable x sizing scheme.

Mentors draw *structured* candidates from this grammar — every axis is a
controlled vocabulary, not free text, so "family/district assignment" is a
pure lookup rather than an inference the LLM could be trusted (or blamed)
for getting wrong. ``signal_family`` is drawn directly from the SPEC §7
manifest ``family`` enum (imported from ``tools.lint_manifests``, never
redefined here) and ``universe`` is drawn from a table that also fixes the
manifest ``district`` — so a hypothesis that validates has already answered
both of the SPEC §7 frontmatter fields the grammar is responsible for.

Nothing in this module calls an LLM or touches disk; it is pure validation
over plain data.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from tools.lint_manifests import DISTRICTS, FAMILIES, PREDICTED_SIGNS

# universe -> district. The one place a hypothesis's asset-class plugin
# (SPEC §4) is decided. An unlisted universe is a grammar violation, not a
# best-effort guess — a district determines which factor model and cost
# model apply downstream, so silently defaulting one would be worse than
# rejecting the hypothesis outright.
UNIVERSE_DISTRICTS: Mapping[str, str] = {
    "top20_perps": "D1",
    "top100_perps": "D1",
    "majors_perps": "D1",
    "us_equities_liquid": "D2",
    "us_equities_smallcap": "D2",
    "sp500_constituents": "D2",
    "situational_awareness_13f_names": "D2",
    "kalshi_events": "D3",
    "polymarket_events": "D3",
    "fed_funds_rate_events": "D3",
}

assert set(UNIVERSE_DISTRICTS.values()) <= set(DISTRICTS), "universe table references an unknown district"

# Sizing schemes a Mentor may propose. Free-text sizing rationale belongs in
# the mechanism paragraph, not the grammar; this axis is the scheme name
# SPEC §7's ``sizing`` field expects (e.g. "vol_target_10pct").
SIZING_SCHEMES = frozenset(
    {
        "vol_target_10pct",
        "vol_target_5pct",
        "fixed_fractional_kelly",
        "equal_weight",
    }
)

_HORIZON_PATTERN = re.compile(r"^[1-9][0-9]*(m|h|d|w)$")
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class Hypothesis:
    """One structured candidate drawn from the grammar.

    ``kill_criteria`` and the entry/exit rules are supplied by the caller
    (drawn from the RULES §4 slate or a Mentor prompt) — the grammar
    constrains the axes SPEC §10 names, it does not invent risk controls.
    """

    name: str
    signal_family: str
    universe: str
    horizon: str
    conditioning_variable: str
    sizing_scheme: str
    predicted_sign: str
    entry_rules: str
    exit_rules: str
    kill_criteria: Sequence[Mapping[str, Any]] = field(default_factory=tuple)


def validate_hypothesis(hypothesis: Hypothesis) -> "list[str]":
    """Every grammar violation, empty if ``hypothesis`` is well-formed.

    Mirrors ``tools.lint_manifests.validate_manifest``'s shape (collect
    everything, never raise directly) so callers can choose how loudly to
    fail; :func:`assign_family_district` and the draft pipeline both raise
    on a non-empty result rather than guessing at a partial hypothesis.
    """
    errors: "list[str]" = []

    if not isinstance(hypothesis.name, str) or not _NAME_PATTERN.match(hypothesis.name):
        errors.append(
            f"name={hypothesis.name!r} must be lower_snake_case starting with a letter"
        )
    if hypothesis.signal_family not in FAMILIES:
        errors.append(f"signal_family={hypothesis.signal_family!r} not one of {sorted(FAMILIES)}")
    if hypothesis.universe not in UNIVERSE_DISTRICTS:
        errors.append(f"universe={hypothesis.universe!r} not one of {sorted(UNIVERSE_DISTRICTS)}")
    if not isinstance(hypothesis.horizon, str) or not _HORIZON_PATTERN.match(hypothesis.horizon):
        errors.append(f"horizon={hypothesis.horizon!r} must match <int><m|h|d|w>, e.g. '8h'")
    if (
        not isinstance(hypothesis.conditioning_variable, str)
        or not hypothesis.conditioning_variable.strip()
    ):
        errors.append("conditioning_variable must be a non-empty string")
    if hypothesis.sizing_scheme not in SIZING_SCHEMES:
        errors.append(f"sizing_scheme={hypothesis.sizing_scheme!r} not one of {sorted(SIZING_SCHEMES)}")
    if hypothesis.predicted_sign not in PREDICTED_SIGNS:
        errors.append(f"predicted_sign={hypothesis.predicted_sign!r} not one of {sorted(PREDICTED_SIGNS)}")
    if not isinstance(hypothesis.entry_rules, str) or not hypothesis.entry_rules.strip():
        errors.append("entry_rules must be a non-empty string")
    if not isinstance(hypothesis.exit_rules, str) or not hypothesis.exit_rules.strip():
        errors.append("exit_rules must be a non-empty string")
    if not hypothesis.kill_criteria:
        errors.append("kill_criteria must be a non-empty, pre-committed list (CLAUDE.md/SPEC §7)")

    return errors


def assign_family_district(hypothesis: Hypothesis) -> "tuple[str, str]":
    """The manifest ``(family, district)`` pair for ``hypothesis``.

    Deterministic lookup only — never called before :func:`validate_hypothesis`
    has returned no errors, and re-checks its two preconditions anyway so a
    hand-built ``Hypothesis`` that skipped validation cannot reach an
    assignment for an unknown axis (same "two independent checks" pattern as
    ``intake.registrar._row_from_validated``).
    """
    if hypothesis.signal_family not in FAMILIES:
        raise ValueError(f"signal_family={hypothesis.signal_family!r} not one of {sorted(FAMILIES)}")
    if hypothesis.universe not in UNIVERSE_DISTRICTS:
        raise ValueError(f"universe={hypothesis.universe!r} not one of {sorted(UNIVERSE_DISTRICTS)}")
    return hypothesis.signal_family, UNIVERSE_DISTRICTS[hypothesis.universe]
