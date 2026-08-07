"""Allocator/Report loop (SPEC §16 loop 5, §11, §12) — honest skeleton, not wired.

Deliver: allocations across victor pods (risk-parity baseline, Millennium-style
drawdown ladder), hourly reconciliation checks (internal position vs. exchange
position), and the morning report. None of that exists yet; this is a
placeholder for its schedule and dependency metadata only. Per the CLAUDE.md
hard safety invariants, when this loop is built it must never itself move
capital — "only the allocator + human approval move capital" refers to the
allocator's *decision* output feeding a human-gated execution path, not this
Prefect flow issuing orders directly.
"""
from __future__ import annotations

from .skeleton import LoopSkeleton

ALLOCATOR_LOOP = LoopSkeleton(
    name="allocator-report",
    spec_ref="SPEC §16 loop 5 (Allocator/Report loop), §11, §12",
    schedule="0 7 * * *",  # daily morning report; reconciliation itself runs hourly (SPEC §12)
    depends_on=("recorder-health", "nightly-qc", "warden-sweep"),
    not_implemented_reason=(
        "risk-parity allocation, the drawdown ladder, reconciliation, and the "
        "morning report are all Phase 5/7 work (SPEC §18) and do not exist yet"
    ),
)


def allocator_flow(*args, **kwargs):
    return ALLOCATOR_LOOP.run(*args, **kwargs)
