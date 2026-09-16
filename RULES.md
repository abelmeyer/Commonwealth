# RULES.md — Pre-Registration (The Trading Games)

**Status: BINDING — holdout locked 2026-07-21.** After commit, the original text is never edited;
changes go in the dated Amendments section at the bottom. The git timestamp of this file is the
proof of pre-registration.

---

## 1. Locked final holdout (DO NOT TOUCH)

The following periods are the final holdout. They must never be loaded, plotted, summarized, or
referenced by any research, sweep, Mentor, or LLM before a tribute's single final judgment run.

| District | Holdout period |
|---|---|
| D1 crypto perps | **Forward holdout:** all market data recorded after a tribute's registration timestamp is that tribute's holdout. **Historical holdout:** for any pre-recording historical window used, the most recent 20% of that window is additionally locked as holdout, crystallized at the tribute's registration timestamp. FIXED. |
| D2 US equities | **2024-07-01 → 2026-06-30.** FIXED. |
| D3 event markets | Natively out-of-sample: all contracts resolving after each forecast's registration timestamp (event markets are OOS by construction when forecasts are pre-registered). FIXED. |

Each tribute's manifest snapshots its exact holdout dates at entry. One judgment run. The result
is reported regardless of outcome.

## 2. What counts as a discovery

A tribute is ALIVE only if ALL hold: DSR ≥ 0.80 with N = full MLflow trial count for its
family+district scope (≥0.95 = strong); PBO < 0.20; parameter plateau (max Sharpe within 30% of
neighborhood median under ±50% perturbation); no catastrophic single-regime failure; Prosecutor's
material objections answered in writing; positive expected net edge under the Arena cost model at
intended size; holdout result consistent with in-sample direction. Anything less: Cryochamber
(if conditional) or Graveyard (if structural).

## 3. Cost assumptions (fixed now so they cannot be tuned to rescue strategies)

- D1: current public maker/taker fee tier at entry VIP level (documented per venue at D-006
  close); funding accrued at venue cadence; slippage from recorded-L2 fill simulation — never a
  flat assumption; impact via square-root law, Y initialized from literature, recalibrated ONLY
  from our own live fills (recalibration is a dated amendment).
- D2: modeled half-spread + impact for paper evaluation; documented per run.
- D3: Kalshi's published fee schedule at time of trade; fill only at displayed size or better.
- Costs may be made MORE conservative at any time; making them LESS conservative requires an
  amendment with justification independent of any strategy's performance.

## 4. Pre-registered hypothesis slate (initial nine)

Each: mechanism (who pays us and why they keep paying), predicted sign, kill criterion.
Full manifests to be written at Phase 3; slate fixed here.

| # | Hypothesis | District | Mechanism sketch | Predicted sign |
|---|---|---|---|---|
| H1 | Cross-sectional funding carry | D1 | Leveraged retail longs pay financing; we are the counterparty | Short crowded-funding side earns carry |
| H2 | Order-flow imbalance (Cont-Kukanov-Stoikov) | D1 | Mechanical price impact of net aggressive flow | OFI positively predicts short-horizon returns |
| H3 | Liquidation-cascade reversal | D1 | Forced deleveraging is price-insensitive; liquidity providers demand compensation | Post-cascade short-horizon reversal |
| H4 | Cross-venue lead-lag | D1 | Deepest venue impounds information first | Thin venues follow; likely NOT tradeable after fees (null expected — publish it) |
| H5 | Residual momentum | D2 | Underreaction in idiosyncratic component; raw momentum factor is crowded, residual less so | Positive after factor neutralization |
| H6 | Post-earnings-announcement drift, liquidity-conditioned | D2 | Slow diffusion of earnings information, stronger where arbitrage is costly | Drift in surprise direction, larger in illiquid names |
| H7 | Short-term reversal, volume-conditioned | D2 | Liquidity provision to non-informational demand | Reversal stronger when move was NOT volume-confirmed |
| H8 | Event-market calibration edges (longshot bias; nowcast underreaction; rates-implied vs. Kalshi-implied Fed probabilities) | D3 | Retail lottery preference; slow updating vs. public nowcasts; segmented markets pricing the same event | Fade extremes; follow nowcast gaps; trade cross-market disagreement toward the deeper market |
| H9 | 13F-cloning event study on Situational Awareness LP disclosures | D2 | Widely-followed filer; question is whether disclosed positions still carry alpha AFTER the public filing date or are fully priced by announcement effects | Positive post-filing drift if attention-driven flows persist; null (fully priced) is the expected and publishable outcome. Filing-date keyed (PIT-native); no analysis before registration |

