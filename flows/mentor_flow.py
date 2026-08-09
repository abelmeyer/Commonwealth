"""Mentor loop (SPEC §16 loop 3, §10) — honest skeleton, not wired.

Deliver: draw structured candidates from the hypothesis grammar (signal
family × universe × horizon × conditioning variable × sizing scheme), an LLM
drafts the mechanism paragraph and manifest, auto-registers as an MLflow
trial, rate-limited (max K submissions/week — prevents grammar-mining), zero
capital access (SPEC §10). None of that exists yet; this is a placeholder for
its schedule and dependency metadata only.
"""
from __future__ import annotations

from .skeleton import LoopSkeleton

MENTOR_LOOP = LoopSkeleton(
    name="mentor-hypothesis-generation",
    spec_ref="SPEC §16 loop 3 (Mentor loop), §10 (The Mentors)",
    schedule="0 6 * * 1",  # weekly, Monday 06:00 — rate limit is "max K submissions/week"
    depends_on=("nightly-qc",),  # drafts against current Cornucopia state
    not_implemented_reason=(
        "hypothesis grammar, LLM mechanism drafting, MLflow trial registration, "
        "and the weekly rate limit are all Phase 6 work (SPEC §18) and do not exist yet"
    ),
)


def mentor_flow(*args, **kwargs):
    return MENTOR_LOOP.run(*args, **kwargs)
