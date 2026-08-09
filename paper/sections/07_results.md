---
paper_section: 7
title: "Results: the full record"
status: generated
---

# 7 · Results: the full record

No number in this section is hand-written. The content below is generated at build time
from `public.tributes` and `public.verdicts` via the Chronicle's read-only path
(`chronicle/reader.py`; read-only enforced by `tests/chronicle/test_readonly_guard.py`),
and regenerating this paper against the live record is the *only* way this section
changes (`paper/build.py`). A tribute that is ALIVE here has passed every gate in §4,
including the single locked-holdout run; a tribute reported dead here appears with the
same fidelity in §6. Raw Sharpe is always shown next to deflated Sharpe — the design
rule that backtest numbers never appear without their multiple-testing correction
(SPEC §15; RULES §2).

## 7.1 The trial counter and the roster

<!-- chronicle:index -->

## 7.2 Raw versus deflated, side by side

The deflation's bite is most informative for the tributes it killed, which is why this
table includes the Graveyard and Cryochamber exactly like the victors
(`chronicle/render.py`).

<!-- chronicle:sharpe_comparison -->

## 7.3 Findings that ship regardless of outcome

Reserved, structurally, for the pre-registered counterfactuals — each one a finding this
paper publishes even (especially) if the answer is "it added nothing":

* **Dynamic versus static allocation** — the allocator's regime tilts against a static
  equal-risk baseline, a permanently displayed counterfactual; if dynamic adds nothing,
  that is the finding and it ships (RULES §5; SPEC §11). *Pending: Phase 7 has not run.*
* **Mean-variance versus mean-CVaR** — the second permanent allocator counterfactual
  (SPEC §11; D-029). *Pending: Phase 7 has not run.*
* **Forecast calibration (D3)** — Brier/log-loss versus market price and base rate, no
  claim before 30 resolved events (SPEC §8). *Pending: fewer than 30 resolved events on
  record.*
* **The expected nulls** — H4, H9, and H10 were registered with null as the expected,
  publishable outcome (RULES §4, Amendment 1). Their verdicts, whatever they are, appear
  in the roster above and in §6 like every other tribute's.