MiroFish forecasts (D3, user-selected stages) are registered per-event under H8's scoring
framework, tagged `mentor:mirofish`.

Additional hypotheses may be added ONLY via dated amendment BEFORE any related data analysis
begins. Mentor-generated hypotheses are automatically pre-registered at submission (manifest
timestamp + trial-counter snapshot).

## 5. Regime tilt table (allocator; applies with hysteresis)

Regime label from the Observatory must persist ≥ 5 trading days before any tilt; structural
rotations ≤ 1 per 2 weeks. ⟦Numbers finalized at Phase 7 start via amendment; placeholders:⟧

| Regime | Gross | Family tilts |
|---|---|---|
| Risk-on / low vol | 100% | neutral |
| Stress / deleveraging | 60% | carry −50%, reversal +25% |
| Chop / low trend | 85% | momentum −30% |

The dynamic-vs-static counterfactual (SPEC §11) is mandatory and permanently displayed; if
dynamic allocation adds nothing over static equal-risk, that finding ships in the final paper.

## 6. Capital & risk (binding)

$0 live until Phase 4 acceptance. Graduation capital ≈ $1,500 D1 + $500 D3; reserve ≥ 50%;
scaling on live performance only. Pod drawdown ladder: −5% → allocation halved; −8% → benched.
Per-trade risk ≤ 1% of pod capital; portfolio staleness kill and flatten control always armed.
Options: paper only in v1. Withdrawal-disabled API keys only. Human approval required to arm any
live flag; approval logged in DECISIONS.md.

## 7. Reporting integrity

Every judged tribute is reported — alive, cryo, or dead — with its trial count. The Graveyard
and Cryochamber are public pages of the final write-up. Failed holdouts are published. No result
is deleted, re-run to a better seed, or quietly re-parameterized.

---

## Amendments

**Amendment 1 · 2026-07-26 · Add H10 (Kronos forecast signal) to the pre-registered slate (per D-028).**
Registered BEFORE any related data analysis begins. §4's original "initial nine" text is left
unedited (RULES is binding); this amendment extends the slate to ten.

| id | hypothesis | district | mechanism (who pays us and why they keep paying) | predicted sign / kill criterion |
|---|---|---|---|---|
| H10 | Kronos foundation-model forecast signal (shiyu-coder/Kronos) | D1 (perps; extensible to D2) | A K-line foundation model pretrained on 12B+ records may encode cross-sectional/temporal structure our linear feature set misses; edge, if any, is informational and must survive costs | Positive, **marginal** net IC over the linear baseline after Arena costs; null (no marginal IC) is the expected and publishable outcome |

**Binding evaluation constraint (must appear verbatim in the H10 manifest):** evaluation windows
strictly POST Kronos's model-release / training cutoff — ideally our own recorded data. Any
in-window backtest is contaminated by pretraining leakage and is **inadmissible**. Kronos synthetic
K-lines are NEVER used as training data. H10 runs as a normal tribute through the full Gamemaker
gauntlet and is trial-counted like any other.

**Amendment 2 · 2026-08-02 · The repository is PUBLIC from now, not from Phase 8 — with a
carve-out for live-edge strategy code.**

Discovered 2026-08-02 that `github.com/abelmeyer/Commonwealth` has been public since creation,
whereas BRIEFING checklist B scheduled "make the repo public" as a Phase 8 action. Ratified rather
than reverted, because it strengthens the claim this document exists to support.

1. **Public is now the pre-registration mechanism.** §1's holdout lock and §4's hypothesis slate
   derive their force from the commit timestamp. A private repository's history is only as
   trustworthy as the person holding it; a public one is independently checkable by any reader.
   This is the strongest available form of the guarantee D-003 calls the project's thesis, so
   the repository **stays public** and its history is never rewritten to obscure a result.

2. **Nothing changes about secrets.** `.env` and `data/` remain gitignored. No API key, webhook
   URL, or credential is ever committed, in any branch, at any time. Verified clean at the time of
   this amendment: no secret-bearing file is tracked and no secret-shaped string appears in history.

3. **Live-edge carve-out.** If a tribute is trading live capital and its edge is judged to be
   materially degradable by disclosure, the **strategy implementation** for that tribute may be
   withheld from the public repository while it remains live. This is a narrow exception and it
   does NOT extend to:
   - its **manifest** (mechanism paragraph, predicted sign, kill criteria, registration timestamp),
   - its **trial count**, verdicts, or Gamemaker statistics,
   - its **live performance**, attribution, or eventual cause of death.

   In other words: the *result* is always public, on the same schedule as every other tribute; only
   the code may lag. Withheld code is published when the tribute stops trading — no exceptions, and
   the withholding itself is disclosed in the write-up so the record is never silently incomplete.

