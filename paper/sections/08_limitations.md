---
paper_section: 8
title: Limitations
status: written-now
---

# 8 · Limitations

Structural limitations of the platform, written at skeleton time — before results — so
they cannot be tuned to excuse anything specific. Per-tribute limitations land on the
per-tribute pages (appendix) at judgment.

## 8.1 The leak gate has a measured floor

The shuffle audit's detection floor was measured at roughly a 65% directional hit rate:
a leak conferring ~70% accuracy is caught; one conferring ~60% — still an extraordinary
edge in real trading — is not (D-086, after the D-092 retune). A green shuffle audit is
therefore evidence against *gross* leakage, not proof of none; moderate leakage is left
to the statistical gates (DSR, PBO, purged CV) and the Prosecutor. Recorded so no reader
— and no future session of this project — mistakes the gate for more than it is.

## 8.2 Cost realism is bounded by what has been measured

Spread and volatility parameters are measured from our own recorded books (RULES
Amendment 4), but: the impact coefficient is a literature-anchored guess held above its
cited band until live fills exist (RULES §3; D-068); maker adverse selection defaults to
the half-spread until real markouts replace it (D-068); the time-of-day profile is flat
because the fixture window covered 4 of 24 UTC hours and inventing the shape would be
worse (Amendment 4, bound 2); and the fill simulator's validation against held-out
recorded trades is an open acceptance at skeleton time (PROGRESS Phase 2). Until that
validation reports, every backtest consumes a cost model that is *designed* conservative
but not yet *proven* unbiased.

## 8.3 Breadth is real but the venues are narrow

D1 is one venue (Kraken spot), chosen deliberately so recorded data and tradeable fills
share a venue (D-036) — at the cost of no funding/open-interest channels until a
derivatives connector exists, deferring H1 and H10's perp framing (SPEC §5 v1.4). D2 is
paper-only by design in v1 (SPEC §4). D3 excludes sports contracts on jurisdiction
grounds (D-002). Conclusions about "crypto perps" generalize only as far as one spot
venue's microstructure resembles them.

## 8.4 The tape has a documented damage history

The recorded dataset's early weeks include dated gaps and incidents (§3.4; D-076–D-081,
D-094). None is hidden; all are visible to the QC audit and excluded honestly from any
window that claims continuity. But data that was never recorded cannot be analyzed, and
the earliest fixture windows are thin (D-096).

## 8.5 What CI green does and does not mean

Test suites requiring native dependencies (ArcticDB, QuantLib, and kin) skip in CI by
deliberate design and run by hand at review instead (D-031; D-088). "CI green" and
"fully tested" diverged once in a way that nearly mattered (a data-destroying tool with
its guard suite skipped — D-087/D-088), which is why hand-running skip-gated suites is
standing review practice. The paper's own build tests are pure-Python precisely to stay
inside the always-run set.

## 8.6 Search breadth is deliberately constrained

Adaptive hyperparameter search is banned until it has its own pre-registered accounting
rule, because it makes the trial count N unknowable in advance (D-095). The cost is
search efficiency: grids only. The benefit is that N — the DSR's denominator — is
registered before execution, provably (D-085). This trade was made on purpose and in
writing.

## 8.7 Scale

Capital rules cap live evidence at small size (RULES §6; SPEC §19). Live results at
~$2,000 scale establish existence, not capacity; capacity claims are made only through
the cost model's size curve (§9) and are labeled estimates.
