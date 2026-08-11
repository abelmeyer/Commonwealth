---
paper_section: 4
title: "The gauntlet: eight gates and their thresholds"
status: written-now
---

# 4 · The gauntlet: eight gates, actual thresholds

Every tribute faces the same sequence (SPEC §8), implemented in `gamemaker/` and
composed by `funnel/`. The statistics are implemented by hand from Advances in
Financial Machine Learning rather than imported — the math is short, and owning it is
the point (D-010) — and every statistic is unit-tested against synthetic cases with
known answers plus differential-tested against an independent implementation
(`tests/gamemaker/`, `tests/differential/`; D-095). The thresholds below are quoted
from the code and from RULES §2; none was set after seeing a result, and the one
threshold change made post-registration is the worked example in §4.3.

## 4.1 The eight gates

**1 — LLM audit checklist** (cheap model tier): lookahead, survivorship, leakage,
cherry-picked dates, unrealistic fills, missing costs, too-few trades, parameter
sensitivity, regime dependence — a structured PASS/FAIL/FIX report filed to the tribute
record. Fail-closed: an omitted check reads NOT_RUN and blocks a pass rather than
defaulting to one (`audits/`; D-097). Like every LLM component in this system, it has
zero write access to orders, allocations, or risk configuration (SPEC §3 hard rule 1).

**2 — Purged K-fold cross-validation with embargo** (AFML ch. 7): overlapping label
windows are purged from training folds, and an embargo at least as long as the label
horizon follows each test fold. The embargo floor is *enforced with no override flag* —
an embargo below the label horizon is not a tuning choice but a known-wrong
configuration, and a project whose thesis is detecting fake edges does not ship a flag
whose only use is weakening leakage protection (`gamemaker/purged_cv.py`; D-057).

**3 — Deflated Sharpe Ratio** (Bailey & López de Prado). The threshold Sharpe is
SR\* = √V[SR] · ((1−γ)·Φ⁻¹(1−1/N) + γ·Φ⁻¹(1−1/(N·e))), the expected maximum of N
null Sharpes; DSR = Φ(((SR − SR\*)·√(T−1)) / √(1 − γ₃·SR + ((γ₄−1)/4)·SR²)) with
observed skew and kurtosis (SPEC §8; `gamemaker/deflation.py`). **N is the full MLflow
trial count for the tribute's family+district scope** — read from the counter, not
self-reported (RULES §2). Bands: DSR ≥ 0.95 strong; 0.80–0.95 conditional (more data →
Cryochamber); < 0.80 fail (`PASS_BAR = 0.80`, `STRONG_BAR = 0.95`). The degradation at
N = 1 (no deflation) is deliberately loud: because a real judgment normally follows a
sweep that logged many cells, N = 1 at judgment time more likely means the counter never
saw them, so that path warns rather than passing silently (D-057). The statistic does
what it exists to do on synthetic cases: the best of 200 pure-noise strategies carries
an undeflated probabilistic Sharpe of 0.9996 and deflates to a failing DSR of 0.67
(`tests/gamemaker/test_deflation.py`).

**4 — Probability of Backtest Overfitting** via combinatorially symmetric
cross-validation (AFML ch. 11): PBO < 0.20 pass; 0.20–0.50 conditional; > 0.50 fail —
the last is a *permanent* death (`gamemaker/gauntlet.py`, `PBO_PASS_BAR`/`PBO_FAIL_BAR`;
RULES §2; SPEC §9).

**5 — Regime splits**: a tribute must not lose catastrophically in any major labeled
regime; profits confined to a single regime send it to the Cryochamber with a regime
predicate rather than to victory (SPEC §8 step 5). A planted regime failure freezes with
cause `wrong_regime` (`tests/funnel/`).

**6 — Sensitivity plateau**: every parameter perturbed ±50%; pass iff the neighborhood
median Sharpe is positive AND max ≤ 1.3 × median (`gamemaker/plateau.py`,
`TOLERANCE = 0.30`; RULES §2 + Amendment 3). A sharp peak is treated as evidence of
selection, not of edge.

**7 — The Prosecutor** (frontier model tier): writes the strongest case that the result
is an artifact, attacking from three personas — the statistician (overfitting, multiple
testing, leakage), the microstructure trader (fills, costs, adverse selection,
capacity), and the macro skeptic (regime dependence, crowding, hidden beta) (SPEC §8;
D-023). The tribute's author must answer in writing; both memos are stored; an
unanswered material objection blocks graduation. The implementation was reviewed against
the failure mode that would make it theatre: charges must cite planted evidence
specifically, and a clean dossier must draw **zero** charges — a prosecutor that charges
everything is as useless as one that charges nothing (`prosecutor/`; D-097).