4. **This is not licence to publish selectively.** §7 (Reporting integrity) governs unchanged: every
   judged tribute is reported alive, cryo, or dead, with its trial count. A tribute may not be
   hidden by invoking this carve-out.

---

## Amendment 3 — 2026-08-05 — Plateau test: the neighbourhood median must be positive

**Status: BINDING.** Amends §2 ("What counts as a discovery"), which pre-registered the plateau
condition as: *parameter plateau (max Sharpe within 30% of neighborhood median under ±50%
perturbation)*.

**Added condition:** the plateau test passes only if the neighbourhood **median Sharpe is
positive**, in addition to max ≤ 1.3 × median.

**Why this is an amendment and not an implementation detail.** The original wording is degenerate
around a non-positive median. If the median is 0, "within 30%" collapses to requiring max ≤ 0. If
the median is negative, the ≤ form demands a max *below* the median, which is nearly unsatisfiable
and passes or fails for reasons unrelated to plateau-ness. Neither behaviour measures what the
test is for: whether the strategy sits on a broad ridge rather than a spike. A neighbourhood whose
typical cell loses money is a spike by construction, regardless of the ratio.

**Direction of the change: strictly tighter.** This condition can only reject tributes that the
original wording would have admitted; it can never admit one the original would have rejected. It
therefore cannot manufacture a false discovery, which is the only direction in which amending a
binding rule after the fact would be illegitimate.

**Provenance.** Surfaced by the Track D worker session implementing SPEC §8's Gamemaker statistics
(D-050 fleet), escalated by the integrator as one of five items requiring ratification, and
delegated back by the user ("your strongest recommendation") on 2026-08-05. Recorded in full at
DECISIONS D-057. The original §2 text above is unchanged, per this document's own rule that
pre-registration is amended by dated addition and never by edit.

## Amendment 4 — 2026-08-09 — Adopt the measured D1 microstructure parameters (spread and σ) in place of the pre-registered guesses

§3's original text is unchanged, per this document's own rule. §3 says: "Costs may be made MORE
conservative at any time; making them LESS conservative requires an amendment with justification
independent of any strategy's performance."

