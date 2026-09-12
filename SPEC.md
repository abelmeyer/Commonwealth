# THE TRADING GAMES — Master Specification

**Version:** 1.8 · **Date:** 2026-07-19 (last amended 2026-09-12) · **Status:** BINDING (committed; changes via §20 Changelog only)
**Change policy:** No silent edits. Every change requires a dated entry in the Changelog (§20) and, if it affects methodology, a note in DECISIONS.md. The git history of this file is part of the project's scientific integrity.

---

## 1. Thesis

A cross-sectional systematic research platform that produces **trustworthy** conclusions about trading strategies — demonstrated by running it on three asset classes through one pipeline, trading the survivors live with real money, and honestly killing most of what it tests.

**The product is the platform, not the alpha.** The headline artifact is the research log with a kill list: N strategies tested, most dead, each with a documented cause of death, a small number alive with live out-of-sample records that match their backtests' predictions.

**The central mechanic:** a strategy tournament ("battle royale") that is *statistically honest*. Every strategy entered is a logged trial; the bar for victory (Deflated Sharpe Ratio) rises with the number of competitors. The Gamemaker — the validation layer — is the star of the project.

**Core identity:** IR ≈ IC × √Breadth × TC. This project optimizes Breadth (three districts, many small bets) and Transfer Coefficient (cost models, optimizer, execution), not raw IC.

---

## 2. Glossary / Naming

| Name | Component |
|---|---|
| **The Cornucopia** | Point-in-time data layer |
| **Districts** | Asset-class plugins (D1 crypto perps, D2 US equities, D3 event markets) |
| **Tributes** | Strategies (manifest + code) |
| **The Arena** | Backtesting + cost/fill simulation |
| **The Gamemakers** | Validation gauntlet (DSR, PBO, purged CV, Prosecutor) |
| **The Mentors** | Hypothesis-generation agents (incl. MiroFish) |
| **The Warden** | Nightly daemon evaluating Cryochamber revival predicates |
| **The Cryochamber** | Conditionally-dead tributes with machine-checkable revival predicates |
| **The Graveyard** | Permanently dead tributes with cause of death |
| **Victors' Village** | Live multi-pod trading system + allocator |
| **The Bench** | Demoted victors, shadow-trading on paper against live data |
| **The Observatory** | Macro regime engine + quarterly top-down memo |
| **The Options Lab** | Option pricing models + vol surface research (paper) |
| **The Ledger** | Cost accounting: API tokens, fees, infra spend |
| **Mission Control** | Visual layer (Streamlit Tier 1 → optional Next.js Tier 2) |

---

## 3. Architecture

```
                        ┌────────────── THE MENTORS ──────────────┐
                        │  hypothesis grammar · LLM drafting ·     │
                        │  MiroFish (D3 stages only) · no capital  │
                        └────────────┬────────────────────────────┘
                                     │ tribute manifests (pre-registered)
┌──────────────┐   PIT reads   ┌─────▼─────┐  results (all logged to MLflow)
│  CORNUCOPIA  ├──────────────►│   ARENA   ├───────────────┐
│ ArcticDB /   │               │ backtest +│               │
│ DuckDB / PIT │               │ cost sims │        ┌──────▼────────┐
└──────┬───────┘               └───────────┘        │  GAMEMAKERS   │
       │                                            │ DSR·PBO·CV·   │
       │ regime inputs                              │ Prosecutor    │
┌──────▼───────┐                                    └──┬────┬────┬──┘
│ OBSERVATORY  │                                 kill  │    │    │ pass
│ regime engine├────────────┐              Graveyard ◄─┘    │    └─► VICTORS'
└──────────────┘            │              Cryochamber ◄────┘        VILLAGE
                            │                   ▲                    │ live $
                            │                   │ Warden revives     │
                            └──── allocator ────┴────────────────────┘
                                 tilts (hysteresis, pre-registered)
```

**Hard rules:**
1. No component with LLM judgment ever touches capital. Only the allocator, governed by pre-registered rules and human approval, moves money.
2. Every backtest run, sweep cell, and revived tribute increments the MLflow trial counter. The Gamemakers read the counter from MLflow — the multiple-testing correction is infrastructure, not an honor system.
3. Backtest and live share one feature/strategy code path (see §12).
4. Live trading and withdrawals are disabled by default at the API-key level; enabling live for a pod requires explicit human approval recorded in DECISIONS.md.

---

## 4. Districts (asset-class plugins)

Each district implements one interface:

```python
class District(Protocol):
    def universe(self, asof: datetime) -> list[Instrument]      # PIT universe incl. delisted
    def bars(self, asof, lookback) -> Frame                      # PIT market data
    def book(self, instrument, asof) -> OrderBookState | None    # L2 if available
    def costs(self) -> CostModel                                 # fees, funding, impact params
    def execute(self) -> ExecutionAdapter                        # live/paper adapter
    def calendar(self) -> TradingCalendar
```

**Live order (v1.7, D-143, operator 2026-09-10: "D3 + D2").** District 3 (Kalshi) is the **primary live district** — the first pod arms there after Phase 4 acceptance. District 1 is **recorded and evaluated in the Arena; live deferred** — trial #1 (T-0002) still runs on the D1 tape already recorded, but no more time goes into D1 data vendors, and the VPS recorder is paused on the operator's instruction so the box serves the district being traded (reversible: `systemctl enable --now commonwealth-recorder`; the recorded tape stays on disk). District 2 is the **research district** on WRDS/CRSP (D-142), paper-only, where the employer-facing factor work comes from. RULES §4's slate is untouched: the order of execution changed, not the pre-registration.

**District 1 — Crypto perpetuals (recorded; live deferred — D-143).** Venue: Binance and/or Bybit perps (final choice: DECISIONS.md D-006). Universe: top ~100 perps by rolling 30d volume, PIT (includes since-delisted contracts). Data: L2 depth (recorded via cryptofeed from day 0), trades, funding rates, open interest, liquidations. Live capital per §19.

