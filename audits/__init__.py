"""Audits — the LLM-based review layer of the validation gauntlet (SPEC §8).

Currently implements only Gamemaker step 1, the gauntlet's front door: the
cheap-model checklist review over the ten checks SPEC §8 step 1 enumerates,
producing a typed :class:`~audits.checklist.ChecklistReport` rather than
prose. Steps 2-8 (purged CV, DSR, PBO, regime splits, sensitivity, the
Prosecutor, the locked holdout) live in :mod:`gamemaker` and elsewhere; this
package composes none of them and orchestrates no gauntlet run.

Every LLM call in this package is injected via
:class:`audits.llm_client.LlmClient` — this package never calls a live API
itself, never loads market data, never reads the locked holdout, and (per
CLAUDE.md) has zero write access to orders, allocations, or risk config.
"""
from audits.checklist import (
    CHECK_DESCRIPTIONS,
    CHECKS,
    CheckResult,
    CheckStatus,
    ChecklistReport,
    build_prompt,
    run_checklist,
)
from audits.llm_client import LlmClient

__all__ = [
    "CHECK_DESCRIPTIONS",
    "CHECKS",
    "CheckResult",
    "CheckStatus",
    "ChecklistReport",
    "LlmClient",
    "build_prompt",
    "run_checklist",
]
