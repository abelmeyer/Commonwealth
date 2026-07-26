# PROGRESS — The Trading Games

> Maintained by Claude Code at the end of EVERY session (see CLAUDE.md).
> This file is ground truth for project state. If it disagrees with memory, this file wins.

**Last updated:** 2026-07-26 (idea-integrity audit; docs v1.3 — D-028..D-030, H10, RESEARCH_QUEUE)
**Current phase:** Phase 0 — Pre-registration + recorder
**Overall status:** 🟡 Recorder code-complete; build gated on user account provisioning
**Test suite:** 31 passed, 3 skipped (lookahead #1–3 pending their Phase 1/2 subjects); run `./.venv/bin/python -m pytest`
**Live capital at risk:** $0 (locked until Phase 4 acceptance)

**Decisions locked 2026-07-21 (see DECISIONS D-024..D-026):**
- Alert channel = **Discord** (D-024, closes D-019).
- D1 recording = **both Binance + Bybit from day 0**; final venue (D-006) deferred (D-025).
- **Holdout LOCKED** in RULES §1 (D-027): D1 forward-from-registration + trailing-20% of any pre-recording window; D2 = 2024-07-01→2026-06-30; D3 natively OOS. RULES.md now BINDING.
- Recorder **code-complete** (home-node Binance + Bybit L2 via cryptofeed → ArcticDB; two-timestamp rule; batching; gap detection; one-way Discord alerts). **31 unit tests + lookahead schema-contract audit green.** Needs live run on home node, then VPS.

**Docs v1.3 locked 2026-07-26 (second external-resource review; see DECISIONS D-028..D-030):**
- **Kronos** (K-line foundation model) adopted 3 ways → new hypothesis **H10** (RULES Amendment 1, binding post-release/anti-leakage constraint), Observatory vol input, synthetic stress paths (D-028; SPEC §10/§11/§13).
- **Mean-CVaR** allocator variant + MV-vs-CVaR counterfactual for Phase 7 (D-029; SPEC §11); cuFOLIO GPU path rejected.
- **Victors' Village** four safety primitives — mandate, filesystem kill switch, fail-closed pre-trade gate, audit ledger (D-030; SPEC §12); Vibe-Trading + AutoHedge platforms rejected.
- **RESEARCH_QUEUE.md** created — phase-boundary triage log (adopt/reference/reject) for mid-build discoveries.
- Idea-integrity audit run first: confirmed D-001..D-027 intact (no gaps/dupes) and the above were genuinely absent before being added (not fabricated).

---

## Phase checklist (mirrors SPEC.md §18)

### Phase 0 — Pre-registration + recorder
- [ ] Repo scaffolded (structure per SPEC; CLAUDE.md, SPEC.md, DECISIONS.md, RULES.md committed)
- [ ] RULES.md finalized: holdout locked, hypothesis slate signed, cost assumptions, rotation table
- [ ] VPS provisioned for redundant recording
- [ ] cryptofeed recorder running (home node)
- [ ] cryptofeed recorder running (VPS)
- [ ] Kalshi poller running
- [ ] 72h continuous recording, zero unexplained gaps, both nodes  ← acceptance
- [ ] MLflow server up (trial counter live from day 0)
- [ ] Prefect scheduler up (recorder health + nightly QC jobs)
- [ ] GitHub repo created; Actions CI running test suite; branch protection on main (lookahead suite = required check)
- [ ] Supabase project created; initial migrations (tributes, trials, verdicts, lifecycle, allocations, fills, ledger)
- [ ] Alert webhook wired (Telegram or Discord — user choice, D-019) + test alert delivered
- [ ] Obsidian vault opened over repo; Dataview queries for Graveyard/Cryochamber stubbed

### Phase 1 — Cornucopia
- [ ] ArcticDB schemas + loaders (D1 L2/trades/funding/OI)
- [ ] Two-timestamp (event_ts / known_ts) enforcement in all loaders
- [ ] D2: EDGAR fundamentals via edgartools, keyed to filing dates
- [ ] D2: daily prices + delisted-inclusive universe source wired (see D-007)
- [ ] D3: Kalshi archive (books, trades, resolutions)
- [ ] PIT universe functions (delisted included) all districts
- [ ] Lookahead audit suite ×4 in CI, blocking  ← acceptance
- [ ] Nightly QC report generating

### Phase 2 — Arena + cost stack
- [ ] Event-driven backtester core
- [ ] Taker fill simulator (L2 walk)
- [ ] Maker queue-position model
- [ ] Impact model (square-root law, params documented)
- [ ] Fees + funding accrual (per venue), Kalshi fee model
- [ ] Adverse-selection post-fill metric
- [ ] vectorbt sweep harness → MLflow (every cell = a trial)
- [ ] Fill sim validated against held-out recorded trades  ← acceptance
- [ ] Planted-leak strategy caught by shuffle test  ← acceptance

### Phase 3 — First tributes
- [ ] T-0001 funding carry (D1) — manifest + full Arena output
- [ ] T-0002 order-flow imbalance (D1) — manifest + full Arena output
- [ ] T-0003 residual momentum (D2) — manifest + full Arena output
- [ ] Manifest linter in tools/

### Phase 4 — Gamemakers
- [ ] Purged K-fold CV with embargo (unit-tested vs. synthetic)
- [ ] DSR reading N from MLflow (unit-tested: noise deflates to ~0)  ← acceptance
- [ ] PBO via CSCV (unit-tested)
- [ ] Sensitivity surface sweep + plateau check
- [ ] Regime-split evaluation
- [ ] LLM audit checklist (cheap tier) auto-filing reports
- [ ] Prosecutor/defense workflow; one full cycle completed  ← acceptance
- [ ] Planted overfit tribute killed by the gauntlet  ← acceptance

### Phase 5 — Victors' Village v1
- [ ] Nautilus execution shell (D1) sharing the Arena feature package
- [ ] risk.yaml hard limits enforced; staleness kill tested via induced feed drop  ← acceptance
- [ ] Hourly reconciliation; alerting
- [ ] Live attribution table populating per fill
- [ ] First pod live at minimum capital (human approval logged in DECISIONS.md)
- [ ] Kalshi live positions (manual → automated)
- [ ] 2 weeks live, zero reconciliation breaks / limit violations  ← acceptance

### Phase 6 — Mentors + lifecycle
- [ ] Hypothesis grammar + Mentor pipeline (rate-limited, mechanism-required)
- [ ] Cryochamber states + revival predicates in manifests
- [ ] Warden nightly predicate evaluation + alerts
- [ ] Backdated predicate-trip test auto-re-enters a tribute  ← acceptance
- [ ] Bench shadow-trading producing daily paper P&L  ← acceptance
- [ ] MiroFish D3 integration; ≥5 pre-registered forecasts before resolution  ← acceptance
- [ ] Mentor-authored tribute completes full funnel  ← acceptance

### Phase 7 — Risk model, allocator, Observatory
- [ ] Barra-lite factor models (D1, D2) + Ledoit-Wolf shrinkage
- [ ] Factor attribution on every judged tribute
- [ ] Pod optimizer (cvxpy) with cost-model turnover penalty
- [ ] Allocator: risk-parity base + live-performance scaling + DD ladder
- [ ] Regime engine + labels backfilled
- [ ] Rotation with hysteresis per RULES.md table; simulated flip test  ← acceptance
- [ ] Dynamic-vs-static counterfactual line in Mission Control  ← acceptance
- [ ] Quarterly top-down memo #1

### Phase 8 — Options Lab + polish + write-up
- [ ] BS / CRR binomial / Monte Carlo pricers; validated vs. QuantLib grid  ← acceptance
- [ ] Deribit vol surface fitting (daily refit)
- [ ] Paper delta-hedged vol tribute (testnet)
- [ ] Mission Control Tier 2 (optional)
- [ ] Final paper + public repo + Graveyard complete  ← acceptance

---

## Blocked / needs human input
| Item | Blocker | Unblocked by |
|---|---|---|
| ~~RULES.md holdout lock~~ | ✅ RESOLVED 2026-07-21 — holdout locked, RULES.md BINDING (D-027). Future RULES changes require a dated Amendment | — |
| D-006 final venue choice | Binance vs. Bybit for D1 trading; recording both meanwhile (D-025) | User decision from recorded data + fee tiers |
| D-007 equity data source | Survivorship-free daily data source selection | Claude analysis → user approval (Phase 1) |
| VPS provider + region | Account creation requires user | User (Claude cannot create accounts) |
| Exchange + Kalshi + Alpaca accounts/keys | Account creation and key generation require user | User (withdrawal-disabled keys only) |
| Supabase project | Account-level creation requires user (Claude Code then manages via migrations/MCP) | User (GitHub repo already exists) |
| Discord server + webhook URL | Channel chosen (D-024); server + incoming webhook must be created by user | User → paste URL into `.env` |

## Session log
- **2026-07-19** — Project initialized. Planning docs (SPEC, CLAUDE, PROGRESS, DECISIONS, RULES) created from planning conversation. No code yet. Next: scaffold repo, provision VPS, start recorders (SPEC Phase 0). NOTE: every day without the recorder running is unrecoverable L2 data lost — Phase 0 recorder tasks are top priority.
- **2026-07-21** — Repo connected to `github.com/abelmeyer/Commonwealth`; docs v1.2 committed + pushed (`ad3130e`); `.gitignore` extended (.DS_Store, .claude/settings.local.json). Phase 0 plan drafted and **approved**. Decisions D-024 (Discord), D-025 (record both venues), D-026 (plan approved) logged (`56b58fb`). Holdout **locked** in RULES §1 as BINDING pre-registration (D-027, `33b5ea0`). Then built the **home-node recorder** (`cornucopia/recorder/`): cryptofeed→ArcticDB for Binance + Bybit perp L2/trades/funding/OI, two-timestamp rule enforced at the storage boundary via pandera, batching buffer, real-time gap detection, one-way Discord alerts. 31 unit tests + the lookahead schema-contract audit (SPEC §5 #4) pass on a `.venv` (py3.9); `data/` gitignored. **Next:** user provisions VPS + accounts; then `pip install -r requirements.txt` and run `python run_recorder.py` on the home node to start the 72h zero-gap L2 clock. Plan file: `~/.claude/plans/composed-soaring-kitten.md`.