**8 — The locked holdout**: run once, at graduation only, on the pre-registered holdout
(RULES §1). The result is reported regardless of outcome; a failed holdout is a
published failure (RULES §7). Until a tribute reaches graduation this step is
structurally unreachable in the pipeline (D-097).

## 4.2 The gauntlet was made to kill something before it judged anything

Phase 4's acceptance was adversarial by design: a deliberately overfit tribute planted
into the full pipeline dies — across five seeds, with cause `pbo` — while an honest
tribute ends `judged` with its holdout untouched (`tests/funnel/`; PROGRESS Phase 4).
The forecast-scoring side (D3) is held to the same standard in advance: predictions are
pre-registered before resolution in a hash-chained log where post-resolution writes are
impossible, scored by Brier and log loss against both the market price at prediction
time and the base rate, with a floor of 30 resolved events before any calibration claim
(SPEC §8; `mirofish/`).

The same standard is applied to the instruments the gauntlet depends on, not only to the
tributes that face it. The leak detector was falsified against leak shapes its author
never wrote and then had its detection floor measured rather than assumed (§3.3, §4.3).
The **fill simulator was replayed against real venue orders** — 248 genuine Kraken
orders on the one symbol whose book reconstruction is coherent, which it reproduces to
floating-point noise — and returned **NOT VALIDATABLE** on the two symbols where the
reconstruction is not coherent, reporting alongside it the +4.708 and +4.365 bps of
optimism a backtest would have been consuming in the meantime (§5.4; D-114). That
instrument sits underneath the discovery bar itself, not only under §5: RULES §2's
"positive expected net edge under the Arena cost model at intended size" is only as good
as the fills the model assumes, so a simulator biased toward generous fills would loosen
a pre-registered condition without anyone editing a threshold. An acceptance that only a
passing instrument can produce is not an acceptance — each of these was chartered so that
a failing result was a legitimate deliverable, and in the fill simulator's case a failing
result is what it delivered, which then cost a live cost-model parameter set by dated
amendment (§2.4, §5.5).

## 4.3 Worked example: retuning a gate without flattering anyone (D-092)

This is the one gate-threshold change made after pre-registration, shown in full
because it demonstrates the standard any such change must meet.

**The finding.** The shuffle audit (§3.3) was measured, not assumed: its detection floor
sat near a 65% directional hit rate — a leak conferring 70% accuracy was caught, one
conferring 60% slipped through, and 60% directional accuracy is an extraordinary edge in
real trading (D-086). The cheap fix is more shuffles: the audit's noise floor falls as
1/√N, and the measured runtime cost of going from 5 to 20 shuffles was about three
seconds of CI time (D-091).

**The trap.** The verdict rule is conjunctive: `mean|IC| < bound_mean` AND
`every |IC| < bound_max`. More shuffles makes the mean clause *safer* (null sd of
mean|IC| falls 0.025 → 0.013) and the max clause *riskier* — a maximum over more draws
crosses a fixed line more often by chance. Raising N to 20 with the max bound left at
0.25 would have taken the family-wise false-positive rate from 3.9% to **14.5%: roughly
one honest tribute in seven condemned by the leak detector**, and a spurious failure is
indistinguishable from a caught leak, so the harm would have been invisible (D-092).

**The change.** Both bounds moved together, with the arithmetic on the record:

| configuration | mean bound | max bound | mean bound vs null | family-wise FP |
|---|---|---|---|---|
| N = 5 (original) | 0.15 | 0.25 | 2.96σ | 3.9% |
| N = 20, naive | 0.15 | 0.25 | — | **14.5%** |
| N = 20 (adopted) | 0.12 | 0.30 | 3.54σ | 2.8% |

Strictly better on both axes: more sensitive to systematic leaks *and* less likely to
condemn an honest tribute. The remaining headroom (0.112 would have matched the old FP
rate with more detection still) was recorded rather than spent. Before adoption, both
planted leaks — the full peek and the subtle 1-second peek — were re-verified to still
fail, because a threshold change is only safe to accept while the audit demonstrably
retains the ability to fail (D-092). The shipped constants are pinned in
`tests/lookahead/test_shuffle.py` (`N_SHUFFLES = 20`, mean < 0.12, max < 0.30).

**Why this example is here.** Neither threshold lives in RULES.md, so this was a tuning
decision, not an amendment — but it was still methodology, so it got a dated decision
entry with its false-positive arithmetic shown, and the change is auditable end-to-end.
The reader deciding whether to trust the results sections should generalize: this is
what *every* post-registration methodology change in this project looks like, or it
does not happen.
