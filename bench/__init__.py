"""The Bench — demoted victors shadow-trading on paper against live data.

SPEC §9: "victors breaching drawdown rules or demoted by regime tilt go to the
Bench, where they **shadow-trade on paper against live data continuously**
(free out-of-sample evidence). Re-promotion requires benched shadow
performance, not stale backtests." SPEC §9 v1.4 (D-098) adds the two exits that
stop the Bench being a retirement home: ``bench -> cryo`` when the failure is
conditional, ``bench -> graveyard`` with cause ``shadow_refuted`` when the
shadow record refutes the edge.

Five modules, one direction of flow::

    arena.engine.Strategy  ──►  bench.shadow.ShadowRunner
                                      │  every order through village.gate,
                                      │  filled by execution.paper
                                      ▼
                                bench.records.ShadowDay   (one per UTC day)
                                      │
                                      ▼
                                bench.journal.ShadowJournal
                                      │  append-only, hash-chained
                                      ▼
                                bench.performance.ShadowPerformance
                                      │  shadow days ONLY — no backtests
                                      ▼
                                bench.exit.review_bench  ──►  ExitProposal
                                      │
                                      ▼  bench.report.render_review
                                  a human decides

## The three claims this package makes, and where each is enforced

1. **The strategy is the shared one, and every order meets the real gate.**
   :mod:`bench.shadow` drives an ``arena.engine.Strategy`` — the same callable
   the Arena scored — and submits through ``execution.paper``, which puts the
   pre-trade gate before the book, always. There is no ungated path here
   because there is none there. ``tests/bench/test_gate_first.py``.

2. **The evidence is shadow performance, never a backtest.**
   :mod:`bench.performance` and :mod:`bench.exit` import no Arena module, no
   sweep, no Gamemaker statistic — there is no path along which a backtested
   number could reach a re-promotion or an exit argument.
   ``tests/bench/test_evidence_is_shadow_only.py``.

3. **The package proposes; the operator disposes.** Nothing here transitions a
   tribute, writes a manifest, or moves capital — exactly like the allocator,
   which computes weights and never places an order. Every exit carries
   ``requires_human_decision=True``, which cannot be constructed False.
   ``tests/bench/test_no_capital_access.py``.

## What this package deliberately does not do

* It does not schedule itself. There is no loop, no Prefect flow, no cron. A
  caller feeds it events and calls :meth:`~bench.shadow.ShadowRunner.finalize`
  when a day is genuinely over — the same shape as ``lifecycle.warden``, which
  is the pure function at the centre of a nightly job and not the job.
* It does not decide *when* a victor is benched. That is the allocator's
  drawdown ladder (``allocator.ladder``, RULES §6) and the lifecycle state
  machine; this package starts once a tribute is already on the Bench.
* It ships **no default exit policy**. D-098 is explicit that thresholds
  calibrated on zero shadow-trading data would be invention; every threshold is
  supplied by an operator, with their name and the date attached.
"""
from __future__ import annotations

from bench.clock import EventClock, utc_date
from bench.errors import (
    BenchConfigurationError,
    BenchError,
    DuplicateShadowDay,
    ExitPolicyError,
    ExitProposalError,
    OutOfOrderShadowDay,
    ShadowJournalError,
    ShadowLookaheadError,
    ShadowPerformanceError,
    ShadowRecordError,
)
from bench.exit import (
    BENCH,
    RECOMMEND_CONTINUE,
    RECOMMEND_EXIT,
    RECOMMEND_INSUFFICIENT,
    RECOMMEND_REPROMOTION,
    RECOMMENDATIONS,
    SHADOW_REFUTED,
    BenchReview,
    ConditionalExplanation,
    ExitPolicy,
    ExitProposal,
    review_bench,
)
from bench.journal import ShadowJournal
from bench.performance import ShadowPerformance, shadow_performance
from bench.records import (
    EXIT_PROPOSAL_KIND,
    MARKS_FROM_EVENT_STREAM,
    SHADOW_DAY_KIND,
    ShadowDay,
    sort_days,
)
from bench.report import render_performance, render_proposal, render_review
from bench.shadow import SHADOW_TAG, MarketablePricing, ShadowRunner, ShadowSession

__all__ = [
    "BENCH",
    "BenchConfigurationError",
    "BenchError",
    "BenchReview",
    "ConditionalExplanation",
    "DuplicateShadowDay",
    "EXIT_PROPOSAL_KIND",
    "EventClock",
    "ExitPolicy",
    "ExitPolicyError",
    "ExitProposal",
    "ExitProposalError",
    "MARKS_FROM_EVENT_STREAM",
    "MarketablePricing",
    "OutOfOrderShadowDay",
    "RECOMMENDATIONS",
    "RECOMMEND_CONTINUE",
    "RECOMMEND_EXIT",
    "RECOMMEND_INSUFFICIENT",
    "RECOMMEND_REPROMOTION",
    "SHADOW_DAY_KIND",
    "SHADOW_REFUTED",
    "SHADOW_TAG",
    "ShadowDay",
    "ShadowJournal",
    "ShadowJournalError",
    "ShadowLookaheadError",
    "ShadowPerformance",
    "ShadowPerformanceError",
    "ShadowRecordError",
    "ShadowRunner",
    "ShadowSession",
    "render_performance",
    "render_proposal",
    "render_review",
    "review_bench",
    "shadow_performance",
    "sort_days",
    "utc_date",
]