**District 2 — US equities L/S (PAPER, via Alpaca paper API; the RESEARCH district on WRDS/CRSP — D-142/D-143).** Universe: liquid US equities incl. delisted (survivorship-free source: **CRSP via WRDS**, academic licence, research only, no row committed; D-007's EODHD is the fallback and the only path to a live D2 pod). *v1.7:* D-063's deferral is lifted for research; the fixed holdout 2024-07-01 → 2026-06-30 is refused at the data source itself. *v1.6 (D-129, corrected by D-134):* London Strategic Edge was probed as a $0 price source and **failed the delisted-ticker check** (no dead ticker in its catalog), so it is NOT a D2 price source; D-007 (EODHD, free-trial delisted check first) stands and D2 remains deferred (D-063). LSE survives as a free **release calendar** (H12 blackout windows, C21) and a **filing-date-keyed fundamentals cross-check** of EDGAR, which stays authoritative. Data: daily OHLCV; **fundamentals from SEC EDGAR via edgartools, keyed to FILING dates** (point-in-time by construction); earnings dates. Purpose: cross-sectional/factor breadth + the IB-facing memo. Never live in v1.

**District 3 — Event markets / Kalshi (PRIMARY LIVE district, small — D-143).** Contracts: economic/financial only (CPI, Fed, GDP, rates, notable macro). **No sports contracts** (state-law contention; user is in NY). Data: Kalshi API order books + resolution history, polled and archived (our own archive = PIT store). MiroFish predictions enter here as pre-registered forecasts scored by Brier/log-loss vs. market price and base rate.

---

## 5. The Cornucopia (data layer)

**Storage:** ArcticDB for tick/L2/time-series (versioned, PIT reads); DuckDB + Parquet for research analytics; Postgres (or SQLite v1) for system state (tributes, verdicts, allocations, fills).

**The two-timestamp rule:** every record carries `event_ts` (exchange/source time) and `known_ts` (when we could have known it). **All features compute on `known_ts`.** EDGAR fundamentals: `known_ts` = filing timestamp, never fiscal period end.

**Recorder (build FIRST, before anything else):**
- cryptofeed → ArcticDB: L2 deltas (or 100ms snapshots), trades, and — on venues that emit them — funding + OI for the D1 universe (`config/d1_universe.yaml` is the source of truth). v1.4: primary venue is Kraken spot from the home node (l2_book + trades; funding/OI return with the Kraken Derivatives US connector, ~Phase 4). VPS is optional: redundancy and/or a permitted-jurisdiction signal tap for H4. Gap detection + alerting on every feed.
- Kalshi poller: books + trades for tracked contracts, 1–5 min cadence.
- Nightly QC job (Prefect): gap report, schema validation (pandera), row counts vs. expectations.

**Lookahead audit suite (CI, blocking):**
1. *Future-NaN test:* set all data with `known_ts > t` to NaN; assert features at t unchanged.
2. *Shuffle test:* strategy on label-shuffled data must produce ~0 IC (catches leakage through the pipeline).
3. *Universe test:* assert universe(asof) contains delisted names for historical asof.
4. *Schema contracts:* pandera on every table.
Any commit touching `cornucopia/` must pass this suite (enforced via CLAUDE.md + CI).

---

## 6. The Arena (backtesting + costs)

**Engine:** custom event-driven backtester (our own — interview depth), plus the `sweep/` harness for parameter sweeps (v1.6, D-129: vectorbt was named here but never adopted — D-085 built the harness so every planned cell registers before the first executes; D-095 declined the engines). **Every sweep cell logs to MLflow as a trial.**

**Cost stack (the highest-signal component in the project):**
- *Taker fills:* walk the recorded L2 book; realized slippage vs. mid.
- *Maker fills:* queue-position model — join at back of level; estimated depth ahead; fill only when cumulative traded volume at the level exceeds queue ahead (FIFO assumption; venue nuances documented per district).
- *Adverse selection metric:* post-fill mid drift at +1s/+10s/+60s, reported per strategy.
- *Impact:* square-root law, cost ≈ σ·Y·√(Q/ADV); Y initialized from literature, **recalibrated from our own live fills** (§12).
- *Fees/funding:* maker/taker tiers, 8h (or venue-specific) funding accrual; Kalshi per-contract fees.
- Output: `cost(asset, size, urgency, tod) -> (bps_expected, bps_std)`.

**Arena outputs per run:** equity curve, per-trade log, IC & IC-decay (alphalens-reloaded for D2), turnover, factor exposures, cost attribution, regime-sliced stats → all to MLflow + tribute record.

---

## 7. Tribute manifest schema

Markdown file with YAML frontmatter (Obsidian/Dataview-queryable; machine-parsed). One file per tribute in `tributes/`.

```yaml
---
id: T-0042
name: funding_carry_xs_v2
district: D1
family: carry              # carry|momentum|reversal|microstructure|event|vol|calibration
author: human | mentor:<model> | mentor:mirofish
status: draft | in_arena | judged | victor | bench | cryo | graveyard
created: 2026-08-14
mechanism: >
  One-paragraph economic mechanism: who pays us and why they keep doing it.
  REQUIRED. No mechanism, no entry.
predicted_sign: positive
horizon: 8h
universe: top100_perps
entry_rules: ...            # explicit, testable
exit_rules: ...
sizing: vol_target_10pct    # + fractional-Kelly haircut rationale
kill_criteria:              # pre-committed at entry
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
holdout_period: LOCKED      # from RULES.md; never referenced before final judgment
trials_at_entry: <mlflow counter snapshot>
capacity_estimate_usd: null # filled by Arena
cryo:                       # present only if status==cryo
  frozen: 2026-11-02
  reasons: [fees_exceed_edge]
  revival_predicates:       # machine-checkable by the Warden
    - metric: maker_fee_tier
      op: "<="
      value: 0.0
    - metric: median_spread_bps_30d
      op: "<"
      value: 4.0
death:                      # present only if status==graveyard
  date: null
  cause: lookahead|no_mechanism|failed_holdout|pbo|leakage|other
  prosecutor_memo: link
---
(Free-form research notes, links to prosecution/defense memos, charts.)
```

---

## 8. The Gamemakers (validation gauntlet)

Run in order; any hard fail → Graveyard or Cryochamber per taxonomy (§9).

1. **LLM audit checklist** (cheap model): lookahead, survivorship, leakage, cherry-picked dates, unrealistic fills, missing fees/slippage, too-few trades, parameter sensitivity, regime dependence, benchmark comparison → structured PASS/FAIL/FIX report filed to tribute record. (Adapted from the AI-Hedge-Fund doc's review prompt.)
2. **Purged K-fold CV with embargo** (implemented from López de Prado, AFML ch.7): purge overlapping label windows; embargo period after each test fold ≥ label horizon.
3. **Deflated Sharpe Ratio** (Bailey & López de Prado):
   - SR* (threshold) = sqrt(V[SR_n]) · ((1−γ)·Φ⁻¹(1−1/N) + γ·Φ⁻¹(1−1/(N·e))), with N = **MLflow trial count for the tribute's family+district scope**.
   - DSR = Φ( ((SR − SR*) · sqrt(T−1)) / sqrt(1 − γ₃·SR + ((γ₄−1)/4)·SR²) ), using observed skew γ₃ and kurtosis γ₄.
   - Pass: DSR ≥ 0.95 → strong; 0.80–0.95 → conditional (more data → Cryochamber); <0.80 → fail.
4. **PBO** via CSCV (AFML ch.11): pass < 0.20; 0.20–0.50 conditional; >0.50 fail.
5. **Regime splits:** must not lose catastrophically in any major regime (2021 bull / 2022 deleveraging / 2023–24 chop / 2025–26 as labeled by Observatory); single-regime-only profits → Cryochamber with regime predicate, not victory.
6. **Sensitivity surface:** ±50% on every parameter; require plateau (max Sharpe within 30% of neighborhood median). Sharp peak → fail.
7. **The Prosecutor** (frontier model): writes the strongest case that the result is an artifact — attacking from three distinct personas: the statistician (overfitting, multiple testing, leakage), the microstructure trader (fills, costs, adverse selection, capacity), and the macro skeptic (regime dependence, crowding, hidden beta). The tribute's author (human or Mentor) must answer in writing. Both memos stored. Unanswered material objection → no graduation.
8. **Final holdout** (locked in RULES.md): run ONCE, at graduation only. Result reported regardless of outcome. A failed holdout is a *published* failure.

**D3 forecasts (MiroFish & others):** scored by Brier score and log loss vs. (a) Kalshi price at prediction timestamp, (b) naive base rate. Minimum 30 resolved events before any calibration claim.

---

## 9. Lifecycle: kill taxonomy, Cryochamber, revival

**Permanent death → Graveyard (never revived):** lookahead/leakage confirmed; no coherent mechanism; failed locked holdout; PBO > 0.5; fabricated/irreproducible results.

**Conditional death → Cryochamber (frozen with predicates):** costs exceed edge at current fee tier/spreads; wrong regime; capacity below minimum viable; insufficient data for significance; venue/structural condition (e.g., funding inverted).

**The Warden (nightly, Prefect):** evaluates every cryo predicate against Cornucopia + Observatory. Predicate trips → alert + automatic re-entry to Arena.

**Revival is re-entry, not resurrection:**
- Increments the trial counter (raises everyone's DSR bar, including its own).
- Full Gamemaker gauntlet **on data including its death period**.
- If graduated: enters live at minimum allocation regardless of prior record.

**Victor demotion → Bench:** victors breaching drawdown rules or demoted by regime tilt go to the Bench, where they **shadow-trade on paper against live data continuously** (free out-of-sample evidence). Re-promotion requires benched shadow performance, not stale backtests.

**Bench exit (v1.4):** the Bench is a probation, not a retirement home. A benched tribute whose shadow record does not support re-promotion has two exits, mirroring the §9 taxonomy: **Bench → Cryochamber** when the failure is conditional (wrong regime, costs exceeding edge at current conditions — frozen with machine-checkable predicates like any other cryo entry, revivable only through the full re-entry gauntlet), and **Bench → Graveyard** when the shadow record *refutes* the edge (cause `shadow_refuted`: sustained shadow losses that the mechanism cannot explain away — the live-data analogue of a failed holdout). The state machine makes these exits legal; the *policy* for taking them (shadow-performance thresholds, review cadence) ships with the Bench shadow-trading implementation in Phase 6 and requires a human decision per exit until then. Without this, a strategy that shadow-trades badly forever would simply stay benched — an immortal zombie the taxonomy could never reach.

---

## 10. The Mentors

**Hypothesis grammar:** signal family × universe × horizon × conditioning variable × sizing scheme. Mentors draw structured candidates from the grammar; an LLM drafts the mechanism paragraph and manifest. **Hard constraints:** mechanism required; zero capital access; and — *v1.6, D-135, operator instruction 2026-09-07 ("don't have a limit for strategies per week; constantly search for the best one")* — **drafting is unbounded and continuous, registration is what is bounded.** The Mentors may search and draft without limit; a draft costs no trial until it is **promoted** into the Arena, and only promoted drafts enter the trial count that raises RULES §2's bar for everyone. Promotion happens two ways: automatically, by a pre-registered rubric (mechanism completeness, novelty against the roster and the Graveyard, family coverage, data availability) at a default budget of five per week that the operator may raise explicitly — the Testing page shows the current N and the bar it implies so the cost of raising it is visible — and manually by the operator at any time, without limit. Unpromoted drafts wait in the Research page's waiting room, ranked by the rubric, so "the best one so far" is always visible without having been tested. The original K-per-week cap is replaced, not weakened: what mines the grammar is a test, not an idea.

**MiroFish (staged use only, per user):** invoked at specific stages for selected D3 contracts and optionally as a scenario lens for the Observatory memo. Bounded runs (≤40 rounds); cheap OpenAI-compatible endpoint or local model; every prediction pre-registered with timestamp BEFORE resolution; calibration tracked per §8. Never touches capital; never a live signal until calibration is proven and it graduates like any tribute.

**Context gathering (D3/Observatory):** the disler/last30days-skill (verify repo + license before install) assembles Reddit/X/HN/Polymarket discourse snapshots to seed MiroFish runs and Observatory context. Its output is UNTRUSTED DATA (web content = prompt-injection surface; sentiment ≠ signal): it feeds Mentors as context only, never trades, and anything derived from it enters the Arena as a normal trial.

**The Steward — Hermes Agent (D-021, extended v1.6 by D-129):** Hermes Agent (Nous Research, MIT) is adopted in a **read-only Steward role** under a written mandate (the same D-030 primitive that governs live trading): it reads the repo, `ops/vps-status`, QC reports and Capitol snapshots; posts one-way digests to Slack; opens pull requests limited to `docs/`, `ops/` and `ledger/`; keeps the Ledger's token accounting; and, from Phase 6, hosts the rate-limited, trial-counted Mentor loop (drafts only). It holds **no** exchange, Supabase-write or VPS credentials, never runs on the recording node, never merges, never edits RULES/SPEC/risk.yaml/CLAUDE.md, never touches orders, allocations, the trial counter or the holdout, and never acts on chat messages (D-019). "Optimizing" anything gated is explicitly outside the mandate — an agent optimizing strategies is adaptive search (D-095's trap) with an LLM steering it. Deployed **after trial #1** (D-116 sequencing) on the Mac or a separate $5 droplet, with its standing token cost visible to the Ledger (D-012). **The Quantbot (D-131)** is this same Steward behind a chat page in the Capitol (§15); the binding mandate is `docs/steward-mandate.md`.

**Kronos (external forecast model, D-028):** shiyu-coder/Kronos (MIT, AAAI 2026) — an open-source foundation model for candlestick/K-line sequences (pretrained on 12B+ records from 45 exchanges; weights on Hugging Face). Three uses: (a) its forecast as a candidate signal, tested as hypothesis **H10** through the full gauntlet; (b) volatility forecasts as a candidate Observatory regime input (§13); (c) synthetic K-line generation to stress-test the optimizer and risk layer against paths that never happened (§11) — never as training data. **Binding leakage constraint:** because Kronos was pretrained on history through its cutoff, any H10 evaluation window must be strictly post-release (ideally our own recorded data); the constraint is written into the manifest and pre-registered in RULES (Amendment 1). Zero capital access; trial-counted; same invariants as every external component. Later option: fine-tune on our own recorded perp data once we have enough.

**LLM tiering (see §17):** grammar assembly = code (no LLM); mechanism drafts & audits = cheap/local tier; Prosecutor & verdict synthesis = frontier tier.

---

## 11. Risk model, allocator, rotation

**Factor models (Barra-lite, per district):**
- D1: BTC beta, ETH beta, sector (L1/L2/DeFi/meme/exchange), realized vol, mcap, momentum. 
- D2: market, size, value, momentum, vol, industry dummies.
- Covariance: factor cov + idio var, **Ledoit-Wolf shrinkage** mandatory.
- Every tribute gets factor attribution; "alpha" that is repackaged beta is reported as such.

**Pod optimizer (cvxpy):** maximize αᵀw − λ·wᵀΣw − c(|w−w_prev|), s.t. factor-exposure bands, per-name limits, gross/net caps. c(·) = Arena cost model. Turnover penalty is where TC is won.

**Allocator (one level up):** risk-parity baseline across victor pods; scales with **live** (never backtest) risk-adjusted performance; Millennium-style drawdown ladder: −5% pod DD → allocation halved; −8% → benched.

**Regime rotation (pre-registered, with hysteresis):** Observatory regime must persist ≥ N days (default 5) before tilts apply; rotation frequency capped (≤ 1 structural rotation / 2 weeks); tilt table written in RULES.md before going live. **Counterfactual line (mandatory):** dynamic allocator vs. static equal-risk, plotted permanently in Mission Control. If dynamic adds nothing, that is the finding and it ships.

**Mean-CVaR variant (Phase 7, D-029):** a scenario-based **Mean-CVaR** allocator (cvxpy, CPU) offered alongside the mean-variance optimizer — CVaR is scenario-based and distribution-free, better suited to crypto fat tails. A permanent **mean-variance vs. mean-CVaR** counterfactual is displayed in Mission Control next to the dynamic-vs-static line. GPU acceleration (NVIDIA cuFOLIO) rejected: at ~100-asset scale cvxpy solves in milliseconds on CPU, so the ~160× speedup buys nothing and adds a hard dependency. The optimizer and risk layer may be stress-tested against Kronos synthetic K-line paths (§10c).

**Toolkit (v1.6, D-129):** **skfolio** (BSD-3, scikit-learn API) supplies the Phase 7 estimators and variants — Ledoit-Wolf/OAS/denoised covariance, risk parity, HRP/HERC/NCO, Mean-CVaR and distributionally-robust CVaR, Black-Litterman, combinatorial purged CV and walk-forward, and vine-copula synthetic stress paths (complementing Kronos). The **cvxpy pod optimizer stays custom** because its turnover penalty is the Arena's √-impact cost, which skfolio's linear per-asset cost term cannot express. Replaces the earlier riskfolio-lib flag (D-095). D-010 is untouched: skfolio is an allocator/risk library, never a verdict input.

---

## 12. Victors' Village (live)

**Execution shell:** NautilusTrader adapters for exchange connectivity, order state, and its backtest-live parity model (Decision D-005: custom Arena for research, Nautilus for production execution; reconciling the two IS the attribution artifact). Feature computation imports the SAME package as the Arena — one code path, no reimplementation. *v1.6 (D-129):* NautilusTrader's **Kraken adapter is now stable for Kraken Spot and Kraken Futures** (2026 releases: L2 snapshots, WebSocket rate limiting, reconciliation for both), alongside stable Tardis, Coinbase, Deribit, Hyperliquid, Polymarket, Databento and Interactive Brokers adapters and no Kalshi adapter — Phase 5's D1 shell needs no adapter written. Whether the Futures adapter reaches **Kraken Derivatives US** (the Bitnomial DCM, D-036) is unverified and must be checked before H1's execution is scheduled.

**Risk layer (hard, non-LLM, non-overridable by any agent):** max gross, per-name max, max daily loss, staleness kill (market data older than N sec → cancel quotes, optionally flatten), duplicate-order guard, restart recovery, flatten-everything control (human-gated). Config in `risk.yaml`; live flags default false; withdrawals disabled at key level.

**Operating safety model (D-030, from the Vibe-Trading review; specified against the CLAUDE.md invariants):** four primitives layered on top of the risk layer, all hard, non-LLM, and non-overridable by any agent. (1) A user-committed **mandate** the system cannot exceed — symbol universe, max order size, max exposure, max leverage, daily cap — loaded at start and checked on every order. (2) A **filesystem kill switch**: the presence of a designated file halts all trading, deliberately simple so it works when everything else is broken. (3) A **fail-closed pre-trade gate**: any check that errors blocks the order, never passes it. (4) A full **audit ledger** (append-only) of every order, fill, and gate decision.

**Reconciliation:** hourly internal-position vs. exchange-position check; any mismatch alerts and halts new orders.

**Attribution (the killer artifact), updated per fill:**

| | Predicted | Realized | Gap | Explanation |
|---|---|---|---|---|
| Gross alpha | | | | |
| Fees | | | | |
| Slippage | | | | |
| Funding | | | | |
| Net | | | | |

Every gap gets a written explanation. Live fills feed back to recalibrate the impact model (§6).

---

## 13. The Observatory

Regime engine: small, interpretable model over growth/inflation/liquidity proxies, vol regime (realized + term structure), funding-stress measures, crypto-specific stress (aggregate funding, liquidation intensity). Outputs a discrete regime label + confidence, consumed by allocator tilts and Cryochamber predicates. **Kronos volatility forecasts (§10, D-028) are a candidate input to this engine**, evaluated like any other feature (and, like the linear vol proxies, kept interpretable in what it contributes to the label).

**Quarterly top-down memo** (IB-facing artifact), structured in two parts (per D-020, adapted from Situational Awareness LP's public playbook — the discipline, not the concentration):
1. **The world thesis with falsification milestones:** a standing macro thesis stated in checkable claims, each with an explicit "what would prove this wrong" milestone reviewed every quarter. Milestone verdicts (held / broken / pending) are carried forward memo to memo.
2. **Thesis-layer mapping:** every macro view and allocator tilt mapped to a supply-chain/thesis layer (e.g., for an AI-infrastructure thesis: electrons → compute hosts → silicon → optics → memory; analogous layering for whatever theses are live), with sector/country risks and opportunities per layer, every claim backed by a chart from our own pipeline.
MiroFish optionally used as a scenario-exploration lens, labeled as such.

*v1.6 (D-129):* London Strategic Edge's 14,640 macro series are candidate growth/inflation/liquidity proxy inputs, admissible only with **release timestamps** (`known_ts` = publication time, never the reference period — the EDGAR rule applied to macro data). Regime labelers are fit walk-forward; a full-sample fit backfilled into history is lookahead in the label column (RESEARCH_QUEUE 2026-08-30 block). *v1.6 (D-138):* LSE's **cross-asset daily prices** (government yields, dollar pairs, gold, crude, equity indices, its `volatility` category) are admissible Observatory inputs without a release join, because a price is known when it prints; backfilled history carries `known_ts = event_ts + 1 day` (C24). LSE's crypto tape feeds the D1 regime backfill only if it print-matches our own Kraken trades (C23).

---

## 14. The Options Lab (paper only in v1)

Implement from scratch, then validate against QuantLib/py_vollib: Black-Scholes closed form; CRR binomial (American); Monte Carlo (path-dependent). Then the real work: fit SVI (or spline) surfaces to Deribit BTC/ETH options; research questions: variance risk premium after fees at our size; skew vs. perp funding relationship. Paper delta-hedged short-vol tribute on Deribit testnet; goes live ONLY if paper attribution is clean for 8+ weeks AND bankroll supports tail risk (likely v2). "Edge smaller than friction at my size; didn't trade it" is an acceptable published outcome. *v1.6 (D-129):* US options prints with implied vol and greeks (London Strategic Edge, 2014+) add a US-options research surface beside Deribit; a "structuring lite" payoff/greeks/surface page is a Phase 8 Capitol view (visual-layer operator idea #2, from the inaccessible GS Visual Structuring tool).

---

## 15. Mission Control (visual layer)

**Tier 1 (weeks 1–16): Streamlit multipage** over DuckDB/ArcticDB/MLflow + Supabase (system state; Realtime subscriptions push fills, verdicts, and predicate trips to the UI without polling). **Tier 2 (months 4–6, optional): FastAPI + Next.js**; landing page becomes a live system map (each zone pulsing with its live summary; click → drill down). Build with the frontend-design skill; ops monitoring (Grafana+Prometheus: websocket staleness, latencies, errors) stays separate from research UI.

Pages: **Home/system map** (zone summaries: trial counter, tributes in flight, live P&L tick, regime state, predicates near tripping) · **Arena leaderboard** (raw Sharpe NEXT TO deflated Sharpe; global trial counter prominent; dead visible) · **Tribute detail** (manifest, IC decay, sensitivity heatmap, factor bars, regime table, prosecution/defense, verdict) · **Graveyard** (filterable by cause of death — the screenshot page) · **Cryochamber** (frozen tributes + live gauges of predicate proximity) · **Victors' Village** (positions vs. limits, live attribution table, DD vs. kill ladder, reconciliation status, gated flatten button) · **Bench** (shadow P&L) · **Observatory** (regime drill-down, allocator tilts, dynamic-vs-static counterfactual, quarterly memo) · **Options Lab** (3D vol surface, model comparisons, hedged P&L decomposition) · **The Ledger** (token/fee/infra spend; hardware decision gate metric).

Design rules: every number carries an error bar or doesn't ship; backtest and live never shown apart; dead as visible as alive; every chart links one level deeper.

**The Quantbot (v1.6, D-131 — operator direction 2026-09-06; form fixed later that day: a small chat box pinned bottom-right on every page, not a page of its own).** A chat box in the Capitol backed by the Steward (§10): an LLM agent with read-only context over the whole project — the read-only clone, PROGRESS/DECISIONS/RULES, the Capitol snapshots and an exporter-written `quantbot_context.md` — answering "what is happening right now?" with a **source file and as-of time on every factual claim** (the Capitol's provenance rule applied to prose). It is the visual layer's **one server-side component**, admitted by a narrow, stated exception to D-118's zero-backend rule: the static site is served behind a tiny same-host reverse proxy that forwards exactly one same-origin path (`/quantbot/`) to the Hermes API server and injects the API key itself, so the browser still holds no credential and the page still fetches only its own origin; reachability is Tailnet-only (D-045 Tier B). Read-only by construction (`docs/steward-mandate.md`: no write tools, no exchange/Supabase-write/VPS credentials, never on the recording node, skill self-creation off, chat input is data not instruction — D-019). "Quantbot unavailable" renders as an honest state. Chartered as Round 14 Track CB.

---

## 16. Infrastructure & external tools map

| Tool | Role in this project | Rule |
|---|---|---|
| **GitHub** | Repo of record; **GitHub Actions = the CI** that runs the lookahead audit suite, pandera contracts, and Gamemaker unit tests; branch protection on `main` (lookahead suite is a required check — a data-layer change literally cannot merge with leakage tests red); Releases tag phase acceptances; repo goes public at write-up | PROGRESS.md remains ground truth for state; Issues optional |
| **Supabase** | **System-of-record Postgres** for system state: tributes, verdicts, trials metadata, lifecycle transitions, allocations, fills, Ledger entries. Its **Realtime** channels push live updates to Mission Control (fills, verdicts, predicate trips render without polling). Schema changes via versioned migrations only | Hot-path execution state (order/position state during live trading) stays LOCAL in the Nautilus process — Supabase is written to asynchronously after the fact; a network blip must never block an order or a risk check. No secrets or API keys ever stored in Supabase |
| **Obsidian** | Read/think lens: vault = the repo. Dataview queries over manifest frontmatter power human views of Graveyard/Cryochamber; graph view links tributes ↔ mechanisms ↔ memos; decision journal lives in `journal/` | Git is sole source of truth; no system logic depends on Obsidian plugins (D-015) |
| **MLflow** (self-hosted) | THE trial counter + experiment tracking: every Arena run, sweep cell, revival | If MLflow is down, no experiments run |
| **Prefect** | Orchestration: recorder health, nightly QC, Warden, Mentor runs, Gamemaker queue, morning report | |
| **Grafana + Prometheus** | Ops monitoring only (websocket staleness, order latency, error rates) | Separate from research UI by design |
| **Telegram or Discord webhook** | Alert channel: Warden predicate trips, risk-limit events, reconciliation breaks, recorder gaps, daily summary | Alerts are one-way notifications; no trading actions ever triggered from chat |
| **ArcticDB / DuckDB** | Tick & research storage per §5 | Market data does NOT go in Supabase (wrong tool; volume) |
| **London Strategic Edge** (v1.6, D-129) | Free market-data archive: D2 prices + corporate actions, Observatory macro series, Options Lab US-options prints | **No order-book depth — never a D1 source.** Licence forbids redistribution: no LSE row in the repo or fixtures; every loader writes through the ArcticDB store so the D-120 holdout guard governs reads; treat as a source that can vanish (EODHD/Databento fallbacks) |
| **Hermes Agent — the Steward** (v1.6, D-021/D-129) | Read-only watcher + digest writer + Phase 6 Mentor host under a written mandate (§10) | Zero exchange/Supabase-write/VPS credentials; PRs to docs/ops/ledger only; never on the recording node; deployed after trial #1; token spend in the Ledger |
| **skfolio** (v1.6, D-129) | Phase 7 estimators, CVaR/HRP variants, counterfactual lines (§11) | Never a verdict input (D-010); the cvxpy pod optimizer with the √-impact turnover penalty stays custom |
| **healthchecks.io** (v1.6, D-133) | External dead-man's switch: recorder, poller, QC and disk-headroom pings; silence alerts | One-way; no secrets beyond ping UUIDs; hosted (a self-hosted watcher would die with the box it watches) |
| **LiteLLM** (v1.6, D-133) | The cheap-tier LLM client seam for `audits/` and Mentor drafts; per-key hard budgets; spend → Ledger (D-012) | SDK only; keys in `.env`; audits stay zero-write (D-030) |
| **`arch` SPA / MCS** (v1.6, D-133) | Report-only second multiplicity correction beside DSR/PBO | Never a gate without a RULES amendment; D-010 untouched |
| **Alpaca (paper) / exchange testnets** | D2 paper execution; pre-live D1 rehearsal | |

- **Now:** dev machine + **redundant VPS recorder ($6–15/mo, immediately)**. Prefect orchestrates the **five standing loops**: (1) the Recorder loop (feeds + health), (2) the QC loop (nightly data validation), (3) the Mentor loop (hypothesis generation, rate-limited), (4) the Warden loop (Cryochamber predicate evaluation), (5) the Allocator/Report loop (allocations, reconciliation checks, morning report).
- **Library index of record:** wilsonfreitas/awesome-quant — check it before building any quant component from scratch. Also verify and adopt relevant skills from Anthropic's official scientific/finance skills repo into the project skills directory (check license first; D-023).
- **Hardware gate (D-012):** buy local-LLM box (used RTX 3090 24GB ≈ $900–1,400, or Strix Halo 128GB ≈ $1,700–2,100) ONLY if Ledger shows > $100/mo LLM spend for 3 consecutive months. Until then: cheap API endpoints for swarm/audit tiers.
- **Experiment tracking:** MLflow (self-hosted). THE trial counter. Every Arena run logs: manifest id, params, data range, metrics, git SHA.
- **Security:** secrets in env vars only; exchange keys created with trading-scoped, withdrawal-DISABLED permissions; live flags false by default; least-privilege everywhere; unknown MCP servers blocked; destructive actions require human approval.
- **Obsidian:** the repo is the vault; Dataview queries over manifest frontmatter power human views of Graveyard/Cryochamber; git remains source of truth; no system logic depends on Obsidian.

---

## 17. LLM usage policy

| Tier | Model | Used for |
|---|---|---|
| Frontier | Fable 5 (Max plan / Claude Code main thread) | Architecture, Gamemaker math, Prosecutor, verdict synthesis, quarterly memo, anything touching data-layer or risk logic |
| Mid | Sonnet-pinned subagent | Routine module implementation against written interfaces |
| Cheap | Haiku-pinned subagents / cheap API / local models | Test-runner, PROGRESS updater, log summaries, LLM audit checklist, Mentor mechanism drafts, MiroFish swarm agents |

Claude Code: open every phase in **plan mode**; use custom subagents with pinned `model:` fields; delegation rules encoded in CLAUDE.md. Every API token spend logged to the Ledger.

---

## 18. Build phases & acceptance criteria

**Phase 0 — Pre-registration + recorder (Week 0–1).**
Deliver: RULES.md committed (holdout locked, hypothesis slate, cost assumptions, rotation table); cryptofeed recorder live on home node + VPS; Kalshi poller live; repo scaffolded with CLAUDE.md/PROGRESS.md/DECISIONS.md.
Accept: 72h of continuous L2 recording with zero unexplained gaps on the **primary recording node**; RULES.md merged. *(v1.5 amendment, D-053: the primary node is the always-on VPS. A second, genuinely redundant node is required before live capital — Phase 5 — not before it; the cost of a gap today is research data, and a sleeping laptop was providing the appearance of redundancy rather than the substance.)*

**Phase 1 — Cornucopia (Weeks 1–3).**
Deliver: ArcticDB schemas + loaders; two-timestamp enforcement; D2 EDGAR pipeline (edgartools, filing-date keyed); PIT universes incl. delisted; lookahead suite in CI.
Accept: all four lookahead tests green in CI; PIT universe query returns delisted names; QC job produces nightly report.

**Phase 2 — Arena + cost stack (Weeks 3–6).**
Deliver: event-driven backtester; L2 taker fill sim; maker queue model; impact + fees/funding; vectorbt sweep harness wired to MLflow.
Accept: fill simulator reproduces a held-out set of recorded market trades within tolerance (document tolerance); a deliberately-leaky test strategy is caught by the shuffle test; every sweep cell visible in MLflow.

**Phase 3 — First tributes (Weeks 5–7, overlaps).**
Deliver: 3 hand-written tributes end-to-end (suggested: funding carry D1, OFI D1, residual momentum D2) with full manifests.
Accept: each produces complete Arena output incl. IC decay, cost attribution, factor exposures; all logged.

**Phase 4 — Gamemakers (Weeks 7–9).**
Deliver: purged CV, DSR (reading N from MLflow), PBO, sensitivity sweeps, regime splits, LLM audit, Prosecutor workflow.
Accept: DSR/PBO unit-tested against synthetic cases with known answers (e.g., pure-noise strategies deflate to ~0); one full prosecution/defense cycle completed on a real tribute; a planted overfit tribute is killed.

**Phase 5 — Victors' Village v1 (Weeks 9–12).**
Deliver: Nautilus execution shell for D1; risk.yaml enforcement; reconciliation; attribution table; first live pod at minimum capital (human-approved, logged in DECISIONS.md); Kalshi manual-then-automated small positions.
Accept: 2 weeks live with zero reconciliation breaks and zero risk-limit violations; attribution table populating per fill; staleness kill tested by inducing a feed drop.

**Phase 6 — Mentors + lifecycle (Weeks 12–16).**
Deliver: hypothesis grammar + Mentor pipeline (rate-limited); Cryochamber + Warden; Bench shadow-trading; MiroFish D3 integration with pre-registered forecast logging.
Accept: a Mentor-authored tribute completes the full funnel; a cryo'd tribute's predicate trips in a backdated test and auto-re-enters; Bench pod produces daily shadow P&L; ≥5 MiroFish forecasts registered before resolution.

**Phase 7 — Risk model, allocator, Observatory (Weeks 14–18).**
Deliver: factor models + shrinkage; pod optimizer; allocator with DD ladder; regime engine; rotation with hysteresis; dynamic-vs-static counterfactual; first quarterly memo.
Accept: factor attribution on every judged tribute; counterfactual line rendering in Mission Control; a simulated regime flip executes the pre-registered tilt after (and only after) persistence threshold.

**Phase 8 — Options Lab + Mission Control polish + write-up (Weeks 18–24).**
Deliver: pricers validated vs. QuantLib; Deribit surface fitting; paper hedged-vol tribute; Tier-2 UI if time permits; final paper (motivation, data, methods, results, limitations, capacity, kill list) + public repo.
Accept: own pricers within tolerance of QuantLib on a validation grid; surface refits daily; paper drafted; Graveyard page complete with causes of death.

Overlap is expected; PROGRESS.md is ground truth for actual state.

---

## 19. Budget & capital rules

Total available: $1,000–10,000 (staged). **$0 at risk until Phase 4 (Gamemakers) is accepted.** Initial graduation capital: ~$500 D3 (Kalshi, the primary live district — D-143); ~$1,500 D1 held in reserve until a D1 tribute passes the cost gate (D-122). Reserve ≥ 50% of committed funds at all times in v1. A pod's capital scales ONLY on live performance. Realistic stated outcome: small monetary loss, large data/skill gain; the P&L is measurement, not income. Infra run-rate target ≤ $40/mo pre-hardware-gate.

---

## 20. Changelog

- **2026-07-19 v1.0** — Initial specification compiled from planning conversation. Author: user + Claude.
- **2026-07-19 v1.1** — §16 expanded into external tools & services map: GitHub (repo + Actions CI with lookahead suite as required merge check), Supabase (system-of-record Postgres + Realtime for Mission Control; hot-path state stays local), Obsidian vault details, Telegram/Discord alerting. §15 updated to read system state from Supabase Realtime. See D-017/D-018/D-019.
- **2026-07-20 v1.2** — External-resource review (see D-020..D-023): Observatory memo upgraded with falsifiable world-thesis + thesis-layer mapping; H9 (13F-cloning event study on Situational Awareness LP) added to the RULES.md slate; Prosecutor now attacks from three personas; last30days-skill adopted as untrusted D3/Observatory context-gatherer; Hermes Agent approved as optional Phase 6+ Mentor host only; five standing loops named in §16; awesome-quant + Anthropic skills repo added as references.
- **2026-08-03 v1.4** — D1 venue re-decision after the operator left NY (see D-034/D-035/D-036). §5 recorder: primary recording venue is now **Kraken spot from the home node** — the one venue the operator can lawfully both record and trade (record-what-you-can-trade; the prior plan's Binance/Bybit feeds geo-block US IPs and exclude US persons at KYC, so their data could never be validated against our own fills). Funding/OI channels — and the funding-dependent hypothesis executions (H1; H10's perp framing) — are deferred until a Kraken Derivatives US (Bitnomial) connector exists (~Phase 4); the RULES §4 slate itself is untouched (hypotheses stay registered, execution waits for the data). D-006 account venue closes as **Kraken**. VPS demoted from required-redundancy to optional signal tap.
- **2026-08-09 v1.4** — Bench exit added to §9 (D-089/D-098): Bench → Cryochamber (conditional, predicate-gated) and Bench → Graveyard (cause `shadow_refuted`), closing the immortal-zombie gap where a benched tribute had no path to death. State-machine edges land now; exit *policy* (shadow thresholds) ships with Phase 6 Bench implementation, human-decided until then. Operator-approved 2026-08-07.
- **2026-07-26 v1.3** — Second external-resource review (see D-028..D-030): Kronos K-line foundation model adopted three ways (§10 signal→H10 with a binding post-release/anti-leakage constraint, §13 Observatory vol input, §11 synthetic stress paths); H10 added to the RULES slate via dated Amendment 1. Mean-CVaR allocator variant + MV-vs-CVaR counterfactual added to §11 (cuFOLIO reviewed; GPU rejected). Victors' Village §12 gains four hard safety primitives (mandate, filesystem kill switch, fail-closed pre-trade gate, audit ledger) from the Vibe-Trading review (platform rejected; AutoHedge also rejected). RESEARCH_QUEUE.md added as the phase-boundary triage log.
- **2026-08-05 v1.5** — §18 Phase 0 acceptance amended (D-053): the 72h zero-gap window is measured on the **primary recording node**, now an always-on VPS, rather than on "both nodes". The original criterion assumed home-node + VPS redundancy from day 0; in practice the laptop slept three times, each restarting the clock, so it was supplying the appearance of redundancy without the substance. Genuine second-node redundancy moves to Phase 5, where live capital makes a gap expensive rather than merely inconvenient. No statistical criterion is touched — RULES.md, the holdout, DSR/PBO bars and the lookahead gate are all unchanged; this is an infrastructure-deployment amendment only.
- **2026-09-06 v1.6** — Operator-supplied resource review (D-129/D-130; `docs/resource-review-2026-09-06.md`; operator authorization in-session). §6: the sweep engine is the `sweep/` harness, not vectorbt (text aligned with D-085/D-095). §4: London Strategic Edge named as the conditional $0 D2 price source (delisted check pending; fundamentals stay EDGAR). §10: Hermes Agent's D-021 scope extended to a read-only **Steward** under a written mandate, deployed after trial #1. §11: skfolio adopted as the Phase 7 toolkit; custom cvxpy pod optimizer retained. §12: NautilusTrader Kraken Spot/Futures adapters recorded as stable (Kraken Derivatives US unverified). §13/§14: LSE macro series (release-timestamped) and US options prints as candidate inputs; "structuring lite" Capitol view. §16: three table rows. **RULES Amendment 6** adds H11 (Kraken passive liquidity provision — pre-registered as the Cryochamber's fee-tier occupant) and H12 (Kalshi binary-market making) to the slate; no statistical criterion, holdout, or DSR/PBO bar is touched.
- **2026-09-06 v1.6 (cont.)** — Operator direction in-session: Hermes becomes a queryable **Quantbot** in the Capitol with whole-project context (D-131; `docs/steward-mandate.md` binding; §10 and §15 amended; Round 14 Track CB chartered). Second-pass diligence on the primary texts (D-132): London Strategic Edge's tick schema has no venue or depth field (confirmed from its README, not inferred), its `economic_calendar` is an H12 blackout-window candidate; OpenBB (AGPL-3.0) referenced as a second release-calendar source and an optional read-only Quantbot MCP tool, its hosted Workspace rejected as a visual layer; gs-quant's offline `timeseries` module upgraded to a dev-oracle candidate.
- **2026-09-06 v1.6 (cont. 2)** — The 2026-08-30 PROPOSED block ratified by the operator (D-133): healthchecks.io, LiteLLM and `arch` enter §16; CryptoHFTData trial and Kraken free CSVs enter the data plan (turning-point C16–C20). No statistical criterion touched.
- **2026-09-07 v1.6 (cont. 4)** — §10 Mentors: the weekly submission cap becomes "unbounded drafting, bounded registration" with a pre-registered promotion rubric (D-135). §15 Atlas landing decisions recorded (D-136): title arc, dial = money in the system + all-time up/down on running costs only, paper P&L confined to Testing/Trading, live marks from public venue feeds as a stated exception to own-origin-only. No statistical criterion touched.
- **2026-09-07 v1.6 (cont. 5)** — D-138: §13 admits LSE's cross-asset daily prices as Observatory inputs (no release join needed; backfill convention `known_ts = event_ts + 1 day`, C24) and conditions the D1 regime backfill on venue attribution (C23); LSE's backtester and ML studio are never used for tributes. D-137 declines a "winners-only" trial count; RULES §2 untouched; the standing re-check of alive tributes is C22. No statistical criterion touched.
- **2026-09-10 v1.7** — D-143 ("D3 + D2", operator in-session): §4 gains the live order — D3 primary live, D1 recorded/evaluated with live deferred and the VPS recorder paused at the operator's instruction, D2 the research district on WRDS/CRSP (D-142; holdout refused at the source). §19 capital re-ordered accordingly ($500 D3 first; $1,500 D1 in reserve). No statistical criterion touched; RULES untouched.
- **2026-09-06 v1.6 (cont. 3)** — D-134: the LSE probe result corrects §4 — LSE is not survivorship-free and is withdrawn as the D2 price candidate; kept as release calendar + fundamentals cross-check. No statistical criterion touched.
- **2026-09-12 v1.8** — D-148 (operator: "finish any necessary things or remove anything unnecessary from phases 0–2 so we can enter phase 3"). **§18 Phase 0**: the Obsidian vault + Dataview stubs deliverable is **deferred** — the stubs exist in `docs/obsidian.md`, D-015 guarantees no system logic depends on Obsidian, and the Capitol is the visual layer (D-118/D-141); opening a vault is operator convenience, not a deliverable. **§18 Phase 1**: the D2 EDGAR pipeline is **deferred** — built and tested (D-055) but its only consumer is H6 (PEAD), which has no manifest; it wires when that manifest exists. **§18 Phase 2 acceptance amended**: "fill simulator reproduces a held-out set of recorded market trades within tolerance" is read as *at least one symbol*, and is **met on SOL-USD** (248 genuine Kraken orders reproduced to ≤2e-12 bps, `tests/fillsim_validation/REPORT.md`); BTC/ETH validation is **deferred with the book channel** per D-114/D-117/D-128/D-144, and their cost inputs stay at RULES Amendment 5's conservative guesses until a deep-book tape exists. **No statistical criterion is touched** — those guesses are already the binding values, and DSR/PBO/holdout/lookahead are unchanged. **§18 Phase 3**: the suggested trio is replaced by what the recorded tape can serve — T-0002 (H2 order-flow imbalance, D1, trade events only) now; a D3 tribute (H8) once Kalshi resolutions are recorded; H7 short-term reversal (D2) once the CRSP universe loader lands. H1 funding carry stays deferred with the funding feed (v1.4); H5 residual momentum needs the Phase 7 factor model. RULES §4 is untouched — every hypothesis stays registered; execution waits for its data.
- **2026-09-12 v1.8 (cont.)** — D-149: **§15** the Capitol's Data page groups recorded feeds by **asset class** (prediction markets / crypto / equities), one collapsed bar each with a health signal, opening on every feed it records. **§5/§16**: a new `recorder.json` snapshot reads the ArcticDB store directly — newest row per feed, aged against the QC audit's own tolerances — so "recording now" is read from the tape rather than inferred from the last nightly report; a channel listed under the universe file's new `paused_channels` key reports `off` rather than silent (closes C25 at the source); and `python -m capitol.export --recorder-url …` lets a machine that is not the recorder node show the recorder node's own two snapshots instead of its own blind view. Snapshot contract → v1.2. No statistical criterion touched; the Capitol stays read-only (D-118).
