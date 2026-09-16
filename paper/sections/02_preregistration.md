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

Five amendments to date. Each is dated, appends rather than edits, and states its own
direction of change — the reader should check these against RULES.md directly. One is
additive, one discloses an operational fact, one is strictly tighter, one loosened the
cost model, and the fifth rescinded part of that loosening.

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
full story — including the part where two of its adoptions did not survive. Its σ
adoptions stand; its spread adoption now stands on one symbol of three.

**Amendment 5 (2026-08-09) — a partial rescission of Amendment 4; direction: more
conservative.** The measured spread pair reverts to the pre-registered guesses on
**BTC-USD (2.0 / 1.5 bps) and ETH-USD (3.0 / 2.0 bps)**; SOL-USD keeps its measured
pair, and every `sigma_daily` adoption stands, being measured from the trades stream
that the defect described next does not touch. The reason is that the instrument which
produced
those two numbers was proven broken: an independent fill-simulation validation showed
the recorded L2 book stream is depth-capped with no removal events, so long
reconstructions accumulate stale price levels and cross, and the spread calibrator's
crossed-state filter had been silently keeping **9 of 200** sampled book states on
BTC-USD and **3 of 200** on ETH-USD — a non-random minority clustered just after
snapshots. SOL-USD's reconstruction was independently validated coherent, so its
measurement survives on the merits rather than by exemption (RULES Amendment 5; D-114,
D-117; §5.4–§5.5).

**Amendment 6 (2026-09-06) — additive.** Two hypotheses join the slate before any related
analysis: **H11**, passive liquidity provision on Kraken spot, and **H12**, binary-market
making on Kalshi economic contracts. Both were surfaced by an operator-supplied resource
review that rejected the market-making *software* in question (a second execution path with
no validation layer) and kept the *hypotheses*. H11 is pre-registered as expected to fail the
cost gate at the venue's entry-tier maker fee, with its Cryochamber revival predicate written
down in advance — the first tribute whose death would measure the venue rather than the idea.
H12 carries a pre-registered blackout window around scheduled releases and the literal §3 D3
fill rule (a resting order is filled only when recorded trades between polls exceed the queue
ahead of it). The amendment also makes the Kalshi maker fee chargeable on every market, a
strictly more conservative cost change (RULES Amendment 6; D-129, D-130).

**Amendment 7 (2026-09-16) — a new licensed fill rule, bounded and one-directional.** The
venue's own history (settled outcomes, every trade, 1-minute top-of-book candles) was
backfilled so a District 3 hold-to-settlement tribute could be scored on months of markets
rather than the days our recorder held (D-174). §3's D3 fill rule requires displayed size,
which a candle cannot show, so the backfill licensed scoring but not filling. Amendment 7
adds exactly one rule for exactly one structural class — no stop, no take-profit, settlement
as the only exit: a YES entry fills at the entry bucket's ask close **plus one cent**, for
**at most one contract per market**, and not at all when the bucket shows no ask. Both
stand-in constants may only ever tighten without a further amendment (§3's own asymmetry),
market making is excluded outright, and no such tribute may graduate to capital until the
credited price is confirmed against our own recorded book on at least 500 entries at 95%
agreement — the amendment cannot promote a fill fiction into a live position. It touches
neither the holdout, the statistical bars, nor any kill criterion (RULES Amendment 7; D-174,
D-179).

## 2.4 Worked example: the ratchet under pressure (Amendment 4 → Amendment 5)

The Amendment 4 → Amendment 5 sequence is the only place in this record where the
pre-registration was loosened and then partly un-loosened, and it is set out in full
because it is the clearest evidence available that RULES §3's ratchet is a mechanism
and not a sentiment. The sequence, in order, every step of it dated in the repository:

1. A worker session calibrating cost parameters from our own recorded books produced
   values that would **lower** modelled costs. Recognising that §3 forbids applying
   them on its own authority, it withheld every cost-lowering value, applied only the
   cost-raising ones, and declined to author its own authorization (D-102).
2. The loosening was then adopted by dated amendment with the only kind of
   justification §3 accepts — independent of any strategy's performance, and checkable:
   the trial counter showed no strategy had ever been evaluated under either parameter
   set, so there existed nothing the change could rescue (Amendment 4; D-104).
3. **The same day**, a different track — chartered to validate the fill simulator, not
   to audit the calibration — proved the book reconstruction those measurements rested
   on was corrupt on two of the three symbols, and reported that consequence even
   though acting on it lay outside its own charter (D-114; §5.4).
4. The adoption was **rescinded by a dated Amendment 5** on exactly the symbols whose
   instrument had failed, raising modelled costs back to the pre-registered guesses
   (D-117).

What makes that sequence evidence rather than embarrassment is the shape of step 4.
The mechanically easier options were all available and all leave no trace: restore the
constants in an ordinary commit and say nothing, or acknowledge the finding and leave
the numbers alone on the grounds that a fix is scheduled anyway. What the rule required
instead is that the change be appended, dated, scoped, and directional — so the
rescission is exactly as auditable as the adoption it undoes, and Amendment 4's text
stands unedited above it, wrong in part and legible as such.

Two properties of the episode are worth naming precisely because they are unglamorous.
First, the correction came from a track that was not looking for it; the calibration
consequence was a by-product it could have filed as out-of-scope and did not. Second,
the rescission is **partial** — it reverts the two symbols whose measuring instrument
was shown broken and leaves the third measured, because "revert everything to be safe"
would have been the same failure to measure, in the opposite direction. Neither
property is heroic. Both are what a pre-registration is for: the claim here is not that
the project behaved admirably, only that the rule held on the first occasion when
holding it cost something.

## 2.5 What pre-registration buys this paper

Every threshold quoted in §4 predates every judgment reported in §6–§7. Where a
threshold changed after the fact, the change is on the record with its direction and its
evidence (Amendment 3 above; the D-092 retune in §4.3); where a change was later shown
to rest on a broken measurement, it was undone the same way and at the same visibility
(Amendment 5; §2.4). The reader can audit whether any change could have flattered a
result. The append-only decision log (DECISIONS.md, 119 dated entries at this section's
last revision) extends the same property to every methodological choice
too small for RULES: decisions are recorded when made, corrections are recorded as new
entries rather than edits (e.g. D-091, D-094 correcting D-090), and nothing is
retroactively tidied.
