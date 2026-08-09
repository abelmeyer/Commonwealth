---
paper_section: 2
title: Pre-registration
status: written-now
---

# 2 · Pre-registration: the rules were written before the data was looked at

The pre-registration document is RULES.md, committed as **binding on 2026-07-21**
(D-027). Its own change policy is part of the guarantee: after commit, the original text
is never edited; every change is a dated amendment appended below it, and the git
history of the file is the proof (RULES.md header). This section states what was locked,
and then — because a pre-registration is only as credible as its amendment record —
walks through every amendment made since, with the direction of each change.

## 2.1 What was locked on 2026-07-21

**The final holdout (RULES §1).** D1: all market data recorded after a tribute's
registration timestamp is that tribute's forward holdout, plus the most recent 20% of
any pre-recording historical window, crystallized at registration. D2: a fixed window,
2024-07-01 → 2026-06-30. D3: natively out-of-sample (contracts resolving after each
pre-registered forecast). The holdout is never loaded, plotted, summarized, or referenced
by any research, sweep, or LLM component before a tribute's **single** final judgment
run, and the result of that run is reported regardless of outcome (RULES §1; SPEC §8
step 8).

**The discovery bar (RULES §2).** A tribute is ALIVE only if all of the following hold:
DSR ≥ 0.80 with N equal to the full MLflow trial count for its family+district scope
(≥ 0.95 counts as strong); PBO < 0.20; a parameter plateau under ±50% perturbation; no
catastrophic single-regime failure; the Prosecutor's material objections answered in
writing; positive expected net edge under the Arena cost model at intended size; and a
holdout result consistent with the in-sample direction. Anything less goes to the
Cryochamber (conditional) or the Graveyard (structural).

**The cost assumptions (RULES §3).** Fixed in advance precisely so they cannot be tuned
to rescue a strategy — with a one-way ratchet: costs may be made *more* conservative at
any time; making them *less* conservative requires a dated amendment justified
independently of any strategy's performance. Section 5 shows this clause doing real work.

**The hypothesis slate (RULES §4).** Nine hypotheses, each with an economic mechanism
("who pays us and why they keep paying"), a predicted sign, and a kill criterion, fixed
before analysis:

| # | Hypothesis | District | Predicted sign |
|---|---|---|---|
| H1 | Cross-sectional funding carry | D1 | short crowded-funding side earns carry |
| H2 | Order-flow imbalance (Cont–Kukanov–Stoikov) | D1 | OFI predicts short-horizon returns |
| H3 | Liquidation-cascade reversal | D1 | post-cascade reversal |
| H4 | Cross-venue lead-lag | D1 | **null expected** after fees — publish it |
| H5 | Residual momentum | D2 | positive after factor neutralization |
| H6 | PEAD, liquidity-conditioned | D2 | drift in surprise direction, larger illiquid |
| H7 | Short-term reversal, volume-conditioned | D2 | stronger when move not volume-confirmed |
| H8 | Event-market calibration edges | D3 | fade extremes; follow nowcast gaps |
| H9 | 13F-cloning event study (post-filing) | D2 | **null (fully priced) expected and publishable** |

A tenth (H10, Kronos foundation-model forecast signal) was added by dated amendment
**before any related data analysis began**, with a binding anti-leakage constraint:
evaluation windows strictly post the model's release, because a pretrained model has seen
history through its cutoff and any in-window backtest is contaminated (RULES Amendment 1;
D-028). Additional hypotheses may only ever enter the same way (RULES §4).

**Reporting integrity (RULES §7).** Every judged tribute is reported with its trial
count; the Graveyard and Cryochamber are public pages of this write-up; failed holdouts
are published.

## 2.2 Trials are counted by infrastructure, not honor

The multiple-testing correction is load-bearing, so it is not left to discipline. Every
backtest run, sweep cell, and revived tribute increments an MLflow counter that the
Gamemakers read directly (SPEC §3 hard rule 2). The counter's implementation refuses
unregistrable input and **exposes no delete or archive API** — a trial that errored or
was hidden still raised the bar (D-039). The sweep harness registers every planned cell
*before the first cell executes*; this was verified structurally by raising `SystemExit`
mid-sweep and observing that the count still equals the plan (D-085). Revival of a frozen
tribute is re-entry, not resurrection: it increments the counter — raising everyone's
bar, including its own — and re-runs the full gauntlet on data including its death period
(D-004; SPEC §9). Adaptive hyperparameter search is banned outright until it has its own
pre-registered accounting rule, because a search that chooses trial k+1 from trials 1..k
makes N unknowable in advance and is itself a form of overfitting a naive N does not
price (D-095).

## 2.3 The amendment record, in full

Four amendments to date. Each is dated, appends rather than edits, and states its own
direction of change — the reader should check these against RULES.md directly.

**Amendment 1 (2026-07-26) — additive.** H10 added to the slate before any related
analysis, with the anti-leakage constraint above (D-028).

**Amendment 2 (2026-08-02) — disclosure of an operational fact.** The repository was
discovered to have been public since creation rather than from Phase 8 as planned; this
was ratified (a public history is independently checkable, the strongest form of the
timestamp guarantee), with a narrow carve-out allowing a *live* tribute's strategy
implementation to be withheld while it trades — but never its manifest, trial count,
verdicts, performance, or cause of death, and any withholding is itself disclosed
(D-033). The repository later went **private mid-build** on security grounds — it was
publishing recording-infrastructure details, and from Phase 3 would have broadcast
tribute mechanisms while they were being measured (D-074). Stated plainly rather than
buried: publication is this project's *end state*, and the full git history — including
every timestamp RULES.md relies on — ships with this paper when the repository goes
public at Phase 8 (SPEC §18). A reader can then verify every lock date independently.

**Amendment 3 (2026-08-05) — strictly tighter.** The plateau test's original wording
("max Sharpe within 30% of neighborhood median") is degenerate around a non-positive
median; the amendment adds the requirement that the neighborhood median be positive. The
direction matters: this condition can only *reject* tributes the original wording would
have admitted, never admit one it would have rejected — it cannot manufacture a false
discovery, which is the only direction in which amending a pre-registration after the
fact would be illegitimate (RULES Amendment 3; D-057).

**Amendment 4 (2026-08-09) — less conservative, therefore justified under §3's own
test.** Measured D1 spread and volatility parameters (from our own recorded order books)
replaced pre-registered guesses that were wrong by roughly two orders of magnitude. This
*loosens* modelled costs, so RULES §3 demanded a justification independent of any
strategy's performance. It has one, and it is checkable: the trial counter shows no
strategy was ever evaluated under either parameter set, so there existed nothing the
change could rescue. The measurements were made by a worker session that **withheld them
rather than applying them on its own authority**, precisely because they were
cost-lowering (D-102); adoption required this amendment (D-104). Section 5 tells the
full story.

## 2.4 What pre-registration buys this paper

Every threshold quoted in §4 predates every judgment reported in §6–§7. Where a
threshold changed after the fact, the change is on the record with its direction and its
evidence (Amendment 3 above; the D-092 retune in §4.3), and the reader can audit whether
any change could have flattered a result. The append-only decision log (DECISIONS.md,
109 entries at skeleton time) extends the same property to every methodological choice
too small for RULES: decisions are recorded when made, corrections are recorded as new
entries rather than edits (e.g. D-091, D-094 correcting D-090), and nothing is
retroactively tidied.
