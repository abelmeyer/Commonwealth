"""Hypothesis -> DRAFT tribute manifest (SPEC §10, §7).

The whole pipeline: rate-limit gate, grammar validation, an injected LLM
drafts the mechanism paragraph, family/district assignment, assembly against
the SPEC §7 schema, and a final pass through ``tools.lint_manifests`` — the
same shared, reviewed linter ``intake.manifest`` runs (D-056/D-057) — before
anything touches disk.

**A Mentor drafts; it never registers.** This module:

* never imports ``cornucopia.trials`` (the MLflow trial counter) or anything
  under ``cornucopia`` at all — ``trials_at_entry`` is a snapshot the caller
  already has and passes in, not something this package reads or increments;
* never imports ``intake.registrar`` or constructs a Supabase client —
  ``status`` is hardcoded to ``"draft"`` and nothing here can write any
  other status;
* writes a plain markdown file and returns. What happens to that file next
  (an ``intake.manifest.load_and_validate`` call, a human review, nothing)
  is entirely the caller's decision.

``tests/mentors/test_no_registration.py`` proves the import claims above by
static source scan, the same technique
``tests/mission_control/test_readonly_guard.py`` uses to prove Mission
Control never gains a write path.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Mapping

import yaml

from tools.lint_manifests import validate_manifest

from mentors.errors import GrammarRejected, ManifestRejected
from mentors.grammar import Hypothesis, assign_family_district, validate_hypothesis
from mentors.llm import LlmClient, mechanism_prompt, parse_mechanism_response
from mentors.ratelimit import RateLimiter

HOLDOUT_PERIOD = "LOCKED"  # RULES.md §1: never referenced before final judgment
DRAFT_STATUS = "draft"


@dataclass(frozen=True)
class DraftResult:
    """A manifest that was actually written, and what went into it."""

    tribute_id: str
    manifest_path: Path
    frontmatter: "Dict[str, Any]"
    prompt: str
    llm_response: str


def _author_tag(model_name: str) -> str:
    if not model_name or not model_name.strip():
        raise ValueError("model_name must be a non-empty string (SPEC §7 author: mentor:<model>)")
    return f"mentor:{model_name.strip()}"


def build_frontmatter(
    hypothesis: Hypothesis,
    *,
    tribute_id: str,
    mechanism: str,
    model_name: str,
    trials_at_entry: int,
    created: date,
) -> "Dict[str, Any]":
    """Assemble the SPEC §7 frontmatter dict for ``hypothesis``.

    Pure data assembly — does not validate. :func:`draft_tribute` always
    runs the result through ``tools.lint_manifests.validate_manifest``
    before it is written; this function exists separately so a test can
    inspect the assembled dict without going through the LLM or the rate
    limiter.
    """
    family, district = assign_family_district(hypothesis)
    return {
        "id": tribute_id,
        "name": hypothesis.name,
        "district": district,
        "family": family,
        "author": _author_tag(model_name),
        "status": DRAFT_STATUS,
        "created": created.isoformat(),
        "mechanism": mechanism,
        "predicted_sign": hypothesis.predicted_sign,
        "horizon": hypothesis.horizon,
        "universe": hypothesis.universe,
        "entry_rules": hypothesis.entry_rules,
        "exit_rules": hypothesis.exit_rules,
        "sizing": hypothesis.sizing_scheme,
        "kill_criteria": list(hypothesis.kill_criteria),
        "holdout_period": HOLDOUT_PERIOD,
        "trials_at_entry": trials_at_entry,
        "capacity_estimate_usd": None,
    }


def render_manifest(frontmatter: Mapping[str, Any], *, notes: str = "") -> str:
    """SPEC §7 markdown: YAML frontmatter block, then free-form notes."""
    block = yaml.safe_dump(dict(frontmatter), default_flow_style=False, sort_keys=False)
    body = notes.strip() or "(Drafted by a Mentor; awaiting intake review.)"
    return f"---\n{block}---\n\n{body}\n"


def draft_tribute(
    hypothesis: Hypothesis,
    *,
    llm_client: LlmClient,
    rate_limiter: RateLimiter,
    model_name: str,
    tribute_id: str,
    trials_at_entry: int,
    output_dir: "str | Path",
    created: date,
    now: datetime,
) -> DraftResult:
    """Turn ``hypothesis`` into a DRAFT tribute manifest file.

    Order matters and is deliberate:

    1. **Rate limit first.** ``rate_limiter.record(now)`` runs before the
       grammar check, the LLM call, or any file I/O — a submission counts
       against the weekly cap the moment it is attempted, so a caller
       cannot dodge the limit by sending malformed hypotheses that fail
       before reaching the counter.
    2. **Grammar next.** A hypothesis outside the controlled vocabulary is
       rejected before an LLM is ever called — no wasted call, no drafted
       mechanism for a hypothesis whose family/district cannot even be
       assigned.
    3. **LLM drafts the mechanism.** The only place this function reaches
       outside itself, and only through the injected ``llm_client``.
    4. **Assemble, then re-validate against the real schema** via
       ``tools.lint_manifests`` — the same gate ``intake`` applies. A
       mechanism that is present but too short, or any other schema
       violation, is caught here and nothing is written.
    5. **Write.** Only reached if every prior step succeeded.

    ``trials_at_entry`` and ``tribute_id`` are caller-supplied: this
    function does not mint tribute IDs or read the trial counter (see the
    module docstring) — that is infrastructure a Mentor has no access to.
    """
    rate_limiter.record(now)

    grammar_errors = validate_hypothesis(hypothesis)
    if grammar_errors:
        raise GrammarRejected(grammar_errors)

    prompt = mechanism_prompt(hypothesis)
    response = llm_client.complete(prompt, system="")
    mechanism = parse_mechanism_response(response)

    frontmatter = build_frontmatter(
        hypothesis,
        tribute_id=tribute_id,
        mechanism=mechanism,
        model_name=model_name,
        trials_at_entry=trials_at_entry,
        created=created,
    )

    lint_errors = validate_manifest(frontmatter)
    if lint_errors:
        raise ManifestRejected(lint_errors)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / f"{tribute_id}.md"
    manifest_path.write_text(render_manifest(frontmatter), encoding="utf-8")

    return DraftResult(
        tribute_id=tribute_id,
        manifest_path=manifest_path,
        frontmatter=frontmatter,
        prompt=prompt,
        llm_response=response,
    )