**What changes.** The D1 cost model's pre-registered guesses for `spread_bps_median`,
`spread_bps_std` (all three symbols) and `sigma_daily` (BTC-USD, SOL-USD) are replaced by the
values measured from our own recorded Kraken order books and trades (`fixtures/real/`, D-096;
calibration methodology and outage-aware estimators per PR #68 / DECISIONS D-102). These
measurements are LESS conservative than the guesses — the recorded spreads are far tighter (e.g.
BTC-USD median ≈ 0.015 bps vs the guessed 2.0 bps) — which is precisely why the calibrating worker
withheld them pending this amendment rather than applying them on its own authority.

**Justification, independent of any strategy's performance — the only kind §3 accepts.** No
strategy has ever been evaluated under either parameter set: the trial counter shows the sweeps to
date are harness-acceptance runs on synthetic data, so there exists no strategy whose verdict this
change could rescue, and no backtest that motivated it. The justification is purely metrological:
the guesses were placeholders written before any data existed; the measurements come from ~74k-195k
reconstructed book states per symbol of our own venue-local recording — the exact quantity §3's
D1 clause says slippage must come from ("recorded-L2 fill simulation — never a flat assumption").
Keeping a guess we have measured to be wrong by two orders of magnitude is not conservatism, it is
a different model of the world, and one we now know to be false. Conservatism against fill-model
optimism is retained where it belongs: the queue-position fill model (Track X) bounds fill
assumptions structurally, and the adverse-selection term remains a deliberately pessimistic guess
until measured from our own live fills, exactly as §3 prescribes.

**Bounds on this amendment.** (1) It adopts measurements from the D-096 fixture window only;
future re-calibrations from longer windows are new dated amendments or, once live, follow §3's
own live-fill recalibration clause. (2) `tod_spread_mult` stays at its flat guess — it was
honestly NOT ESTIMABLE from the fixture's 4-of-24 covered hours and this amendment does not
invent it. (3) The paired median/std ship from the same window together, per the calibrator's
lockstep rule. (4) Applying the values is mechanical (re-run `costs.calibration_report` with
withheld-by-§3 values now permitted) and lands as an ordinary reviewed PR; this amendment is the
authorization, not the application.

**Provenance.** Measured by the Track V worker session (#68), which surfaced the conflict and
declined to author this amendment itself; drafted by the integrator; **approved explicitly by the
operator in-session, 2026-08-09** ("approve the track v / rules 3 amendment stuff"). Recorded at
DECISIONS D-104.

## Amendment 5 — 2026-08-09 — Rescind Amendment 4's spread adoption for BTC-USD and ETH-USD: the measuring instrument was broken for those two symbols

Amendment 4's text is unchanged, per this document's own rule. This amendment partially rescinds
its *application*: the measured `spread_bps_median`/`spread_bps_std` pair reverts to the
pre-registered guesses on **BTC-USD (2.0 / 1.5 bps) and ETH-USD (3.0 / 2.0 bps)**. SOL-USD keeps
its measured pair. Every other Amendment 4 adoption (`sigma_daily` on BTC/SOL) stands — those are
measured from the **trades** stream, which the defect below does not touch.

**Why.** The fill-simulation validation (Track AY, PR #96; integrator-reproduced; DECISIONS
D-114) proved the recorded `book_l2` stream is depth-capped at 3 levels with no removal events,
so long book reconstructions accumulate stale price levels and cross. On this corrupted
reconstruction the spread calibrator silently discarded **95% of BTC-USD samples (9 of 200
survive) and 98.5% of ETH-USD (3 of 200)** — and the survivors are not a random sample (they
cluster just after snapshots). Amendment 4's justification was metrological: "the measurements
come from our own recording." That justification fails for these two symbols because the
instrument itself was broken — nine unrepresentative samples are not a measurement, and the
error's direction (BTC ~130× cheaper than the guess) flatters every backtest, which is exactly
the failure mode §3's ratchet exists to prevent. SOL-USD's reconstruction was independently
validated coherent (98.4% clean; the fill model reproduces 248 real orders on it to
floating-point noise), so its measurement stands.

**Direction note.** This revert RAISES modelled cost, which §3 permits at any time without
amendment; it is recorded as a dated amendment anyway because it rescinds part of a prior
amendment's application and the paper must be able to cite the full chain.

**Bounds.** (1) The reverted guesses are placeholders, again — they are re-replaced only by a
recalibration measured AFTER the recorder book-depth fix (turning-point Lane B4), and only once
the AY validation harness scores the reconstruction VALIDATED on the symbol being adopted. That
recalibration applies under Amendment 4's existing authorization; it needs no new amendment,
only the VALIDATED precondition added here. (2) The (median, std) pair still moves in lockstep.
(3) The spread-calibrator's silent crossed-state drop is made loud in the same change (dropped
counts reported); any future calibration in which fewer than half the sampled states survive is
NOT adoptable regardless of direction.

**Provenance.** Defect found by Track AY (#96), consequence measured by the same track, revert
recommended by the integrator (D-114), **approved explicitly by the operator in-session,
2026-08-09** ("approve"). Recorded at DECISIONS D-117.


## Amendment 6 — 2026-09-06 — Add H11 (passive liquidity provision, Kraken spot) and H12 (binary-market making, Kalshi) to the pre-registered slate

**Status: BINDING.** Registered BEFORE any related data analysis begins: no market-making
backtest, sweep, or exploratory read has been run on any district as of this commit, and the
`microstructure` family's trial count stands at its pre-H11 value. §4's original text is
unedited; Amendment 1 extended the slate to ten; this amendment extends it to twelve.
**Authorization:** operator, in-session 2026-09-06 ("explicit permission to rewrite any
conditions, rules, guidelines, plans … if it is better, add it"); recorded at DECISIONS
D-129/D-130. **Provenance of the ideas:** hummingbot (Apache-2.0; pure / Avellaneda–Stoikov
market-making controllers) and rodlaf/kalshimarketmaker (MIT; Avellaneda–Stoikov quoting on
Kalshi binaries) — both reviewed in `docs/resource-review-2026-09-06.md`, both **rejected as
software** (second execution paths, no validation layer) and **adopted as hypotheses**.

| id | hypothesis | district | mechanism (who pays us and why they keep paying) | predicted sign / kill criterion |
|---|---|---|---|---|
| H11 | Passive liquidity provision on Kraken spot BTC/ETH/SOL-USD: two-sided, maker-only, inventory-skewed quotes (Avellaneda–Stoikov reservation price) | D1 | Impatient takers pay the half-spread for immediacy; the maker earns it net of adverse selection (informed flow that moves the mid after the fill) and the venue maker fee. Who keeps paying: market orders that need immediacy and cannot wait | **Predicted: net NEGATIVE at the entry fee tier** (25 bps maker fee against 1–3 bps spreads). The pre-registered destination is therefore the **Cryochamber**, with predicates `maker_fee_bps <= median_spread_bps_30d - adverse_selection_bps_10s` and `fill_rate_at_displayed_size_30d >= 0.5`, every term measured from our own recording (`costs/adverse.py`, `costs/calibrate.py`) and never tuned. **Graveyard** if adverse selection alone exceeds the captured half-spread at ZERO fee (no edge at any tier). §2's bars apply in full if the cost gate is ever passed |
| H12 | Binary-market making on Kalshi economic contracts (CPI, Fed, rates, GDP): two-sided resting quotes with per-market inventory caps and a pre-registered blackout window around scheduled releases | D3 | Retail takers pay taker fee plus spread for immediacy on binaries; makers pay at most ~25% of the taker fee (zero on some markets). Adverse selection concentrates around scheduled information, so quoting is withdrawn in the blackout and the counterparty is uninformed flow. Who keeps paying: takers expressing views between releases | **Predicted: POSITIVE net spread capture outside blackout windows**; null (adverse selection outside windows still exceeds spread net of fee) is the expected-and-publishable alternative. Kill: DSR < 0.80 at family+district N; PBO > 0.50; markout at +60s exceeds the captured half-spread; fill rate at displayed size < 0.5; any positive result that depends on fills inside a blackout window is `leakage` → Graveyard |

**Binding constraints (must appear verbatim in both manifests):**
1. §3's D3 fill rule governs H12 literally: a resting order is credited a fill only when recorded
   trades at its price, between two poller snapshots, exceed the queue ahead of it (FIFO,
   back-of-level join, per `costs/maker.py`) — displayed size or better, never more. The poller's
   1–5 minute cadence makes this coarse; every documented assumption errs against the strategy.
2. Both are `family: microstructure` and spend trials in that scope. H12's blackout widths and
   H11's quote parameters are pre-committed in the manifests before the first Arena run and
   varied only through the registered sweep harness (every cell a trial).
3. The Arena charges the Kalshi maker fee on every market until per-market schedule data says
   otherwise (§3: costs may be made MORE conservative at any time).
4. Neither hypothesis may be evaluated on data recorded after its own registration (§1 forward
   holdout). Market-making tributes are not exempt because they "only quote".
5. H11's Cryochamber entry, if it occurs, is a measurement of the venue's fee tier, not of the
   idea: the Warden evaluates its predicates nightly like any other, and revival is re-entry
   (§9 of SPEC), never resurrection.

## Amendment 7 — 2026-09-16 — D3 fills credited from backfilled top-of-book history, for hold-to-settlement tributes only

Approved by the operator in-session on 2026-09-16 ("Amendment: approve"), as drafted in
`docs/rules-amendment-7-draft.md` (D-174 states what the backfill licenses and why this
amendment was needed at all).

§3's D3 rule — "fill only at displayed size or better" — assumes the order book, which our own
recorder captures with size at each level. Kalshi's history endpoints (D-174) serve every past
market's outcome, every trade, and 1-minute candles carrying the best bid and ask, but never
the book's depth. Without this amendment a run priced from that history cannot show displayed
size and so is not a valid gauntlet run; with it, the following and nothing more is licensed:

1. **Scope.** Only a District 3 tribute whose exit is settlement — no stop, no take-profit, no
   early exit (T-0008 and any sibling with that structure). H12 (market making) is excluded:
   quoting needs the book, full stop. A candle never stands in for a stop-loss fill.
2. **Entry.** Over the backfilled `kalshi_candles` channel, a YES buy at time *t* fills at the
   **YES ask close of the 1-minute bucket containing *t*, plus 1 cent**, for **at most 1
   contract per market**, and only when that bucket shows a non-null ask. A bucket with no ask
   is no fill. The 1-cent surcharge and the 1-contract cap stand in for the depth the candle
   does not show; either may be made MORE conservative at any time, and making either LESS
   conservative requires a further amendment justified independently of any strategy's
   performance (§3's own rule).
3. **Settlement and fees.** Settlement is credited from `kalshi_resolutions_hist` at the venue's
   settlement price; the fee is Kalshi's published schedule at the fill price (§3, unchanged).
4. **Validation before capital.** Before any such tribute graduates to live capital, the fill
   assumption must be validated against our own recorded `kalshi_book` over at least 500
   entries: the recorded ask at the entry minute must have been at or below the credited price
   with displayed size ≥ 1 in at least 95% of them. Otherwise the assumption is revised upward
   and the run is repeated as a new trial against the counter.
5. **Untouched.** §1 (holdout), §2 (statistical bars), every kill criterion, and the two-timestamp
   rule. Backfilled rows are on the venue's clock and carry no polling latency (D-174); a study
   on them sees quotes up to one poll cadence before a live poller would, which is one more
   reason clause 4 exists.
