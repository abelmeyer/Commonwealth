# PROGRESS — The Trading Games

> **Handoff 2026-09-16:** `docs/handoff-2026-09-16.md` is the current one-page state — merged PRs, the three tributes, the operator blocks and the three pending decisions. Start there.


> Maintained by Claude Code at the end of EVERY session (see CLAUDE.md).
> This file is ground truth for project state. If it disagrees with memory, this file wins.

**Last updated:** 2026-09-12 — **PR #130 merged** (D-148 … D-152): the Data page reads the recorder by asset class, Phases 0–2 closed, Phase 3 opened, D3's resolutions channel and district built, D2's real CRSP universe wired. The droplet's crash loop is **confirmed** (stale `RECORDER_BOOK_MAX_DEPTH=3`) and the box is at **99% disk** — one operator block fixes both (runbook § "`activating` means a crash loop"). **Round 15 launched: four parallel workers** (docs/parallel-tracks.md). **Read "Road to running" below.**
**Current phase:** **Phase 3 — first real tributes** (opened 2026-09-12, D-148). T-0002 is ready to register; the D3 district and the D2 universe loader both landed in #130, so all three slate entries now wait on operator acts rather than on code. Live trading stays locked behind the three human acts in the Road to running.
**Overall status:** 🟢 Recorder running; clock from 2026-08-09 04:54:47 UTC. Red-team H1 and H2 both CLOSED (D-115/D-120); the holdout is now crystallized at registration and enforced at the read. `python -m intake.register` and `python -m funnel.run` exist and work; a full gauntlet walked eight stages on the real fixture without touching the holdout. The Capitol (visual layer) has both halves — exporter and site — with seven of ten snapshots already carrying real content. Adversarial work this session (red-team pass II, a 73-property suite, a schema audit that ran intake instead of reading it) found **two blockers that would have failed T-0002's registration outright** (both fixed, D-121) and a ranked defect queue in the handoff.
**Test suite:** grown by ~1,900 tests this session (holdout, redteam_ii, property II, capitol export + site, reconcile, observatory, flows, funnel, preflight). CI sees all but the dependency-gated suites (D-088); those are hand-run at review.
**Live capital at risk:** $0 (locked until Phase 4 acceptance)

> ✅ **VENUE DECIDED 2026-08-03 (D-036, closing D-006/D-034/D-035).** Account venue and recording
> venue are both **Kraken** — the one venue the operator can lawfully record AND trade (WA now,
> NC from late Aug; Kraken re-entered WA Jul 2025; NY-first screen void). `d1_universe.yaml` now
> records **Kraken spot BTC/ETH/SOL-USD, l2_book+trades, from the home node**. Funding/OI (and
> H1's execution) wait for a Kraken Derivatives US connector (~Phase 4). Binance/Bybit: US IPs
> geo-blocked + no US accounts → signal-tap-at-most via optional VPS (H4), never a fill venue.
> SPEC v1.4 records the amendment; RULES slate untouched.

> ⏱️ **Critical path:** the recorder needs **zero credentials** — L2, trades, funding and OI are
> public websocket feeds, and the Slack webhook is optional (log-only if unset). No account in
> the blocked table gates it. Every day it is not running is L2 data that cannot be bought back
> (D-011). On the home node:
> `pip install -r requirements.txt && python tools/check_venue_access.py && python run_recorder.py`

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

## Road to running (operator view, updated 2026-09-12)

*Plain English: "running" means the machine works end to end on one real strategy with nothing faked —
recorded data in, an honest verdict out, every number visible on the Capitol — first on paper, then live.
Everything below is either DONE (with the decision or PR that proves it) or LEFT (with who unblocks it).*

**Done — the parts exist and are tested**
- ✅ Data in: VPS recorder (Kraken trades, D-144 trades-only after the merge), Kalshi poller (D3), 72h zero-gap acceptance banked (D-127); WRDS/CRSP licensed and reachable for D2 research (D-142, preflight READY).
- ✅ Honesty rails: RULES.md binding with the holdout locked (D-027), holdout refused at the source for D2 (D-142), lookahead audit suite blocking in CI (Phase 1 acceptance), two-timestamp loaders.
- ✅ Arena + cost stack (Phase 2): event backtester, taker/maker/impact/fees/adverse-selection models, sweep harness registering every cell as a trial in MLflow (global N live since D-039).
- ✅ Gamemakers (Phase 4): purged CV, DSR, PBO, plateau, regime split, prosecutor — the gauntlet has run end to end on real data and killed a planted overfit (D-089/#61).
- ✅ Lifecycle: Cryochamber states, revival predicates, Warden (Phase 6 partial); Mentors draft-only (#64); allocator (#60).
- ✅ Records: Supabase system-of-record, Slack alerts, MLflow trial counter, manifest linter.
- ✅ The Capitol: seven pages faithful to the operator's canvases, fluid on every screen, layout screen in CI, motion done (D-141/D-146/D-147, PR #129). The Data page reads the **store itself** and groups feeds by asset class (D-149). Reads only; nothing on it can move capital.
- ✅ The Capitol keeps itself current (D-153, 2026-09-12): the page re-renders every 30s through the same pure renderer — so the snapshot age ticks by itself — without losing an open row, tab, filter, chat or scroll position, skipping the tick while the reader is interacting or the tab is in the background, and holding the last good render (saying so in a separate live indicator) when a re-read fails. `tools/serve_capitol.py --every N` re-exports atomically into the directory it serves; the droplet's own 10-minute export timer is unchanged. Network surface unchanged: still one `fetch("./data/<name>.json")`.
- ✅ Decisions that were blocking: district order D3 → D2 → D1 (D-143); equities data source (WRDS, closes D-007); crypto recorder disposition (D-144).

**Left before "running on paper" — in order**
1. ~~**The droplet is in a crash loop**~~ ✅ **RECORDING AGAIN 2026-09-12**: the stale `RECORDER_BOOK_MAX_DEPTH=3` was deleted and both units are `active` — `added kraken: 3 symbols, channels=['trades']`, and the Kalshi poller is back after being down since 08-29. **The disk is still the open half**: the cleanup freed 6 MB and the box sits at 99%, because what fills it is D-094's retained-version bloat (8.9M rows of real data in 21 GB), not logs. Trades-only recording is ~2 MB/day so there is room to work, but the store rebuild is the remedy and it is the next droplet block (runbook § "The disk is full of old ArcticDB versions"). *Operator, two blocks: measure, then rebuild.*
2. **Install the standing units (B2)** — `commonwealth-qc.timer` + `commonwealth-recorder-health.timer` (runbook § "Install the standing units on the droplet"). Ticks two Phase 0/1 boxes and gives the recorder a watcher. *Operator, one block.*
3. ~~C25 — paused feed is expected~~ ✅ **DONE 2026-09-12** (D-149): `paused_channels` in the universe file; the Data page reads a paused channel as `off`, a decision, never an outage.
4. ~~**D2 universe from CRSP**~~ ✅ **BUILT 2026-09-12** (D-152, PR #130): loader + `D2Universe.from_store()` + `D2District.from_wrds()`, licence made structural. First operator run **failed on a defect of mine** — the loader read only `os.environ` while `.env` held the username — fixed the same day (`username_from_env_file`). **Re-run after a pull.**
5. ~~**D3 resolutions**~~ ✅ **BUILT 2026-09-12** (D-151, PR #130): the `kalshi_resolutions` channel, the merged settled/finalized poll, `districts/d3/`, and the `final` feed state. **Lands on the tape when the droplet runs the new poller** — i.e. behind item 1.
6. **Trial #1 — T-0002 registers and the first gauntlet runs** (B5): the trial counter goes to 1, the verdict lands in Supabase, the Testing and Research pages light. Needs `ANTHROPIC_API_KEY` + `LLMCLIENTS_LIVE_ENABLED=true` in `.env` (operator; the gauntlet refuses without them, before spending a trial) and the operator's "go". *Both.*
   - **Rehearsed 2026-09-12 (D-156).** Both dry runs were walked in a container and three crashes on the production path became the refusals the design already promised: `build_store` was eager (so "no tape here" pre-empted every refusal above it) and, on a machine with `arcticdb`, **would have created an ArcticDB store from `--dry-run`** — the D-149 trap, unfixed in the funnel; `TrialRegistry()` construction was unguarded, so "MLflow is down" arrived as a traceback. The walk now stops at exit 4 (holdout — T-0002 is not registered, which is correct), then 5, then 7, and creates nothing. The step-1 LLM refusal is **as designed** and was left alone — no fake client, no stubbed stage, neither variable set. Preflight is now fourteen checks across seven areas, each naming the machine that can answer it, and reads the recorder per feed plus T-0002's **trades** tape; it says plainly that nothing has been recorded since **2026-08-24** and that **a tribute registered into a dead recorder gets a holdout with nothing in it** — one judgment run, unfixable later. Operator rehearsal block: runbook § "Rehearse trial #1 before you spend it". **Still needs the operator: fix the droplet (item 1 above) BEFORE registering, then the two `.env` settings and the "go".**
7. **Bench shadow-trading** producing daily paper P&L (Phase 6 acceptance): the Trading page shows a paper book. *Integrator.*
At the end of 7 the system is **running on paper**.

**Round 15 — DONE 2026-09-12** (`docs/parallel-tracks.md`): four worker sessions, four merged pull requests. **W1** the Capitol refreshes itself, page and server (D-153, #135); **W2** WRDS/CRSP on the Data page marked RESEARCH plus an asset-class filter on the Trading rail (D-154, #133); **W3** the Warden's `PredicateEvaluator` and `CryochamberRegistry`, which did not exist, so no frozen tribute could revive for real, with a nightly unit and the fail-closed rule (D-155, #136); **W4** the trial-#1 rehearsal, which found three crashes on the irreversible path — including a `--dry-run` that would have created the store it promises not to write — and turned them into the refusals they were designed to be (D-156, #137). A standing triage agent now runs daily (D-157): it reads what the watchers found, fixes what is fixable in the repository and opens a pull request; it has no ssh, no `.env`, no merge to main.

**Left before live — three human acts, then Phase 5**
- 🔒 **Kalshi trading key** (withdrawal-disabled; D3 is the live district per D-143) — *operator creates it; the integrator never asks for more than trading scope.*
- 🔒 **risk.yaml limits approved** and **the live flag set** — *operator, in a session, recorded in DECISIONS.md; never by an agent.*
- Phase 5 build: execution shell sharing the Arena feature package, risk limits enforced with an induced-feed-drop kill test, hourly reconciliation, live attribution — then **first pod at minimum capital**, then 2 weeks live with zero breaks (acceptance).

**Not on the path to running** (later phases): Barra-lite factors, pod optimizer, regime engine, Options Lab vol surface, Mission Control Tier 2, the write-up.

---

## Phase checklist (mirrors SPEC.md §18)

### Phase 0 — Pre-registration + recorder
- [x] Repo scaffolded (structure per SPEC; CLAUDE.md, SPEC.md, DECISIONS.md, RULES.md committed) — `ad3130e`
- [x] RULES.md finalized: holdout locked (§1), hypothesis slate signed (§4, +H10 via Amendment 1), cost assumptions (§3), rotation table (§5) — `33b5ea0`, D-027
- [x] Recorder **built** (home-node cryptofeed → ArcticDB, both venues, two-timestamp rule) — `5ed8991`
- [x] GitHub repo created — `github.com/abelmeyer/Commonwealth`
- [x] Actions CI running the test suite + lookahead gate — `256eef8`, D-031. **First run GREEN 2026-08-03** (run #1, all three jobs, ~30s): `lookahead` ✅ · `tests (py3.9)` ✅ · `tests (py3.11)` ✅
- [ ] **Branch protection on main** — recorded as DONE 2026-08-03, but **found NOT ACTIVE 2026-08-29**: `GET /branches/main` returns `protected: false`, and the protection and rulesets endpoints answer 403 "Upgrade to GitHub Pro or make this repository public" (private repo on the free plan). The CI gate is honour-system until the operator picks Pro / public / accept-and-document — **decision HELD by operator**
- [x] **Kraken account created** (2026-08-03; Intermediate verification + app-2FA per setup steps; NO deposit, NO API keys — those wait for Phase 4 with withdrawal-disabled key ceremony)
- [x] **cryptofeed recorder running (home node)** — STARTED 2026-08-03 ~00:16 local (Kraken spot; post event-loop fix; user-reported holding). 72h zero-gap window under evaluation from the recorded data
- [x] **VPS provisioned as the PRIMARY recorder** (D-053) — DigitalOcean `commonwealth-recorder`, 64.225.31.215, NYC3, Ubuntu 24.04, $6/mo. Runbook in `docs/runbook.md`
- [x] **cryptofeed recorder running (VPS, systemd `Restart=always`)** — ⚠️ **clock runs from 2026-08-06 07:16:05 UTC** (D-076/D-077; two resets on 08-06) (restarted from 19:33 to pick up the Slack webhook); preflight `OK kraken reachable (1430 symbols)`; `added kraken: 3 symbols, channels=['l2_book','trades'], max_depth=10`
- [x] **Kalshi poller running CONTINUOUSLY** — LAUNCHED 2026-08-06 on the VPS as systemd unit `commonwealth-kalshi` (`Restart=always`, D-064). Operator-verified: `--once` green there (347 markets, book_rows=7777, trade_rows=36243, failures=0), then `systemctl is-active` → `active` with `starting poller node=vps-nyc3` in `data/kalshi.log`. Two follow-ups, neither blocking: `KALSHI_SLACK_WEBHOOK_URL` is absent from the VPS `.env` (alerts log-only), and D-066's `dropped_unparseable=1601`/cycle diagnostic needs a poller restart to report
- [x] **72h continuous recording, zero unexplained gaps, primary node (D-053, SPEC v1.5)  ← acceptance MET 2026-09-01 (D-127)** — clock window 2026-08-09 04:54:47 → 2026-08-12 04:54:47 UTC (D-101); all six kraken D1 feeds zero-gap and schema-valid (26.2M book + 198.8k trade rows); evidence `data/qc/2026-08-12.{md,json}` (VPS). The report's overall FAIL is 317 kalshi D3 observed-only feeds with interior polling holes — an OPEN Phase 1 finding, outside this criterion
- [x] **MLflow server up (trial counter live from day 0)** — 2026-08-04 on the home node: `check_mlflow.py` returns OK server / OK experiment `tribute-trials` / OK counter, **global N = 0** (D-039)
- [ ] Prefect scheduler up (recorder health + nightly QC jobs) — **BUILT 2026-08-03 (D-042)**; the two systemd timers are in `deploy/` and the install block now exists (docs/runbook.md § "Install the standing units on the droplet", D-148/D-150). **Ticks on the operator's paste** — until then nothing on the droplet watches the recorder, which is how a crash loop ran 52,000 times in August
- [x] **Supabase project created; initial migrations applied** — 2026-08-04: user re-scoped the connector to **lucien organization**; project `commonwealth` created (us-east-2, $0/mo, ref `zxtsuiolexdwiyazgqne`), migration v1 applied, `list_tables` shows all 7 tables RLS-enabled, advisors report only the expected INFO 'RLS enabled no policy' (deny-all by design, D-041/D-044)
- [x] **Alert webhook wired (Slack per D-043) + test alert delivered** — 2026-08-05: `#recorder-gaps` + `#qc` webhooks in `.env`, test posted `True` to #qc; VPS `.env` updated 20:15 UTC and the recorder restarted clean
- [x] ~~Obsidian vault opened over repo; Dataview queries for Graveyard/Cryochamber stubbed~~ — **DEFERRED 2026-09-12 (D-148, SPEC v1.8)**: the stubs exist in `docs/obsidian.md`, D-015 guarantees no system logic depends on Obsidian, the Capitol is the visual layer (D-141). Opening a vault is operator convenience, not a deliverable

### Phase 1 — Cornucopia
- [x] **ArcticDB schemas + loaders (D1 L2/trades/funding/OI)** — `cornucopia/loaders/` (D-067, PR #29): store contract + `PITLoader.load_book/trades/funding/open_interest`. ⚠️ exercised **only against synthetic data so far** — no loader has read the real VPS store yet
- [x] **Two-timestamp (event_ts / known_ts) enforcement in all loaders** — `PITLoader` raises `PITViolation` on `known_ts < event_ts` (default `on_leak='raise'`); windows are `known_ts` intervals; verified structurally (`event_ts` appears in `features.py` only in docstrings)
- [ ] D2: EDGAR fundamentals via edgartools, keyed to filing dates — **DEFERRED 2026-09-12 (D-148, SPEC v1.8)**: `cornucopia/edgar/` is built and tested (D-055) but writes nowhere; its only consumer is **H6** (PEAD), which has no manifest. Wires when that manifest exists
- [ ] D2: daily prices + delisted-inclusive universe source wired — **BUILT 2026-09-12 (D-152)**: `districts/d2/universe_loader.py` pulls every CRSP common-share listing interval (delisted included) to `data/d2/universe.csv.gz`, refusing any in-repo path outside the gitignored `data/`; `D2Universe.from_store()` reads it back through the same `PITUniverse`; `D2District.from_wrds()` pairs it with `WRDSEquityDataSource` (D-142). 9 tests, fake connection, no network. **Ticks on the operator's loader paste** — the table is machine-local by licence and this checkout has never held one
- [ ] D3: Kalshi archive (books, trades, **resolutions**) — **BUILT 2026-09-12 (D-151)**: `kalshi_resolutions` joins the schema registry (two-timestamp: venue settlement as `event_ts`, our poll as `known_ts`, clamped + flagged when the venue's stamp is later); the poller merges `status=settled` and `status=finalized`, dedupes, and re-asks a bounded look-back after a restart; `PITLoader.load_kalshi_resolutions` reads it. **Ticks when the droplet runs the new poller** — until then no outcome is on the tape, and H8/H12 both need them
- [x] **PIT universe functions (delisted included) all districts** — **D1** `PITUniverse` (D-067); **D2** `D2Universe.from_store()` over the real CRSP membership table (D-152) — a delisted name is in its 2008 universe and out of its 2010 one, tested on Lehman; **D3** `D3Universe` built from the recorded tape, listed at our first sighting and delisted at the resolution we recorded (D-151). D3's membership is **observed, not asked**: Kalshi publishes no historical index, so asking the venue today is the survivorship trap — the consequence is that D3 history begins when our recorder did (2026-08-06)
- [x] **Lookahead audit suite ×4 in CI, blocking  ← acceptance MET 2026-08-06** (D-067, PR #29). `tests/lookahead` = **36 passed, 0 skipped**; #1 future-NaN, #2 shuffle, #3 PIT-universe/delisted now have a real subject, #4 schema-contract unchanged. Integrator verified the oracle is falsifiable by re-implementing audit #1 independently and catching three leaks the worker never wrote (centered window, full-sample mean, shift(-1))
- [ ] Nightly QC report generating — QC works (first reports 08-09, D-099/D-103 edge-aware) and now records each feed's `last_known_ts` for the Capitol (D-149); **unticked pending the operator's §deploy install** (block written, D-148)

### Phase 2 — Arena + cost stack
- [x] **Event-driven backtester core** — `arena/` (D-069, PR #28): stream merged strictly on `known_ts`, sealed 4-field `EventContext`, injected cost model, portfolio with correct realized PnL on partial close/flip. Integrator verified `event_ts` is causally inert **and** that `known_ts` genuinely drives the loop (the converse, without which inertness is trivially true)
- [x] **Taker fill simulator (L2 walk)** — `costs/taker.py` (D-068, PR #30): displayed liquidity only, explicit unfilled remainder rather than a fill at the last price
- [x] **Maker queue-position model** — `costs/maker.py` (D-068): FIFO back-of-level join, six assumptions documented with the direction each errs
- [x] **Impact model (square-root law, params documented)** — `costs/impact.py` (D-068): Y=1.0, *above* the cited literature band; `calibrate.py` deliberately ships **no** Y-from-data function so RULES §3's live-fills-only rule cannot be drifted around in code
- [x] **Fees + funding accrual (per venue), Kalshi fee model** — `costs/fees.py` + `costs/funding.py` (D-068): Kraken entry tier 25/40 bps verified against RULES §3; Kalshi 100 @ 50¢ = $1.75 exact, rounds up; funding at recorded venue cadence (accrues on `event_ts` as outcome accounting — ratified in D-068, inert on spot)
- [x] **Adverse-selection post-fill metric** — `costs/adverse.py` (D-068): markouts at +1s/+10s/+60s, each mid a PIT reconstruction
- [x] Sweep harness → MLflow (every cell = a trial) — **built as `sweep/` instead of vectorbt** (#42, D-085): every planned cell registered BEFORE execution; SystemExit mid-sweep still counts all 5
- [x] **Fill sim validated against held-out recorded trades  ← acceptance MET on SOL-USD 2026-09-12** (D-148, SPEC v1.8): the AY harness reproduces the realised VWAP of **248 genuine Kraken orders to ≤2e-12 bps** (`tests/fillsim_validation/REPORT.md`). **BTC/ETH remain NOT VALIDATABLE and are deferred with the book channel** (D-114/D-117/D-128/D-144) — the recorded book reconstructs crossed in 120/120 sampled states; their cost inputs stay at RULES Amendment 5's conservative guesses until a deep-book tape exists
- [x] Planted-leak strategy caught by shuffle test  ← acceptance — **MET via a real Arena strategy** (#43, D-086): `_LeakyOracleStrategy` through the real Engine caught at full and subtle 1s peek; honest strategies pass; detection floor measured (~65% hit rate) and N_SHUFFLES retuned (D-092)

### Phase 3 — First tributes
*(Slate corrected 2026-09-12, D-148/SPEC v1.8: SPEC §18's suggested trio is unreachable as written — H1 has no funding feed (deferred v1.4) and H5 residual momentum needs the Phase 7 factor model. There is no T-0003 manifest; T-0003 is reserved for H5 and H3 took T-0004. These three are what the recorded tape can actually serve.)*
- [ ] **T-0002 order-flow imbalance (D1) — READY TO REGISTER**: manifest written, bound in `funnel/bindings.py`, computes on trade events only — exactly what the trades-only recorder writes. Needs the operator's LLM-audit key and "go"
- [ ] A D3 tribute (H8 event-market calibration edges) — manifest + full Arena output. The district and the resolutions channel exist (D-151); **blocked on the droplet running the new poller**, then on enough settled markets to calibrate against
- [ ] H7 short-term reversal (D2) — manifest + full Arena output. The loader and `D2District.from_wrds()` exist (D-152); **blocked on the operator running the loader once** on the home node (WRDS credentials live there, and the table never leaves it)
- [ ] ~~T-0001 funding carry (D1)~~ — deferred with the funding feed (SPEC v1.4); the manifest stays registered
- [x] **Manifest linter in tools/** — `tools/lint_manifests.py` (D-056, PR #11): SPEC §7 required fields, enums, mechanism floor, kill_criteria pre-commitment, LOCKED holdout, status-conditional cryo/death blocks

### Phase 4 — Gamemakers
- [x] Purged K-fold CV with embargo — `gamemaker/` (Track D + #47)
- [x] DSR reading N from MLflow (noise deflates to ~0)  ← acceptance — `gamemaker/` + `cornucopia.trials` (#42/#47; revival increments N verified against the REAL registry, D-089)
- [x] PBO via CSCV — `gamemaker/` (#47; planted overfit dies with cause `pbo`, #61)
- [x] Sensitivity surface sweep + plateau check — `sweep/` + `gamemaker/plateau` (#42/#47; RULES Amendment 3)
- [x] Regime-split evaluation — gauntlet step 5 (#47); planted regime failure freezes cryo/`wrong_regime` (#61)
- [ ] LLM audit checklist (cheap tier) auto-filing reports — `audits/` MERGED with fake client, fail-closed (#52); **unticked only for the live cheap-tier client seam** (Round 12 Track BD)
- [x] Prosecutor/defense workflow; one full cycle completed  ← acceptance — `prosecutor/` (#53) + full cycle inside the funnel (#61); charges cite planted evidence, clean dossier draws none
- [x] Planted overfit tribute killed by the gauntlet  ← acceptance — #61: graveyard/`pbo` across five seeds; honest tribute ends `judged`, holdout `not run`

### Phase 5 — Victors' Village v1
- [ ] Nautilus execution shell (D1) sharing the Arena feature package
- [ ] risk.yaml hard limits enforced; staleness kill tested via induced feed drop  ← acceptance
- [ ] Hourly reconciliation; alerting
- [ ] Live attribution table populating per fill
- [ ] First pod live at minimum capital (human approval logged in DECISIONS.md)
- [ ] Kalshi live positions (manual → automated)
- [ ] 2 weeks live, zero reconciliation breaks / limit violations  ← acceptance

### Phase 6 — Mentors + lifecycle
- [x] Hypothesis grammar + Mentor pipeline (rate-limited, mechanism-required) — `mentors/` (#64): drafts only, zero cornucopia imports at runtime
- [x] Cryochamber states + revival predicates in manifests — `lifecycle/` (#44, D-089)
- [x] Warden nightly predicate evaluation + alerts — `flows/warden` (#54) wired for deploy (#77); ALL predicates must hold; alerts one-way
- [x] Backdated predicate-trip test auto-re-enters a tribute  ← acceptance — #54: tripped predicates revive via `lifecycle.revival` (N increments); partial sets do NOT
- [ ] Bench shadow-trading producing daily paper P&L  ← acceptance
- [ ] MiroFish D3 integration; ≥5 pre-registered forecasts before resolution — harness MERGED (#69: hash-chained, post-resolution writes impossible); **unticked pending 5 REAL registered forecasts** (operator + live contracts)
- [ ] Mentor-authored tribute completes full funnel  ← acceptance

### Phase 7 — Risk model, allocator, Observatory
- [ ] Barra-lite factor models (D1, D2) + Ledoit-Wolf shrinkage
- [ ] Factor attribution on every judged tribute
- [ ] Pod optimizer (cvxpy) with cost-model turnover penalty
- [x] Allocator: risk-parity base + live-performance scaling + DD ladder — `allocator/` (#60, operator-approved): backtest evidence unrepresentable; + stress paths (#81)
- [ ] Regime engine + labels backfilled
- [ ] Rotation with hysteresis per RULES.md table; simulated flip test  ← acceptance
- [ ] Dynamic-vs-static counterfactual line in Mission Control  ← acceptance
- [ ] Quarterly top-down memo #1

### Phase 8 — Options Lab + polish + write-up
- [x] **BS / CRR binomial / Monte Carlo pricers; validated vs. QuantLib grid  ← acceptance** — D-054, PR #14: 1,161-case grid re-run independently by the integrator, all green
- [ ] Deribit vol surface fitting (daily refit)
- [ ] Paper delta-hedged vol tribute (testnet)
- [x] **Mission Control Tier 1 dashboard** — `mission_control/` (D-070, PR #26): roster, verdicts, lifecycle, Graveyard, Cryochamber, Ledger over Supabase; phone-first layout (D-045); **read-only invariant proven to bite** — integrator injected a write and confirmed the guard test fails. Realtime push not wired (recorded follow-up)
- [ ] Mission Control Tier 2 (optional)
- [ ] Final paper + public repo + Graveyard complete  ← acceptance

---

## Blocked / needs human input
| Item | Blocker | Unblocked by |
|---|---|---|
| ~~RULES.md holdout lock~~ | ✅ RESOLVED 2026-07-21 — holdout locked, RULES.md BINDING (D-027). Future RULES changes require a dated Amendment | — |
| ~~D-006 / D-035 venue decision~~ | ✅ RESOLVED 2026-08-03 — **Kraken ratified (D-036)**; universe flipped to Kraken spot; SPEC v1.4. Old `docs/D-006-venue-analysis.md` superseded by D-034/D-035/D-036 | — |
| **Restart the 72h recording run** | Nothing blocks it — venue decided, code ready, zero credentials. First run died on lid-close; the clock restarts from relaunch | **User** → on the home node: `git checkout main && git pull && python run_recorder.py` (keep the lid open / `caffeinate -is`) |
| ~~D-007 equity data source~~ | ✅ RESOLVED 2026-09-12 — **WRDS/CRSP (D-142)**, academic licence, $0; preflight on the home node: 334 libraries, CRSP/Compustat/IBES/TAQ/OptionMetrics/TRACE present, `READY FOR D2 RESEARCH`. EODHD analysis superseded | — |
| ~~The droplet's recorder is in a crash loop (D-150)~~ | ✅ RESOLVED 2026-09-12 — stale `RECORDER_BOOK_MAX_DEPTH=3` in the droplet's `.env`; recorder and Kalshi poller both `active` again after nineteen days (operator-log) | — |
| ~~Install the standing units on the droplet (B2)~~ | ✅ RESOLVED 2026-09-12 — `commonwealth-qc`, `-recorder-health` and `-warden` timers installed and `active` (operator-log) | — |
| **See the final Capitol on the home node** | The 2026-09-12 serve showed 404s for every snapshot (the block's `ln -sfn` landed inside a real directory) | **User** → run the corrected block (runbook § "Look at the Capitol on the home node") and confirm the Atlas hugs the screen edges |
| ~~London Strategic Edge free API key~~ | ✅ RESOLVED 2026-09-06 — key in the home-node `.env` (operator: "LSE key in") | — |
| ~~Run the LSE probe~~ | ✅ DONE 2026-09-06 (D-134): DELISTED FAIL — D2 stays on D-007; LSE kept for the release calendar (C21) + fundamentals cross-check | — |
| **Quantbot — Round 14 Track CB** (D-131) | Build work: exporter snapshot + Capitol page + proxy + Hermes profile + red-team test; mandate written (`docs/steward-mandate.md`) | **User** → launch a worker session from the Round 14 charter in `docs/parallel-tracks.md`, or tell the integrator to build it in-line |
| VPS provider + region | DEFERRED under the D-046 budget doctrine (free-tier-first; only near-term paid item) until the home-node pipeline is stable | User, later — home-node uptime is the interim mitigation |
| Exchange + Kalshi + Alpaca accounts/keys | Account creation and key generation require user | User (withdrawal-disabled keys only) |
| ~~Supabase project + schema~~ | ✅ RESOLVED 2026-08-04 — user re-scoped the connector to lucien org; `commonwealth` created + migration v1 applied + verified (D-044) | — |
| Slack incoming webhook URLs | **Channel switched Discord → Slack 2026-08-03 (D-043, user instruction)**; Slack webhooks must be created by user (api.slack.com/apps → Incoming Webhooks, one per channel) | User → paste URL(s) into `.env` as `RECORDER_SLACK_WEBHOOK_URL` / `KALSHI_SLACK_WEBHOOK_URL` / `QC_SLACK_WEBHOOK_URL` (everything runs fine without them — log-only) |
| **Branch protection on main** | NOT active (verified 2026-08-29: `protected: false`; free-plan private repo cannot enforce it). The 2026-08-03 tick was wrong. Claude still holds routine merge authority under D-037 | Operator: GitHub Pro, go public, or accept-and-document — HELD |
| ~~Verify the D3 series tickers~~ | ✅ RESOLVED 2026-09-14 — the live poller discovered 246–249 open markets across all eight series, KXBTC15M/KXETH15M/KXSOL15M included (operator-log, D-167) | — |
| ~~GitHub push access~~ | ✅ RESOLVED 2026-08-03 — Claude GitHub App had been installed on a different account; once installed on `abelmeyer`, pushes work. Branch `claude/commonwealth-project-setup-4jamy2` pushed (6 commits) | — |

## Session log
- **2026-07-19** — Project initialized. Planning docs (SPEC, CLAUDE, PROGRESS, DECISIONS, RULES) created from planning conversation. No code yet. Next: scaffold repo, provision VPS, start recorders (SPEC Phase 0). NOTE: every day without the recorder running is unrecoverable L2 data lost — Phase 0 recorder tasks are top priority.
- **2026-07-21** — Repo connected to `github.com/abelmeyer/Commonwealth`; docs v1.2 committed + pushed (`ad3130e`); `.gitignore` extended (.DS_Store, .claude/settings.local.json). Phase 0 plan drafted and **approved**. Decisions D-024 (Discord), D-025 (record both venues), D-026 (plan approved) logged (`56b58fb`). Holdout **locked** in RULES §1 as BINDING pre-registration (D-027, `33b5ea0`). Then built the **home-node recorder** (`cornucopia/recorder/`): cryptofeed→ArcticDB for Binance + Bybit perp L2/trades/funding/OI, two-timestamp rule enforced at the storage boundary via pandera, batching buffer, real-time gap detection, one-way Discord alerts. 31 unit tests + the lookahead schema-contract audit (SPEC §5 #4) pass on a `.venv` (py3.9); `data/` gitignored. **Next:** user provisions VPS + accounts; then `pip install -r requirements.txt` and run `python run_recorder.py` on the home node to start the 72h zero-gap L2 clock. Plan file: `~/.claude/plans/composed-soaring-kitten.md`.
- **2026-08-02** — Re-orientation session after a ~1 week pause. Re-verified the repo from scratch: docs v1.3 intact (D-001..D-030), RULES.md binding, recorder suite reproduces at **31 passed / 3 skipped**. Found the one Phase 0 gap that was blocking nothing but mandated by D-018: **no `.github/` at all** — the CLAUDE.md invariant "any commit touching `cornucopia/` must pass the lookahead suite" was unenforced. Built the CI (`256eef8`): `lookahead` as a single-version blocking gate with a stable check name plus `tests` on py3.9/3.11, and split the requirements so CI installs no native deps (`requirements-core.txt`; **D-031**) — `requirements-dev.txt` had been pulling cryptofeed + arcticdb into every run, contradicting its own comment. Verified both jobs green from a clean venv before pushing. Also reconciled the Phase 0 checklist, which had every box unticked including work finished in July. **Confirmed the recorder needs no credentials** (public feeds; Discord optional) — so the 72h zero-gap clock is gated only on the user running it on the home node, not on any account in the blocked table. **Next:** user starts the home-node recorder + sets branch protection; then unblocked build work is MLflow (trial counter, needed from day 0), Prefect QC loop, Supabase migration files, and Phase 1 Cornucopia loaders.
- **2026-08-02 (cont.)** — User ran the recorder on the home node (macOS, NY). It **failed: HTTP 451 from Binance** — the global venue geo-blocks US-resident IPs (**D-032**). Root-caused two separate problems from one traceback. (a) The access problem itself, which is a location decision, not a code fix. (b) A latent hazard it exposed: the venue loop built every feed inside one unguarded `for`, so a single venue raising killed the entire process — Bybit recorded nothing either, and any venue outage mid-run would have blown the 72h zero-gap acceptance the same way. Fixed: `RecorderEngine.build_feeds()` isolates venues, returns `(feeds, failures)`, starts DEGRADED with a warn alert on partial availability, hard-fails only when nothing is reachable; unsupported venue names stay a hard error. Added `venue_failure_hint()` (451/403/429/DNS → actionable line, not a traceback) and `tools/check_venue_access.py` preflight. Added `book_max_depth` config (default None = full depth) so recorded volume can be dialled against fidelity — the user flagged disk usage as a constraint. **8 new regression tests; suite now 39 passed, 3 skipped.** Also confirmed the GitHub App is not installed on the user's account at all (their Installed-Apps page lists only Netlify/Supabase/Vercel), which is why pushes 403 — read access comes from a different path. **Next:** user runs the preflight to learn whether Bybit is reachable from home; that answer determines whether Phase 0 recording can start on the home node at all or needs the VPS first.
- **2026-08-03** — Venue re-decision session. User reported leaving NY (WA now, Duke/NC from ~late Aug), voiding the NY-first screen that had produced the Coinbase recommendation; verified Kraken re-entered WA Jul 2025 (out since 2017, SB 5031) and NC is unrestricted → **D-034** withdraws the Coinbase rec and re-opens Kraken. Initially recommended overseas-VPS recording of Binance/Bybit (path A). **User's question — "can I even trade there later?" — exposed the flaw:** a VPS moves the IP, not the person; Binance/Bybit KYC excludes US persons, so path-A data could never be validated against our own fills — a backtest/live venue gap that contradicts D-001's honesty thesis. **D-035** flips the plan: record **Kraken spot from the home node** (tradeable in both of the user's states, decade-deep book, cryptofeed-supported, $0 infra), explicitly deferring funding/OI strategy families until a Kraken-Derivatives-US (Bitnomial) connector exists (~Phase 4); Binance-via-VPS demoted to optional signal-source tap for cross-venue lead/lag. Code: `kraken`/`kraken_futures` registered in the recorder venue map; spot-venue-asked-for-perp-channel misconfig now yields an actionable hint; 2 new isolation tests — **suite 41 passed, 3 skipped**. `d1_universe.yaml` deliberately unchanged pending ratification. **Next:** user ratifies D-035 → universe file flips to Kraken spot (BTC/ETH/SOL-USD, l2_book+trades) + SPEC D1 amendment → user starts the 72h zero-gap run on the home node. Branch protection still outstanding.
- **2026-08-03 (cont.)** — **User ratified Kraken ("yes go with kraken") → D-036, closing D-006/D-035.** `config/d1_universe.yaml` flipped to Kraken spot (BTC/ETH/SOL-USD, l2_book+trades, home node); SPEC v1.4 Changelog entry records the §5 recorder amendment (RULES §4 slate untouched — H1/H10-perp registered but execution deferred to the Kraken Derivatives US connector, ~Phase 4; H4 is the future justification for an optional Binance VPS signal tap). Suite re-run post-flip: **41 passed, 3 skipped.** Branch protection explained to the user (click-path in the 2026-08-03 reply). **Next:** user starts the 72h zero-gap run on the home node (`git pull && python run_recorder.py`) and sets branch protection; then unblocked build work is MLflow, Prefect QC, Supabase migrations, Phase 1 loaders — and the Kraken-spot fee/cost documentation for RULES §3 at first-manifest time.
- **2026-08-03 (cont. 2)** — User completed **branch protection** (3 required checks + up-to-date + no-admin-bypass) and **Kraken account setup**. First recorder-start attempt surfaced two issues: (a) user's Mac is on stale `main` — ALL work since `9115211` (incl. the D-032 crash fix and the Kraken flip) lives only on `claude/commonwealth-project-setup-4jamy2`, so `git pull` on main was a no-op and running there would have replayed the Binance 451 crash; instructed checkout of the branch, and **main now needs the branch merged via PR** (protection requires it; user to say the word). (b) `tools/check_venue_access.py` still hardcoded Binance/Bybit — refactored: `exchange_class_map()` in `feed.py` is now the single source of truth for supported venues; recorder `run()` and the preflight tool both read it. Suite 41 passed, 3 skipped.
- **2026-08-03 (cont. 3)** — First Kraken run: preflight **OK (kraken reachable, 1428 symbols advertised)**, feed built (3 symbols, l2_book+trades), then crash before recording: uvloop's policy (installed by cryptofeed) raises on `get_event_loop()` in a fresh MainThread where stock asyncio would create one. Fixed with `ensure_event_loop()` in `feed.py` (loop created/installed before `FeedHandler.run`); failure mode reproduced and fix verified under uvloop 0.22 in isolation; regression test added. Suite **42 passed, 3 skipped**. PR to merge the branch into protected main opened at user request. **Next:** user re-pulls and reruns the recorder — expected to reach steady-state recording this time.
- **2026-08-03 (cont. 4)** — **Recorder RUNNING on the home node** (user-reported; started ~00:16 local after the event-loop fix) — zero-gap 72h clock provisionally started, to be verified against the data at the 24h disk check. **PR #1 merged by user** — protected main is current for the first time since 7/26. User delegated routine PR-merge authority to Claude (D-037; RULES/risk/capital/SPEC-methodology changes still get explicit user review). Branch restarted from merged main per protocol.
- **2026-08-03 (cont. 5, sprint)** — User reports lid-close likely killed the recorder overnight (expected failure mode; data before the gap is safe, clock restarts on relaunch — restart command + lid guidance sent). Sprint work: **D3 Kalshi poller BUILT** (D-038): `cornucopia/kalshi/` (config/client/normalize/poller), `config/d3_universe.yaml` (5 economic series, unverified until the home-node `--once` run), `run_kalshi_poller.py` with `--once` self-test, kalshi_book/kalshi_trades schemas in the canonical registry (lookahead audit #4 now covers 6 channels), ArcticWriter libraries derived from the registry. Suite **57 passed, 3 skipped**. **Next (sprint):** Supabase project + initial migrations draft; MLflow+Prefect one-command setup; Discord webhook wiring awaits user-created URL.
- **2026-08-03 (cont. 6, handoff)** — Session-boundary checkpoint, no new code. Verified state from the repo rather than memory: working tree clean, `claude/commonwealth-project-setup-4jamy2` == `origin/main` == `3314aab` (**PR #2 merged**, carrying the D3 poller and the D-037 record), suite reproduces at **57 passed, 3 skipped**. Corrected three stale claims in this file's header/blocked table: the test count (said 42), the merge state (said PR #1), and branch protection (listed as blocked after the user had already set it). Added the D3 series-ticker verification to the blocked table — `config/d3_universe.yaml` names are unverified guesses until `run_kalshi_poller.py --once` runs on the home node, and that is the only thing standing between the poller and the Phase 0 "Kalshi poller running" box. **Next session start here:** read SPEC §§5/6 + this file + the last 5 DECISIONS entries, then the unblocked build queue in priority order — (1) MLflow server, because D-011's trial counter must be live *before* the first backtest or the DSR denominator is already wrong; (2) Supabase initial migrations (tributes/trials/verdicts/lifecycle/allocations/fills/ledger) as reviewed migration files, not ad-hoc DDL; (3) Prefect recorder-health + nightly QC loop; (4) Phase 1 Cornucopia loaders over the recorded Kraken data once 72h of it exists.
- **2026-08-03 (cont. 7, infra sprint)** — Session opened with the pre-registered read-first list; verified `claude/commonwealth-project-setup-4jamy2` == `e3890e7` (checkpoint) on `3314aab` == main, suite reproducing at 57/3. Then the unblocked build queue, in order. **(1) MLflow trial counter (D-039):** `cornucopia/trials.py` (mandatory family/district/kind/git_sha/data-range tags, SPEC §7 enum enforcement, client-side counting across ALL run states, no delete API — RULES §7), `run_mlflow_server.py` (sqlite backend, loopback-only), `tools/check_mlflow.py` (read-only preflight — never increments N). **(2) Supabase schema v1 (D-041):** `supabase/migrations/20260803120000_system_of_record_v1.sql` — 7 tables + SPEC §7 enums, RLS-deny-all, mechanism/approval invariants as CHECK constraints; validated end-to-end on a throwaway local PostgreSQL 16. Discovered the Supabase MCP is live on the user's account and a new project costs **$0/mo** — blocked-table row rewritten to a one-word approval. **(3) QC + recorder-health (D-042):** `cornucopia/qc/` (offline gap scan incl. window edges, pandera audit, universe-derived expectations; D3 observed-only), `run_qc.py` (`--once` self-test; Prefect serve for nightly-qc + 15-min health — the out-of-process check that catches the lid-close failure mode). **(4) Housekeeping (D-040):** `requirements-services.txt` (py3.9-verified pins), `.env.example` gains KALSHI_/MLFLOW_/QC_ blocks, CLAUDE.md manifest-linter claim corrected, `ledger/` created with first entries. Suite **87 passed, 4 skipped**. PR opened for merge under D-037 on green checks. **Next:** user restarts the recorder, runs `run_kalshi_poller.py --once`, approves the Supabase create+apply, and runs `pip install -r requirements-services.txt && python run_mlflow_server.py` + `python tools/check_mlflow.py` on the home node; then Phase 1 loaders once 72h of Kraken data exists.
- **2026-08-03 (cont. 8)** — PR #3 (infra sprint) **merged under D-037**; main at `8ea252a`. User replies actioned: **(a) Supabase account-ownership question raised by the user before approving** — evidence gathered: the connected account's only org is "CPT codes" (free plan) with projects `crossbeam-ats` and `CPT-codes`; `crossbeam-ats` plausibly belongs to the employer (user email domain crossbeampartners.com), so create+apply stays HELD until the user verifies which account the MCP connector authorized; blocked-table row rewritten with the verification steps. **(b) Alert channel switched Discord → Slack (D-043)** at explicit user instruction: `SlackAlerter` (attachments payload, severity color bar) replaces `DiscordAlerter` everywhere; config env vars now `*_SLACK_WEBHOOK_URL`; one-way invariant, stdlib-only, log-only degradation, and the D-024 channel scheme all carried over. Suite **88 passed, 3 skipped** (services env). **(c)** User also reports the recorder may have SURVIVED the lid-close — `run_qc.py --once` on the home node is now the definitive check (trailing gap on book_l2 = death time; no gap = the 72h clock may still be alive); step-by-step sent in the session reply, along with home-node MLflow steps, Kalshi `--once` steps, and the VPS redundancy explainer (post-D-036 any region works; it's pure redundancy now, ~$5-10/mo, 4GB/adequate-disk guidance).
- **2026-08-03 (cont. 9)** — User replies actioned. **Supabase (D-044):** user identified BOTH orgs on their Supabase login and directed the project into "lucien organization"; discovered the claude.ai connector is ORG-SCOPED and authorized against "CPT codes" (work-adjacent) — lucien is invisible to the MCP, so create+apply waits only on the user re-authorizing the connector scoped to lucien (approval already given; blocked row updated with the exact click-path; nothing created in CPT codes, per the user's standing alert-me instruction, which was triggered and delivered). **Platform question settled (D-045):** Tier B ratified — Slack native apps are the phone/desktop notification plane (zero build); Mission Control ships per SPEC §15 plus Tailscale phone access + PWA layout folded into its acceptance criteria at that phase; write-capable mobile control rejected on D-019/D-030 grounds. **Budget doctrine (D-046):** free-tier-first ratified; standing subscriptions table added to ledger/README.md; VPS explicitly DEFERRED. **CLAUDE.md:** operator-instruction style rule added at user request (one copy-pasteable block, exact paths, expected output, fallbacks annotated). Home-node command blocks (recorder survival check; MLflow+Kalshi combined) delivered in the session reply. **Next:** user runs the two blocks + re-scopes the connector; Slack workspace guidance sent (create workspace under personal email; work email functional but recovery-risky).
- **2026-08-04** — **Supabase LIVE:** user re-authorized the connector against "lucien organization" (only org now visible — correct isolation); project `commonwealth` created (us-east-2, $0/mo), migration v1 applied, all 7 tables verified RLS-enabled; advisors show only the expected deny-all INFO lints. Phase 0 box ticked. **First operator-caught production bug (D-047):** the user pasted recorder terminal output showing repeating ArcticDB E_ASSERTION_FAILURE overlapping-append errors with silently dropped batches ("Future exception was never retrieved"). Root-caused to the multi-worker write executor reordering per-feed batches (+ the two-process double-start hazard). Fixed: single writer thread, retrieved+logged write futures, SingleInstanceLock pid file with stale reclaim, shutdown drains the write queue before the final flush. Suite **95 passed, 3 skipped**. Also of note: the user's Block-1 commands were pasted into the recorder's own terminal and never executed — operator instructions now must say NEW terminal explicitly. **Next:** home node runs recovery Block A (pkill → pull → caffeinate restart on the fixed build) after the fix PR merges, then Block B (MLflow + Kalshi --once + QC --once). Slack-vs-Discord awaiting one user decision (multi-workspace fact supplied); multi-session parallelization proposal answered in-session (decoupled tracks only: options lab, D2 loaders, backtester-vs-synthetic).
- **2026-08-04 (cont.)** — PR #6 (D-047 write-path fix) merged; user's first Block-A attempt jammed on a zsh quirk — macOS zsh has interactive comments OFF, so an inline `#` comment's apostrophe opened an unterminated quote and swallowed the block (recorder left STOPPED; comment-free recovery blocks reissued; CLAUDE.md operator rule amended: commands only, long processes via nohup-to-logfile so only verdict lines get pasted back). **Slack CONFIRMED by user** ("keep slack") on the multi-workspace-notifications fact — D-043 final; webhook creation steps re-sent. **Parallel sessions adopted (D-048):** docs/parallel-tracks.md carries charters — Track A Options Lab (QuantLib-validated pricers), Track B D2 EDGAR + D-007 analysis, Track C integrator (this session; data clock first). **Supabase connector parking:** user parks it on the WORK org for daily work; this project's future migrations will go through the Supabase CLI with a project-scoped token on the home node (wired at next migration), so re-scoping is never routine. **Next:** user runs comment-free Blocks A/B (recorder restart on fixed build + MLflow/Kalshi/QC verdicts), creates Slack workspace + webhooks, optionally launches Tracks A/B from the charters.
- **2026-08-04 (cont. 2)** — Operator screenshots turned three unknowns into facts. **Recorder RUNNING CLEAN** on the D-047 build (13:03 local; `added kraken: 3 symbols, channels=['l2_book','trades']`, no append errors) — the 72h zero-gap clock restarts from there. **MLflow trial counter LIVE** (three OK lines, global N=0) — Phase 0 box ticked. **D3 tickers CONFIRMED**: the Kalshi `--once` resolved every configured series to real markets, closing the D-038 unknown — but exposed **D-049**: trades were hard-indexed on `yes_price`, and because the book was written after trade normalization, one field-name mismatch cost 100% of D3 data (books included). Fixed: candidate-name field resolution (+ YES price derived from NO price), unreadable records skipped AND counted (`dropped_unparseable`), venue key-set logged once for diagnosis, malformed book levels skipped, book written before the trades leg is touched. Suite **102 passed, 3 skipped**. **Fleet planning (D-050):** tracks D (Gamemaker statistics — the frontier-credit track) and E (manifest linter + synthetic market data) added alongside A/B; per-track model/effort tiers set by whether a mechanical oracle exists; worker reports go in PR bodies so the integrator reads them via MCP. **Supabase connector** parked back on the user's work org — future migrations go through the CLI with a project-scoped token, so no re-scoping. **Next:** user runs Kalshi `--once` again + QC `--once`, wires Slack webhooks (step 3 = 'Blank app'), and launches Track D and/or E.
- **2026-08-05** — **Fleet delivered: four worker PRs, all CI-green, zero conflicts, zero interventions** — #14 Track A (options lab: BS/CRR/MC + greeks, **1,161-case QuantLib grid**, 1,238 tests; the oracle caught a theta sign bug and an unstable CRR gamma), #13 Track B (EDGAR loader with known_ts=filing-time enforced by test + `docs/D-007-equity-data-analysis.md` recommending EODHD ~$22/mo), #12 Track D (purged CV, DSR, PBO/CSCV, plateau — **best-of-200-noise: undeflated PSR 0.9996 → deflated DSR 0.67 → fail**, the project thesis working), #11 Track E (manifest linter + synthetic generator with planted-leak mode). Held unmerged pending review of ~20 flagged methodology choices across all four tracks (not only D — Track E's `predicted_sign` enum and 40-char mechanism floor define what gets rejected at intake and need user ratification). **D3 progress:** post-D-051 run parsed **34,809 trades (from 0)** but `book_rows=0` across 347 markets, and the diagnostic was silent because book and trade shape-warnings shared one latch — **D-052**: per-kind latches reporting every distinct shape, object-form levels, renamed side arrays, and the orderbook's real keys logged when no side array is found. **D-053 + SPEC v1.5:** the VPS becomes the PRIMARY recorder under systemd (`Restart=always`), Phase 0 acceptance amended from "both nodes" to "the primary recording node", second-node redundancy moved to Phase 5; the laptop may now sleep freely. Slack webhooks are in `.env` (3 vars, appended twice — dedupe command sent). **Next:** user provisions the DigitalOcean droplet from docs/runbook.md, re-runs Kalshi `--once` for the book diagnosis; Claude reviews and merges A/B/E and brings the ratification list.
- **2026-08-05 (cont.)** — **Integrator review of the worker fleet.** Verified rather than trusted: three-dot diffs show all four tracks are **pure additions with zero files outside charter scope**; merged A+B+E locally → **1,451 passed, 3 skipped**; QuantLib grid re-run here at **1,161 passed**; EDGAR's two-timestamp invariant verified empirically (Q1 ending 2026-03-31 filed 2026-05-01 → known_ts 31 days after event_ts, and an undated fact is DROPPED not imputed); synthetic generator verified schema-valid clean / 100 leaked rows under planted_leak / deterministic per seed. **Merged: #14 Track A (D-054), #13 Track B (D-055), #11 Track E (D-056).** Branch protection correctly refused the first merge attempts (stale branches) — each was updated onto current main so CI re-ran before merging. **PR #12 (Track D) deliberately NOT merged**: 11 flagged methodology choices sit under the statistics every future verdict depends on. **Five items escalated to the user** — Track E's `predicted_sign` enum and 40-char mechanism floor (both define what gets rejected at tribute intake), and Track D's enforced embargo floor, N=1 DSR degradation, and the plateau median>0 condition (which is *stricter* than RULES §2 states, so it needs explicit sign-off rather than integrator ratification). Open integration debt recorded: `sr_variance` is caller-supplied because `trials.py` has no SR-variance query; EDGAR is unverified against the live SEC API; `EDGAR_IDENTITY` missing from `.env.example`; no `config/d2_universe.yaml` yet. **Next:** user provisions the droplet (critical path — the 72h clock cannot start on a sleeping laptop), ratifies the five escalations, runs Kalshi `--once` for the book diagnosis and the Slack dedupe+test.
- **2026-08-05 (cont. 2)** — 🟢 **THE 72h CLOCK IS RUNNING.** VPS `commonwealth-recorder` (DigitalOcean, 64.225.31.215, NYC3, Ubuntu 24.04, $6/mo — the project's first recurring infra cost, ledger updated) provisioned and recording under systemd `Restart=always` from **2026-08-05 19:33:24 UTC**, node=vps-nyc3, Kraken BTC/ETH/SOL spot l2_book+trades at max_depth=10. Preflight `OK kraken reachable (1430 symbols)`. Unlike the three prior attempts this clock survives process crash, droplet reboot, and a closed laptop — the laptop is now a dev machine with no role in recording (D-053). **Slack alerting confirmed** end-to-end (test posted True to #qc); the VPS `.env` still lacks the webhook URLs, so its alerts are log-only until added. **D-058**: the 347-market run produced 35,806 trades but book_rows=0 with NO diagnostic, because the client's `.get("orderbook") or {}` destroyed the evidence before the D-052 reporter could see it — same lesson as D-047/D-052 one layer up; the client now reports the envelope and falls back to treating the payload as the book. **CLAUDE.md rule 6 extended** (user request): every operator command goes in a fenced block, never inline in prose. **Next:** stop the now-redundant Mac recorder, add Slack URLs to the VPS .env, re-run Kalshi `--once` for the book envelope, then Phase 1 loaders against real recorded data.
- **2026-08-06** — Integrator changeover verified per protocol. Reality vs handoff: main == `368771e` (the #25 handoff-refresh merge; handoff's `87afc82` was simply pre-#25), working tree clean, **no open worker PRs** (round-2 F/G/H/I charted, not yet launched), suite reproduces at **1,513 passed / 3 skipped** exactly — the fresh build container first showed 351/5 until `requirements-optionslab.txt` (QuantLib grid runs as one module-skip without it) and `requirements-services.txt` (one mlflow-gated test) were installed; code drift zero. One environment fact recorded: **this build container has no `ssh`**, so all VPS verification/actions route through the operator via runbook blocks — the handoff's "ssh the VPS" step is not executable from here. One protocol gap noted: the 2026-08-05 D-059..D-063 session refreshed the handoff but wrote no session-log entry (content survives in the handoff + DECISIONS). Work: **D-064** settles the two open handoff choices — QC audits the VPS store IN PLACE (read-only beside the writer is ArcticDB-supported; the 72h acceptance is evidenced by this report, not by quiet Slack), and the **Kalshi poller launches on the VPS as its own systemd unit against the same store** (LMDB serializes cross-process writers; ArcticDB's constraint is same-SYMBOL writers and the libraries are disjoint; both home-node `--once` runs already wrote beside the live recorder clean). Runbook: VPS QC + poller-launch sections added; the update-code block now warns that `systemctl restart` mid-clock resets the 72h window (`git pull` alone is safe). **Next:** operator runs the three VPS blocks (status check → QC audit → poller launch); D-060 deploys via recorder restart AFTER ~2026-08-08 20:15 UTC; round-2 tracks F (first) /H/G/I launch from docs/parallel-tracks.md when operator opens worker sessions.
- **2026-08-06 (cont.)** — 🟢 **D3 IS LIVE CONTINUOUSLY** — `commonwealth-kalshi` installed and `active` on the VPS (operator-verified). **All four round-2 worker tracks delivered PRs within 10 minutes of each other**: #29 F loaders+lookahead, #30 H costs, #28 G Arena, #26 I Mission Control — review queue, none merged yet. **D-065 answers the operator's "can Claude ssh to the VPS permanently" question with a measurement, not a guess**: port 22 does not leave the container (TimeoutError; only HTTPS through the proxy does), so installing an ssh client fixes nothing — and giving an agent root on the tape box is the wrong goal regardless, since `systemctl restart commonwealth-recorder` is precisely how the clock dies. Chose a read-only push channel instead: `tools/vps_status.sh` (read-only by construction) publishes a status snapshot to `ops/vps-status`, which any session reads via the GitHub MCP; CI now ignores that branch. Token+timer held for operator approval; the bare paste-back form works today and collapses three ask-blocks into one. **D-066 — a real data-integrity find, not a cosmetic one**: `dropped_unparseable=1601` per cycle (**4.2% of D3 trades**) has been present and unexplained since 2026-08-05; traced to the one drop path in `normalize_trades` that logs nothing (`size < 1`, reached only by payloads that parsed fine), so the loss was invisible by construction. The path now reports the RAW count value; rounding semantics deliberately unchanged until one live cycle says whether `count_fp` is fractional. **Operator-instruction rule tightened**: today's Block 1 was swallowed by the SSH handshake (multi-line paste after a bare `ssh` line) and the QC audit silently never ran — all VPS blocks are now single quoted `ssh` lines. Suite **1,515 passed, 3 skipped**. **Next:** the four PR reviews (F first — it builds the lookahead oracle nothing else checks), the still-outstanding QC audit, poller restart for the D-066 evidence.
- **2026-08-06 (cont. 2)** — **Track F MERGED (PR #29, D-067) — Phase 1's lookahead acceptance criterion is MET.** `tests/lookahead` now runs **36 passed, 0 skipped**; the three placeholder audits have a real subject in the new `cornucopia/loaders/` package (PIT store contract, `PITLoader` with a two-timestamp guard, `PITUniverse`, reference causal features). Reviewed by verifying the claim the worker could not verify for itself: a detector validated only against its own author's planted leaks is circular, so the integrator re-implemented audit #1 from first principles and ran it against three leaks the worker never wrote — centered `(t-w/2, t+w/2]` window, full-sample mean, `shift(-1)` next-trade price. **All three caught; honest `trailing_return` byte-identical across three cutoffs**, with vacuity guards. Scope verified pure-addition across 10 files. Suite on merged main: **1,570 passed, 0 skipped**. Debt recorded in D-067: the loaders have **only ever run on synthetic data** (nothing has read the real VPS store), `_causal_frame`'s `ts_col` parameter is a documented leakage affordance in production code, and `tests/lookahead/README.md`'s status table is stale. **Still open: PRs #30 (H costs), #28 (G Arena), #26 (I Mission Control) — unreviewed.**
- **2026-08-06 (cont. 3)** — 🟢 **ALL FOUR ROUND-2 TRACKS MERGED — the entire Phase 2 cost stack and Arena core landed in one night.** #30 Track H (D-068), #28 Track G (D-069), #26 Track I (D-070). Suite on merged main: **1,716 passed, 1 skipped** (the skip is the streamlit-gated dashboard test). Each was reviewed by testing the claim the worker structurally could not test for itself. **H (costs)** — the carve-out check came first: RULES §3 is pre-registered and not mine to amend, so it was read line-by-line against the code and H *implements* it rather than changing it (entry-tier fees, venue-cadence funding, L2-simulated slippage, √-impact with Y from literature). Then checked for optimism specifically, since a too-generous cost model is exactly how losing strategies look profitable: a 42-cell size×urgency sweep must never return a negative cost (min **+25.24 bps**), the pure-maker leg stays positive because adverse selection defaults to the half-spread and zeroes the maker's edge, Kalshi 100 @ 50¢ = $1.75 exactly and rounds **up**, impact scales exactly √ (4× notional → 2.000000×). Ratified funding accruing on `event_ts` as outcome accounting, not a two-timestamp exception — inert today since Kraken spot has no funding. **G (Arena)** — verified `event_ts` is causally inert *and the converse*, that perturbing `known_ts` changes output, without which "inert" would be trivially true; used a momentum strategy the worker never wrote. Found minor debt: `Order` validates size/urgency but not `side`, so a plain string constructs fine then fails deep in the engine. **I (Mission Control)** — the read-only invariant is the only thing that matters, so an `insert()` was injected into `data.py` to confirm the guard test actually fails, then reverted. **The honest caveat across all four: nothing here has touched real recorded data.** Every cost parameter is a documented GUESS, `costs.calibrate` has never run against the VPS store, and the loaders have only seen the synthetic generator. **Next:** the QC audit (still never run), the D-066 poller evidence, and pointing the loaders at the real store once the 72h clock completes.
- **2026-08-06 (cont. 4)** — Operator ran both blocks; one worked, one exposed a design flaw of mine. **QC audit FAILED: `exit=137`, `Killed`, no report** — the OOM killer on a 1 GB droplet. Root cause: `_audit_feed` read the whole 24h window into one DataFrame, so audit memory scaled with the history audited and was guaranteed to fail exactly as the tape got valuable. **D-071 also corrects D-064**: that decision justified running QC on the recording node because the audit "only READS", which is true about concurrency and silent about memory — the OOM killer picks the largest resident process, not the reader, so the acceptance audit could kill the recorder and reset the clock it exists to evidence. Conclusion survives, justification did not; the general lesson is that **on a single node, resource exhaustion couples processes that share nothing else.** Fix: the window is read in slices (`QC_CHUNK_MINUTES`, default 30) so peak memory tracks the slice, not the window. The subtle part was gap detection — a naive per-slice scan silently loses gaps straddling a boundary, meaning the acceptance evidence would have *improved* under memory pressure; `GapScanner` bridges boundaries and two tests pin it (equivalence at six chunk sizes, plus the boundary gap directly). **D-066 answered on its first live run**: dropped counts are `'0.21'`, `'0.01'`, `'0.33'`, `'0.03'` — genuinely fractional, so `int(round(...))` explains all 1,620. **But D-072 records what that does NOT settle**: either these are dust (4% lost, nothing stored wrong) or `count_fp` is scaled by 100 like D-059's prices, in which case every recorded trade size is 100× too small and invisible. Multiplying by 100 because it fits the pattern is the guess this project forbids, so `tools/kalshi_count_probe.py` samples the live distribution and names the reading instead. **Operator approved the D-065 status token.** Suite **1,719 passed, 1 skipped**. **Next:** confirm the recorder survived the OOM (clock intact or not), swap + re-run QC, run the count probe, install the status timer.
- **2026-08-06 (cont. 5)** — Two operator questions, both answered by measurement. **Can a session read the VPS live? No — and D-065's stated reason was too narrow.** Raw TCP to the droplet on 443/80 *connects*, which suggested a status endpoint might work; it does not. The proxy answers **403 to CONNECT for any host not on its allowlist** (verified against `example.com:443` and the droplet), so the constraint is **host allowlisting, not port filtering** — the droplet is unreachable on any port by any protocol, and push-to-GitHub is not one option among several but the only one that exists. **D-073** therefore reshapes the cadence: poll every 2 minutes, publish only when *material* state changes (unit states, restart counts, deployed commit, disk bucket, QC verdict, recorder error/OOM signatures — deliberately not the wall clock, which would make every poll a "change"), plus an hourly liveness beat so silence means "publisher alive, nothing happened" rather than something unknown. A restart is readable in ~2 min; a quiet hour costs zero pushes. **D-074: the repo is PUBLIC (verified) and should go private.** Public currently buys nothing — no readers, no paper — while publishing the droplet IP, systemd layout and Supabase ref, and the status branch is about to publish live telemetry including log tails. SPEC §18's "public repo" is an end-state publication event, not a live broadcast during construction; from Phase 3 the repo carries tribute mechanisms, where publication destroys the edge being measured. Caveat recorded: the IP has been public since 2026-08-05 and must be assumed known — a firewall on port 22 is the real control, not repo privacy. **One real cost surfaced:** private repos get 2,000 free Actions minutes/month, and this CI runs the suite **twice per push** (the `push` and `pull_request` events both fire on the same commit, ~6 job-min/push). Restricting the `push` trigger to `main` halves it and weakens nothing — proposed, not made, because workflow edits get operator sign-off. **Next:** unchanged operator queue (OOM check, swap, QC, count probe, status token) plus the private-repo flip and the CI double-run fix.
- **2026-08-06 (cont. 6)** — 🔴 **THE 72h CLOCK RESET.** Operator ran the OOM post-mortem: `NRestarts=0` but `ActiveEnterTimestamp=2026-08-06 06:18:08 UTC` — the recorder process is 10h younger than the clock it was evidencing, so the zero-gap window restarts from 06:18 and completes ~2026-08-09 06:18 UTC. **The OOM did not cause it**: the kernel killed PID 11135, which the earlier terminal identifies as `run_qc.py`, and NRestarts=0 proves systemd never auto-restarted. A zero counter with a fresh timestamp means a manual restart or a reboot — not ordered by this session, and this session made every commit on main tonight, so a parallel session is the likely source. **Cause recorded as unknown rather than guessed**; `uptime -s` distinguishes reboot from manual restart. Swap (2 GB) is now active. **The QC audit still has never produced a report** — the streaming build hung: D-071 sliced every feed to bound memory, but D3 has ~700 Kalshi market feeds of a few hundred rows each, and slicing those at 10 minutes over 24h is ~100,000 reads (D-075). Fixed by making chunking **conditional on feed size** (cheap `row_count()` probe; ≤250k rows reads once; unknown size assumes large) with an equivalence test pinning that the fast and sliced paths agree — speed must not be a correctness knob any more than memory was. Also added progress logging: the run was not merely slow, it was **silent**, the fourth time this project has confused a quiet process with a working one (D-047/D-052/D-058/D-066). **`ops/operator-log.md` created** at operator request: parallel sessions share nothing but this repo, so every completed block now gets one append-only line (successes, failures AND hangs) the moment its result returns — CLAUDE.md rule 7 amended. This session had re-asked for four blocks the operator had already run elsewhere; there was no way to know. **Next:** re-run QC on the adaptive build (short window first), establish what restarted the recorder, then leave the new clock alone until 2026-08-09.
- **2026-08-09 (merge sweep + turning point)** — **ALL EIGHT remaining worker deliverables reviewed and merged in one session (#91–#98) — Rounds 11/12 complete, the fleet's queue is EMPTY for the first time since D-048.** Per-PR verification under D-105/D-088 recorded in D-113 (highlights: AY's fill-sim harness reproduced to the last digit; BB's 84 cvxpy tests by hand + RULES §5 verified verbatim, merged under the operator's in-session instruction as the D-037 capital approval; AW's 49+4 reproduced exactly). Two findings drove same-day integrator work: **red-team H1 closed** (D-115 — `Verdict`/`TributeRecord` now refuse empty blocker lists; AW's strict xfails converted to live guards) and **AY's two consequences recorded as D-114** (recorder book stream depth-capped → integrator fix scheduled post-acceptance; Amendment 4's BTC/ETH spread params rest on 9/200 + 3/200 silently-filtered samples → partial-revert recommendation awaiting operator decision). Also: `paper/tests` → `tests/paper` (CI now runs the 19 build tests AX's charter couldn't place), requirements-allocator header updated for the sanctioned `costs` import, D-112 (lazy mlflow) formally recorded, **`docs/turning-point.md` written and adopted as the roadmap (D-116)** — the project's mode switches from building the machine to running it. Union suite verified on merged main (all gated deps except empyrical) — counts in D-113/CI. Process notes: AW/BD ended without opening PRs (D-100, twice); BC self-diagnosed and self-updated on the pre-#90 CI break — cited as the worker standard. **Post-sweep, same day: operator approved the D-114 recommendation → RULES Amendment 5 applied (D-117)** — BTC/ETH spread params reverted to the pre-registered guesses via a rescission layer in the calibration report (decision trail preserved: withheld → promoted → rescinded), SOL's validated measurement kept, the calibrator now loud about dropped samples (<50% survival = non-adoptable), and the AY pins re-frozen to historical constants.

---


## SESSION HANDOFF — 2026-08-12 ~08:15 UTC (read this first)

**THE 72h CLOCK COMPLETED at 2026-08-12 04:54:47 UTC.** Phase 0 acceptance is
now an EVIDENCE step, not a wait: operator runs the 72h QC block
(docs/first-trial-runbook.md Step 2) and pastes the tail; integrator judges
zero interior gaps and records acceptance in DECISIONS + ticks the Phase 0
box. Recorder restarts are now permissible ONCE that evidence is banked.

**OPERATOR ANSWERS RECEIVED 2026-08-12 (in-session, binding):**
1. **verdicts.outcome migration: APPROVED** with "do your due diligence" —
   verify the drafted migration against funnel/store.py's write path, then
   apply via the versioned file. NOT yet applied.
2. **Supabase: the operator is re-scoping the MCP connector to the lucien
   org** (which holds the commonwealth project) TEMPORARILY. While scoped:
   (a) inspect the live schema — specifically whether the 2026-08-05
   mechanism-floor migration (length(trim(mechanism))>=200) was ever applied;
   (b) apply the approved verdicts.outcome migration (+ the mechanism-floor
   one if missing — it was approved in the D-057 era); (c) do NOT apply the
   other five drafted audit migrations without item-by-item approval;
   (d) set up a durable path for later (project-scoped token + Supabase CLI
   on the home node was the D-048 plan) because the operator will scope the
   connector BACK to their work org afterward. Log everything to
   ops/operator-log.md and DECISIONS.
3. **Sweep grid: operator wants trial count DYNAMIC, not fixed** — goal is
   continuous strategy testing. Integrator position to present: the system
   already IS dynamic (every cell registers; DSR deflates by whatever N
   becomes; 9 was one run's cost, not a cap; 3 steps is the minimum that
   reaches the pre-registered ±50% endpoints). Get an explicit yes that 9 =
   minimum honest grid for run #1, and fold "continuous testing" into the
   methodology doc below.
4. **API key: operator will connect one, but FIRST wants the full testing
   methodology outlined** so the LLM audit fits a complete system. ~~OWED~~
   **DELIVERED 2026-09-14: `docs/testing-methodology.md`** (the key was
   connected in the meantime; the doc is the reference it was asked to be).
   Original ask: docs/testing-methodology.md — plain-language end-to-end pipeline
   (hypothesis → manifest → registration [crystallizes holdout, D-120] →
   gauntlet 8 gates [where the step-1 LLM audit sits, cheap tier ≈ cents] →
   verdict → bench → holdout → live), what each stage costs (trials, money,
   time), what is built vs pending. This gates the key, which gates the
   first gauntlet.
5. **PR #122 (recorder book fix): APPROVED and now MERGED to main.** Deploy
   to the VPS is the remaining step — after acceptance evidence, via runbook
   blocks; needs a recorder restart (now allowed once evidence is banked).

**OPEN PR: #124 (arena honesty — gap-flatten P&L + L2-walk ratchet).**
UNMERGED because this session ran out of context before independent
verification. Next session: hand-run tests/arena, tests/arena_smoke
(pyarrow), tests/lookahead per D-105/D-088, then merge. Its PR body carries
four dispositions including one arena_smoke test that now fails BY DESIGN
(the old full-fixture lookahead ladder was gap-contaminated) and a newly
pinned BookTracker defect. D-124 entry owed at merge.

**Merged this stretch**: #123 (negative-cost/R²/NaN fixes, D-123) and #122.
Main is green. The clock being complete + #122 merged means the sequence is:
acceptance evidence → deploy book fix → clean tape accrues → recalibrate
BTC/ETH (Amendment 5's precondition: AY harness scores VALIDATED).

**Standing**: D-065 status token has no expiration. Never pipe pytest to
tail. CI installs no native deps (D-088). protobuf<7 after streamlit.


## Session log (continued)

- **2026-08-29** — Re-orientation after a 17-day pause; state verified from GitHub + Supabase directly.
  **Findings:** (a) local checkout was 349 commits behind main on a dead branch — fast-forwarded;
  (b) **branch protection on main is NOT actually enabled** (`protected: false`; protection API returns
  403 "Upgrade to GitHub Pro or make this repository public") — the 2026-08-03 checklist tick is wrong;
  decision on Pro/public/accept is HELD by operator; (c) Supabase project was auto-paused (free tier)
  — restored; operator granted standing authority to restore without asking (recorded in assistant
  memory, applies at session start); (d) **the VPS recorder died 2026-08-16 (OOM), SEGV'd 08-17, and
  filled the 24G disk 2026-08-24** — 52k crash-loop restarts since; **no D1/D3 data recorded since
  08-24**; both systemd units stopped by operator (nothing corrupting; store intact at 21.6 GB,
  book_l2 at 228 B/row wants a D-094-style rebuild). **The Aug 9→12 clock window is uninterrupted —
  Phase 0 acceptance evidence is still bankable.** Data-strategy question opened by operator
  (own-recorder fault-heaviness): Tardis.dev identified as vendor candidate (Kraken L2 incl.
  1000-level books, free first-of-month samples); hybrid recommended; DECISION PENDING, VPS resize
  parked behind it. (e) Operator's 2026-08-10 visual reference located on disk
  (`~/Desktop/Commonwealth/ideas (Abel)/Commonwealth System Map Template.png`); **Arena Map rebuilt
  to it** (D-124): starfield, confetti burst, medallion anchors, branching constellation chains,
  serif caps outside a widened canvas; map now leads the index page; new `tools/bundle_capitol.py`
  produces a single-file offline Capitol; root `README.md` written for academic presentation.
  579 capitol tests green. Operator asks queued: platform "launch" for outage monitoring +
  live-balance watching (read-only, D-030-compatible; hosting path = Tailscale per visual-layer
  plan; balances arrive with Phase 4 reconciliation feeds); design-collaboration loop proposed.
  **Next:** operator ratifies map direction; Supabase key into `.env` lights verdicts/trials tiles;
  bank Phase 0 QC evidence; data-strategy decision; then PR #124 verification + merge.
- **2026-08-29 (cont.)** — Supabase key wired into local `.env` (new sb_secret key, API Keys page);
  exporter now reads the database: verdicts/trials flipped `unavailable` → honest `empty`, Gauntlet
  zone AWAITING. **Visual layer round 2 (D-125, PR #126):** index = map-only full-viewport universe
  (floating brand + live health chip), cockpit → own page, `VM.incidents()` health board (provable
  outages only, each row expands to its fix — currently showing the real QC FAIL, 2,461 gaps),
  ambient motion behind prefers-reduced-motion, fragment hrefs admitted to rules.js/mirror.py in
  lockstep. Suite 583 green; PR #126 carries README + D-124 + D-125, checks green, UNMERGED.
  **Launch state:** operator installed Tailscale on Mac + iPhone (GitHub sign-in) ✅; VPS side
  blocked on ONE operator command (truncate the 109MB crash-loop syslog — classifier bars Claude
  from log deletion on the server; command in the 2026-08-29 reply), then: tailscale install →
  operator clicks auth URL → deploy + serve unit + export timer. Supabase key still to be copied
  to VPS `.env` at deploy time. **Visual layer PAUSED by operator** pending a resource-scouting
  session (separate session, RESEARCH_QUEUE.md as the handoff surface, proposals only — no
  adoption without ratification).
- **2026-08-31 (resource-scouting session, branch `claude/commonwealth-resource-scout-rqg03g`)** —
  The chartered scouting session ran: no code, no SPEC/RULES edits, proposals only.
  Idea-integrity check first (D-001..D-125 + `docs/external-libraries.md` + this queue): rejected
  families left alone; 13 genuinely-new candidates triaged into a **PROPOSED 2026-08-30 block in
  RESEARCH_QUEUE.md** with license/cost/leakage-risk diligence per entry. Headlines: **Tardis.dev
  diligence advanced but the exact quote is widget-only** (Kraken spot since 2019-03-30, 1000-level
  books since 2026-07-10, min order $300, third-party cites Pro ~$599/mo — operator pulls the real
  number in ~2 min); **CryptoHFTData found — currently-free Kraken L2 UPDATE history** (launched
  2025-07), proposed as a $0 trial to diff against our own tape and to feed the data-strategy
  decision; **Kraken's own free full-history trade/OHLCVT CSVs** proposed for Phase 7 regime
  backfill; **healthchecks.io dead-man's-switch** proposed as the fix for the silent 13-day
  recorder death; **LiteLLM** proposed as Track BD's live cheap-tier client seam with Ledger spend
  telemetry; **`arch` SPA/MCS** proposed as a report-only second multiplicity correction beside
  DSR/PBO; jump-model regime tooling referenced for Phase 7 **with a walk-forward-labels leakage
  constraint recorded now**; RD-Agent rejected (industrialized grammar-mining). Ranked shortlist
  in the queue block. **Nothing is adopted — every verdict awaits operator ratification**, and
  ratified adoptions get DECISIONS entries then. Suite untouched (no code changed).
- **2026-09-06 (operator-supplied resource review, branch `claude/commonwealth-resource-scout-rqg03g`)** —
  Merged main (D-126/D-127) into the branch first. The operator supplied nineteen resources with
  explicit permission to adopt whatever makes the project better for jobs/profitability/experience;
  each was read from primary sources (GitHub/PyPI/Drive) or search where the proxy blocked the site.
  **Ratified (D-129):** London Strategic Edge adopted *scoped* — a free 133B-tick archive with **no
  L2 depth**, so NOT the D1 recording fix, but a $0 D2 price source pending its delisted check
  (re-opens D-007/D-063 conditionally); Hermes Agent adopted as a read-only **Steward** (watching
  yes, optimizing no; after trial #1; off the tape box); skfolio adopted for Phase 7; Nautilus
  Kraken Spot/Futures adapters recorded stable (Phase 5 de-risked). **RULES Amendment 6 (D-130):**
  H11 Kraken passive quoting (pre-registered as the Cryochamber's fee-tier occupant) and H12 Kalshi
  binary market-making (the one plausible money-maker at our capital) — slate now twelve. Rejected:
  TradingView-MCP sweeps, Freqtrade, AutoHedge (re-checked), Marquee tools, Kite/Groww,
  Hyperliquid-as-venue, MT5. SPEC v1.6; turning-point C11–C15 queued; full doc
  `docs/resource-review-2026-09-06.md`. No code changed; suite untouched.
- **2026-09-06 (cont.)** — Operator answers actioned: Amendment 6 **kept**; **merge** requested →
  PR #128 opened (docs-only + `tools/lse_probe.py`); "LSE key in" logged. Operator direction:
  **Hermes as a queryable Quantbot in the Capitol** → D-131 (same-origin proxy path, browser holds
  no secret, read-only by mandate), `docs/steward-mandate.md` written (binding), SPEC §10/§15
  amended, **Round 14 Track CB chartered**. Second pass from primary texts on the operator's
  depth challenge → D-132 (LSE tick schema has no venue/depth — confirmed; `economic_calendar`
  for H12; KMM parameter vocabulary; gs-quant offline module as dev-oracle; OpenBB referenced,
  Workspace rejected; broker-MCP image verdicts stand). `docs/obsidian.md` + `journal/` scaffold
  (BRIEFING §D decision journal) added; `.obsidian/` gitignored. Doc-reading tests re-run before
  merge (counts in the PR).

- **2026-09-06** — Operator approved the migrations and asked to get value from the recorder data
  while a vendor search runs. **Supabase:** mechanism-floor migration found ALREADY APPLIED but
  unrecorded in the migration ledger (closes the 08-12 handoff's open question); `verdict_evidence`
  applied — `judged` now admitted, so the verdicts of tributes that PASS the gauntlet finally have
  a row (v1 recorded only the failures, inverting RULES §7). `funnel/store.py`'s `VERDICT_OUTCOMES`
  updated in lockstep, one test flipped; 195 funnel+intake tests green. The other six drafted audit
  migrations deliberately NOT applied. **Data (D-128, `docs/recorder-data-usability.md`):** new
  `tools/stream_window.py` brings a window off the full droplet with zero droplet disk; the
  accepted 72h window is now on the Mac (`data/accepted-window/`, gitignored) and self-verified
  against the QC counts. `trades` is clean and adopted — 198,832 rows, $287.2M notional, zero
  two-timestamp violations, zero imputed event_ts, measured ingest latency p95 76.4 ms; one defect
  found (`trade_id` NULL on every row — no dedup or venue join key, close before first live fill).
  Legacy `book_l2` REFUSED for price-level use: BTC/ETH crossed in 120/120 sampled states, zero
  snapshot anchors, 100% imputed event_ts; the truncating replay that rescued `fixtures/real/` does
  not generalise. SOL reconstructs but its 4.7% impossible-print residual equals its own spread, so
  Amendment 5 stands and SOL is shape-only. **Blocked:** the in-place store rebuild is arithmetically
  infeasible on 24 GB (D-128) — the recorder cannot restart, and no trustworthy BTC/ETH book can
  exist, until the operator picks the droplet resize or authorises archive-then-delete of
  `kalshi_book`. **Tailscale:** previous auth URL expired unclicked; tailscaled restarted and a
  fresh URL issued — the serve step is the only thing between here and phone access.

- **2026-09-06 (cont.)** — **THE CAPITOL IS LIVE ON THE TAILNET.** Operator authenticated the
  droplet into `abelmeyer.github`; served at <http://commonwealth-recorder.tail9df440.ts.net/>
  via `tailscale serve --http=80` (the HTTPS form hangs — no certs enabled on the tailnet).
  Verified: HTTP 200 serving the real Arena Map, snapshots 3 min fresh, verdicts/trials reading
  Supabase live, and **not** publicly reachable (public IP HTTP 000 on :80 and :8765). Runbook
  section written (`docs/runbook.md`). This closes the D-045/D-046 phone-access goal and gives the
  project a self-watching outage monitor: the exporter refreshes every 10 min, so if it or the box
  dies the freshness banner ages into amber/red by itself. PR #127 merged (`719638b`).
  **Disk/data-source decision deliberately PARKED by the operator** pending a data resource they
  are evaluating — the recorder stays stopped, and no trustworthy BTC/ETH book accrues until it is
  taken (D-128). Everything trades-only is unblocked and runnable today.
- **2026-09-06 (cont. 2)** — Operator ratified the 2026-08-30 block (D-133; C16–C20). **LSE probe ran on the
  home node (D-134): DELISTED FAIL → D2 stays deferred on the D-007 path; VENUE FAIL confirmed; CALENDAR PASS
  (UTC release datetimes → H12 blackouts, C21); PIT PASS (filing/accepted dates → EDGAR cross-check); MACRO
  FAIL.** Obsidian-as-visual-layer question answered NO / Obsidian-style graph YES (`docs/atlas.md`, idea #3);
  Atlas v1 prototype (191-node record graph) published and judged "right direction" with big changes → v2
  prototype: destination nodes only, scoreboard, central dial with cursor-following needle (red idle / purple
  miss / blue hit), phone-first (`docs/prototypes/`). Quantbot build (Track CB) starts next in this session,
  backend first (exporter snapshot, Hermes profile, proxy), page after the landing redesign settles.
- **2026-09-06 (cont. 3)** — Operator design round on the Atlas: seven destinations agreed (Costs → Data,
  Rules → Research, Quantbot = bottom-right chat box); dial centre = **all-time profitability** (green +/red −,
  click → breakdown: trading P&L live · paper shown-not-counted · trading costs · operating costs · net; today
  −$21 est. from `ledger/`); scoreboard rows green/red by PnL, live marks while a pod is live, click → open
  positions, "All transactions →" button, filter chips. Prototype v2.1 published; `docs/capitol-pages.md`
  written as the **Claude Design brief** (constraints, per-page must-shows, empty states, data contract).
  **District focus asked by the operator → `docs/district-focus-2026-09-06.md`: recommend D3 (Kalshi) as the
  live district; D1 keeps recording + trial #1 still runs; D2 parked; options = Lab research at $0.** Awaits
  the operator's word → D-135. Dedupe block printed 0 → the key was only in the shell; re-add steps issued.
- **2026-09-07** — Operator pushed back on the equities verdict (employer value) → **verified: Duke's library
  subscribes to WRDS incl. CRSP** — survivorship-free equities at $0 under an academic licence, paper-only D2
  fits; recommendation revised to **D3 live + D2 research via WRDS** (`docs/district-focus-2026-09-06.md`
  addendum; queue rows). gs-quant verified from `session.py`: OAuth client login gates data/pricing;
  `event_study`/`tca` usable offline as oracles. Dial redefined per operator: **money in the system** (equity of
  trading accounts) with a smaller all-time up/down, running costs only (Ledger split `llm_build`/`llm_run`),
  paper P&L only on Testing/Trading; prototype + brief updated. `docs/continuous-testing.md` written (how the
  Mentor/Warden loop answers "constantly test new and revived strategies"). Operator's LSE key appeared in a
  pasted screenshot → rotation advised; `.env` now holds one key line.
- **2026-09-07 (cont.)** — Operator: LSE key regenerated and re-entered (`.env` has one key line); dial edit
  clarified (title arc at the top, dial centred); live marks = A (public feeds); **no weekly Mentor limit →
  D-135 "unbounded drafting, bounded registration"** (SPEC §10 v1.6); Atlas landing decisions → D-136.
  `docs/design-prompts.md` written: Prompt 0 (rules) + six copy-paste page prompts for Claude Design.
  WRDS: Duke page shows the standing summer banner; eligibility text says masters/undergrads need a
  Duke course or an RA role in summer, year-round otherwise — registration guidance issued (faculty
  sponsor named in the request). Morgan Stanley: no public quant/data resources (Lag-Llama is a
  forecasting model, not data); friend = memo reader / mentor, compliance boundary noted. Prototype v2.3.
  Process note: the previous commit's message named D-135/D-136 before the entries existed (a script
  aborted mid-way); this commit carries them — the record is complete as of here.

- **2026-09-07 (cont. 2)** — Operator: Atlas needle spun the long way past nine o'clock → prototype **v2.4**
  (unwrapped angle; scoreboard and Quantbot clicks now count as hits), same URL, copied to
  `docs/prototypes/`. **WRDS account requested** (pending approval; district decision still waits).
  LSE read column by column from the site's footer (site blocked here; README 0.14.0 + PyPI + search
  copies + D-134): 1s candles and the raw tick tape are real but top-of-book and venue-blind → **D-138**,
  `docs/lse-site-map-2026-09-07.md`, C23 (print-match LSE crypto vs our Kraken trades; 1s depth test) and
  C24 (Observatory cross-asset daily prices, `known_ts = event_ts + 1 day`); backtester/ML studio never for
  tributes. Operator's "bar should only rise when a strategy beats it" → **D-137** declined with the
  plain-language reason in `docs/continuous-testing.md`; gap found and queued: the code judges DSR once at
  N-at-judgment and never re-checks alive tributes (C22). Testing brief + Prompt 3 gain the
  "N at judgment · bar then · bar today · still clears" line. Bar multiplier corrected (≈2.1× from 10 to
  1,000 trials, not 1.7×).
- **2026-09-08** — Design round. Operator paused everything else. Answered (in `docs/design-prompts.md`):
  `/design-sync` needs a design-system bundle the Capitol does not have (vanilla CSS, no React) → build a
  plain-HTML preview bundle, operator runs the sync on the home node; hand-off back via "Send to Claude
  Code Web". The video's seven skill collections cloned and read from source (all MIT): **adopt** Emil
  Kowalski `animate`/`review-animations`, Jakub Krehel `better-*`/`interface-review`/`break`, Meng To
  `no-ai-design-slop`/`audit-ai-design-slop`, Owl-Listener `visual-critique`; **reference** tastemaker
  (fetches assets/registries, writes style-lock files); **skip** garden `web-design-engineer`
  (React/CDN, "stunning over functional"), elaya `landing-page-design` (until the Phase 8 public page),
  Meng To's 81 effect recipes. Operator asked to make their own design system → yes: native Claude Design
  system seeded from the Capitol tokens; `capitol.css` stays the single source of truth; three guard-rails
  (tone meanings, dark-first by decision, system fonts or a one-line self-hosted-woff2 amendment).
  D-139 (adoptions) waits on the operator's "adopt".
- **2026-09-08 (cont.)** — Operator: "install and use these for the design" → **D-139**: 39 skills vendored
  into `.claude/skills/` (MIT; `THIRD_PARTY.md` with commits + invocation policy; tastemaker /
  web-design-engineer / landing-page-design user-invoked only). First audit run on the Atlas
  (`docs/design-audit-2026-09-08.md`): 16 findings, 9 fixed → **prototype v2.5** (phone layout rebuilt: labels
  13 px not 6 px; overlays exclusive; keyboard rows; chip hit areas; faint-text contrast 5.4:1; copy), 2 pass,
  3 taste calls for the operator (breathe glow, purple miss = unavailable tone, caps/dot chrome). Operator asked
  what Claude Design is for → answered in `docs/design-prompts.md` (optional; a click-to-edit canvas, not the
  design system; skills give the lift). Operator's WRDS/district/LSE items still paused by request.
- **2026-09-10** — Operator wants their preferences in the design prompts ("I want to choose the colors"): four
  questionnaire rounds, twelve answers → **D-140** design direction (space ground + starfield/haze, glowing
  baby-blue accent, lit/faint stars = has content/not yet, purple/red/green needle, Avenir Next + SF Mono, soft,
  balanced, twinkle + one reveal, two independent layouts, rows as name + chips, unavailable = red + ⊘). Prompt 0,
  Prompt 1 and the design-system paste block rewritten; preferences table in `docs/design-prompts.md`. Next:
  prototype **v3** re-skin at the same URL (operator asked for it right after the prompts).
- **2026-09-10 (cont.)** — Prototype **v3** published at the same URL (D-140 re-skin): space ground + 66-dot static
  starfield + haze behind the dial; baby-blue ring/ticks/title with halo; lit stars (Research, Data, Ledger)
  twinkle at 7 s, faint dashed stars for the rest; needle purple/red/green verified in-browser; Avenir Next
  display stack; scoreboard rows = name + chips (family, district, state) + note; one staggered 600 ms reveal;
  reduced-motion respected; all v2.5 accessibility measurements re-verified (phone labels 14 px, discs 23 px,
  chips 28/36 px, keyboard rows). `capitol.css` still unchanged (D-140 scope).
- **2026-09-10 (cont. 2)** — **The seven Capitol pages are BUILT (D-141)** from the operator's Claude Design
  project ("The Commonwealth Atlas review"; MCP connected after `/design-consent`), on real snapshots, inside
  the tested five-script architecture: `index.html` = the Atlas (dial + seven doors + scoreboard + breakdown +
  toast; the old Arena Map moves whole to `arenamap.html`), `ledger.html`, `research.html`, `data.html`
  (folds cockpit/calibration/fill-sim/safeguards), `testing.html`, `graveyard.html` (+ `#cryochamber` tab),
  `trading.html` (honest-empty). `capitol.css` now carries the D-140 palette; every number is a snapshot
  value or a RULE (dial = −running costs, $0.00 deposited by RULES §6; unavailable = red ⊘, never a figure).
  Behaviour in `boot.js` (event delegation, no new globals): unwrapped needle, miss/hit flashes + toast,
  breakdown, filters, row expand, tabs from hash, Quantbot pill/panel that says "not connected", phone
  layout with its own SVG and a collapsed scoreboard — all verified in Chromium (desktop 1440 + phone 390,
  touch). Skills pass applied (review-animations: 220 ms rise/pop, 160 ms press feedback, reduced-motion keeps
  opacity; accessibility: SVG `role=group`, visible focus on doors, no text < 11 px; slop audit: no invented
  metric). Exporter: new **`registry.json`** (RULES.md slate verbatim incl. both amendment spellings, holdout;
  CONTRACT v1.1) and `spend.json` + `subscriptions` + `lines`; VPS ledger rows added (est., Aug prorated +
  Sep). Fixtures regenerated (11 files × 3 worlds). **Tests: `tests/capitol` + `tests/capitol_site` = 794
  passed**, incl. new Atlas honesty tests and registry/ledger-extras tests. Next: operator reviews the pages
  on the VPS after merge (runbook block in the reply); strategy-detail page is the next design.
- **2026-09-10 (cont. 3)** — Operator: WRDS account approved; asked for the equities research setup and what
  else WRDS offers, and what the VPS is still doing / whether it can be focused on one asset class. →
  **D-142**: `districts/d2/wrds_source.py` (CRSP-backed `EquityDataSource`; D2 holdout refused at the source
  before any SQL; licence rule in code and docs), `tools/check_wrds_access.py` (preflight + inventory),
  `requirements-wrds.txt`, `docs/wrds.md` (what WRDS has per hypothesis, two-timestamp mapping per dataset,
  two operator blocks). 12 new tests, no network. VPS answer given from the runbook (recorder D1 Kraken,
  Kalshi D3 poller, Capitol export/serve, status timer); focusing it is a one-unit stop once the operator
  names the district — **D-135 still open**. Next: operator runs the two WRDS blocks and pastes the
  inventory; then the D2 universe loader replaces `config/d2_universe.yaml`'s fixture.
- **2026-09-10 (cont. 4)** — Operator: "I like D3 + D2" → **D-143** (SPEC v1.7 §4/§19): D3 Kalshi primary live,
  D2 research on WRDS/CRSP (D-142), D1 recorded → Arena with live deferred; the VPS is focused on D3 (stop +
  disable `commonwealth-recorder`; block issued, awaiting the operator's run and paste). WRDS Block 1 on the
  home node failed on `requirements-wrds.txt` (checkout without the branch) but wrote `WRDS_USERNAME`;
  re-issued with the branch fetch folded in. **Next actions:** (a) operator runs the VPS focus block → log the
  hour the recorder stopped; (b) operator runs the WRDS block → paste the inventory → D2 universe loader
  replaces `config/d2_universe.yaml`'s fixture; (c) **C25** teach QC/Health that a deliberately paused D1 feed is
  `expected: false` so the board does not alarm for a decision; (d) PR for this branch when the operator says.
- **2026-09-10 (cont. 5)** — Two operator-visible failures, one cause: blocks used `git checkout` where they
  needed `git pull --ff-only`, so the home node ran three-commit-old code (missing `requirements-wrds.txt`,
  pre-port Atlas) and a stale `http.server` held port 8765 → **D-145**, blocks rewritten in
  `docs/runbook.md` (§ "Update the home node to a branch", § "Look at the Capitol on the home node").
  Atlas re-cut as a faithful port of the operator's `Atlas.dc.html` canvas (stages, dial, letters arc,
  door angles, scoreboard, sheets — every number still a snapshot value or a RULE). **D-144**: the VPS
  keeps recording crypto as **trades only** (`config/d1_universe.yaml`); the book channel is off because
  our own QC refuses it (D-114/D-128 crossed books) and it is what filled the disk twice — D1/D2/D3 are
  each doing something real for $0 extra; the $12 resize waits for a book-dependent tribute.
  **Ledger** ported from `Ledger.dc.html` (three-column grid, gauge geometry r=104/20 ticks, the
  running-cost line with its items, the canvas's phone order). **Next:** Research, Data, Testing,
  Graveyard, Trading from their canvases; operator runs the WRDS, Capitol and VPS blocks.
- **2026-09-12 (cont. 6)** — Operator: "finalize the visual layer; fix any errors; optimise the layout for
  space on computer and mobile; then we wire up the rest." Research, Testing, Data, Graveyard and Trading
  re-cut as faithful ports of their canvases (72589f3); the layout audit (16 pages × 1440/390 × three worlds:
  console errors, sideways scroll, overflow, sub-11px text, duplicate ids) is clean; two real errors fixed —
  the index emitted the Quantbot twice (duplicate ids, a second pill on short phones) and the phone Atlas
  stage was a fixed 844px, so the pill sat below the fold on shorter phones (now fits the viewport, floored
  at the doors + thumb zone) → **D-146**. Operator results pasted: WRDS preflight ✅ READY FOR D2 RESEARCH
  (inventory in `docs/wrds.md`; D-007 row closed); Capitol block ✅ (pre-port pages seen, re-run needed);
  VPS trades-only block ❌ untracked files → block re-issued. **Next (the wiring phase, plan mode first):**
  (a) D2 universe loader from `crsp.dsenames` replacing the `config/d2_universe.yaml` fixture, written to
  `data/`, never committed; (b) C25 — QC/Health treat a deliberately paused feed as `expected: false`;
  (c) the exporter's remaining ⊘ fields wired to their sources so the pages fill as the system runs;
  (d) trial #1 through Arena → gauntlet → MLflow → Capitol end to end; (e) PR for this branch when the
  operator says so. Tests: capitol, capitol_site, districts, tools all green.
- **2026-09-12 (cont. 7)** — Operator (with screenshots): the served Capitol showed "could not read" everywhere
  (server log: 404 on every `/data/*.json` — my `ln -sfn` landed *inside* the tracked `capitol/site/data/`;
  block rewritten to `--out capitol/site/data`), and the Atlas floated inward on the laptop (1440×900 frame
  scaled to 0.82 and centred). Asked for the layout to be right on every screen, a screen that catches
  mis-spacing, and finishing motion. → **D-147**: the Atlas is fluid (chrome anchored to the edges, only the
  orrery scales, k = 1 exactly on the canvas's screens, positions as `calc()` on `--cx/--cy/--k` so resize
  never re-renders); one 1160px "narrow screen" line for the Atlas swap and every page's grid collapse;
  `tools/capitol_layout_audit.py` (174 loads: 16 pages × 3 screens + the Atlas at 13, × 3 worlds; edge
  anchors, overlaps, overflow, sub-11px, duplicate ids, errors) as CI job `capitol-layout` — its first run
  found ten faults at 1024px and in the could-not-read world, all fixed; restrained motion (eased hovers,
  lit spoke + grown dot on the hovered door, doors settle in 50ms apart, ring and stars breathe, all off
  under reduced motion). Operator approved the wiring plan and asked for the PR. **PR #129 opened**
  (https://github.com/abelmeyer/Commonwealth/pull/129), session watching its CI. **Next:** wiring phase in
  plan mode (D2 universe loader from CRSP → C25 → exporter ⊘ fields → trial #1 end to end); after the merge
  the operator runs the D-144 VPS block.
- **2026-09-12 (cont. 8)** — Operator: "I want the data feeds broken down by asset class … lets finish any necessary things or remove anything unnecessary from phases 0-2 so we can enter phase 3." Wiring round 1, in plan mode, approved. **D-149**: the Data page was not reading the recorder at all — it parsed last night's QC *reports*, stamped every one of 694 feeds with the report's window end, and could not represent a paused channel. New `recorder.json` reads the store (newest row per feed, aged against the QC tolerances; `live/late/silent/off/never`), `paused_channels` in the universe file closes **C25** at the source, the nightly audit now records per-feed `last_known_ts` and the exporter prefers its JSON sidecar, and `--recorder-url` lets the home node show the droplet's own two snapshots. The page became one bar per asset class (prediction markets / crypto / equities), each with a health word, opening on its feeds (Kalshi grouped by series). Correction to D-147: the narrow-screen line moves 1160 → 1200px (at 1160 the TRADING label touched the wordmark; the layout screen caught it). **D-148**: Phases 0–2 closed — two lines finished (§deploy block written, `.env.example` gains the audit key), four deferred by dated SPEC v1.8 entries (Obsidian, EDGAR, the six Supabase migrations, BTC/ETH fill-sim), **Phase 2 acceptance ticked on SOL-USD** (248 real orders, ≤2e-12 bps), **Phase 3 opened** with a slate the tape can actually serve (T-0002 now; a D3 tribute once resolutions record; H7 once the CRSP loader lands — SPEC's suggested trio was unreachable, and T-0003 never existed). **D-150**: the droplet's `activating` is a crash loop by construction, its units become files in `deploy/`, and a verification block is `;`-joined. Layout screen: 174 loads × 3 worlds, 0 findings. **Next:** PR A (this work), then PR B (D2 universe loader, D3 resolutions + `districts/d3`), then trial #1 on the operator's key and go.
- **2026-09-14** — Operator: "I hate waiting 72 hours, we need to find a way to not have to do this" (proposing CF Benchmarks crypto data). **D-160**: evaluated and declined. The 72h gate is SPEC §18 Phase 0 acceptance, *not* a RULES criterion (`grep 72 RULES.md` is empty) and has been amended once already — but it should not be amended again: it is the only evidence the recorder no longer crash-loops (D-150), and it costs nothing to wait. CF Benchmarks sells an *index* (BRR daily fixing, BRTI 200ms consolidated) — there is no venue to send an order to, no per-venue aggressor side, so it cannot serve H2 at all, and RULES binds cost inputs to our own venue-local tape in four places. **The wait only ever blocked District 1.** D2's CRSP data needs no recorder, so that is the track opened. **D-161**: the D2 research path, built. `PITLoader`/`MemoryStore` now take their schema registry as a parameter — `d2_daily_bars` must NOT join the recorder's registry, because `storage.py`, `qc/config.py` and the nightly audit all read it as a list of continuously streamed feeds and would report a CRSP panel as permanently silent. New `districts/d2/bars_loader.py` (CRSP `dsf` → gitignored `data/d2/bars.csv.gz`, holdout refused before SQL, alphabetical cap so no undeclared liquidity screen) plus `D2BarStore` behind the duck-typed store contract. **H7 pre-registered as T-0007** — linter-clean, RULES §4 verbatim both halves, thresholds from the mechanism and from Jegadeesh (1990) / Lehmann (1990), never from a return series — with `tributes/reversal/short_term_reversal.py` and 17 synthetic tests. **T-0007 is deliberately NOT bound**: `TributeBinding.symbols` is a frozen tuple, and freezing a name list would defeat the point-in-time universe; binding it needs run-time resolution from a `PITUniverse` and spends trials, so it waits until H7 is the tribute about to run. Also closed: the binding test hard-coded the unbound set, which had let **T-0006 land with neither a binding nor a reason** — it now derives from the manifests on disk. Full suite green. **Next:** operator's Kalshi 15-minute crypto request — we record ECONOMIC series only (D-002), so there is no tape for it yet.
- **2026-09-14 (cont.)** — Operator: "Think through the strategy and how to optimize it. Then lets do it" (the published Kalshi 15-minute bot, code pasted in full). **D-164**: worked through with our own fee model the bot is real-but-fragile — break-even ~84–85% flat while implied probability climbs, so the *paper* range [0.75,0.85] is mostly negative and the *live* range [0.80,0.93] is where the positive zone is (tests one thing, trades another); the whole edge sits on where a 40¢ stop actually fills, which its paper mode books at exactly 40¢ and cannot measure; `Delta := 0` disables the only signal. **Optimisation = remove the exits**: held to settlement it is H8's longshot-fade limb — T-0006's hypothesis on the D-162 series — so **T-0008** is pre-registered as its sibling with NO RULES amendment, band [85,93] derived from the fee hurdle (1.12pp at 80¢ … 0.46 at 93) sitting under the 1pp calibration floor. **`tools/kalshi_15m_calibration.py`** measures entry counts, real spreads at T−8 and outcome-agnostic stop-fill paths from our own tape and refuses to report the win rate (a test pins the rendered report never states it) — that is the registered question and the funnel answers it once. **D-165, found by the census's own fixture**: the resolutions schema declared `settlement_price` as `int` with coerce=True, so a void market's null failed validation, the poller's per-series isolation dropped every resolution in that batch, and because tickers are marked seen only after a successful write the settled markets aged out of the query window with the void and were lost for good — one void could blind the channel T-0008 is judged on. Fixed to nullable `Int64`, regression test end-to-end through `validate` and `ingest`. Also: skills installer deduped by declared `name:` (impeccable is 23 host copies of one skill), the 149-skill count corrected to 120 distinct, a re-run bug that doubled the tree fixed (`.vendored-from` markers are never deleted now), and `clean_duplicate_skills.sh` rewritten for macOS bash 3.2. **Round 16 launched** (operator budget: up to the Max plan limit): W1 OmniRoute as the Haiku-tier router behind `llmclients` (free providers for test-triage/summaries only, never cornucopia/risk/execution), W2 the T-0007 binding with symbols resolved from the PIT universe at run time. First pair stalled with no repo — I banned `mcp__` tools without passing `source_url`; ~$2 lost, lesson in parallel-tracks.md. PR #140 green and clean, awaiting the operator's merge (auto-merge is unavailable: private repo on GitHub Free). Suites green: lookahead, cornucopia, districts, tools, tributes, funnel.
- **2026-09-14 (cont. 2)** — The poller's first two live cycles with the crypto series found two production defects: **D-167** the resolution poll had never worked (`status=finalized` is not a Kalshi status and one invalid status discarded the valid one's results — `resolutions=0` since the channel was built; the fixture had mocked the wrong assumption as valid) and **D-168** no rate limiting existed (a 429 at 249 markets). Both fixed in **#143, merged `dbb5fbb`**. **D-166** LLM routing: bring-your-own-key free tiers only; capability and trust are separate axes. Round 16: **#142 merged** (W1, OmniRoute cheap-tier router, D-169); **W2's T-0007 binding opened as a PR** (243 cells — a pre-registration decision for the operator before intake). Both workers archived; W1 $6.04, W2 $7.37, both on the frontier model for Sonnet-tier tasks — rule now in parallel-tracks.md. Operator: droplet deploy of #143 pending; skills committed locally (84) pending push.
- **2026-09-14 (cont. 3)** — **#144 merged `6fe90b0`** (W2: T-0007 bound; `TributeBinding.symbol_resolver` resolves the universe at run time from the point-in-time table, the binding names its own registry and store, `BINDINGS = [T-0002, T-0007]`). W2's entry folded in as **D-170**; both Round 16 inbox files removed now that they are in DECISIONS.md; the D-169 header fixed (it had carried the inbox file's frontmatter as its title). Round 16 closed: both worker sessions archived, no live parallel run. **Waiting on the operator, unchanged:** droplet deploy of #143 (expect `resolutions>0`, no 400/429), the skills push (`claude/vendor-skills-core`), and the T-0007 pre-registration grid — 243 cells as the manifest stands versus ~27 with `baseline_window` fixed and the two horizon axes merged — before intake.
- **2026-09-15** — Operator: T-0002 = go, T-0008 = go ("can we not get the data from Kalshi itself"), T-0007 "why so many trials", Phase 5+ in parallel, and "can you run terminal blocks yourself". **#146 merged `e9d06b2`** (45 vendored skills). **D-172**: trial #1 runs on the home node against a consistent snapshot of the droplet's store — `tools/snapshot_store.py` (6 tests over fakes; ArcticDB reads, fresh-store writes, per-feed isolation, refuses to create a store) + runbook § "Bring the tape home". **Round 17 launched on Sonnet** (W3 factor attribution into the funnel + Capitol; W4 Observatory page with the counterfactual line; W5 bench/reconcile standing units; W6 Deribit SVI daily refit) — Phase 5 execution items stay main-thread + operator by CLAUDE.md. **Droplet runner proposed, not built** (`docs/droplet-runner.md`): forced-command deploy key + `workflow_dispatch` allowlist; the permission layer refused to write it without the operator's explicit approval, which is the right refusal. **D-173**: District 2's cost basis rides the binding (`cost_params`/`cost_basis`), the §3 refusal still fires for an unpriced name, and the plan/record print the parameters actually used — the last code blocker on a T-0007 run. **D-174**: Kalshi's history backfilled — settled outcomes, bounded trades, 1-minute candles — into its own registry/store on the venue's clock, with a fetch ledger; the lookahead audit covers the three backfill channels. What it licenses for T-0008 (scoring, counts) and what it does not (fills — `docs/rules-amendment-7-draft.md`, operator's call). Next: the 27-cell grid on the operator's go; the CRSP bars pull and the backfill run (operator blocks); the census reading candles once Amendment 7 is decided.
- **2026-09-15 (cont.)** — **Round 17 closed.** Four Sonnet workers merged the same evening: **#151 W6** Deribit vol-surface daily refit (D-175), **#150 W5** bench + reconcile standing units with 0/2/1 exit codes (D-176), **#152 W3** factor attribution filed after the verdict and rendered in the Capitol (D-177), **#153 W4** the Observatory page with the RULES §5 tilt table and the counterfactual line (D-178; two integrator fixes: a dotted `rows_key` for the drift guard, the built-pages list). Costs $14.93 / $20.11 / $5.71 / $3.00 — scope, not model, is the lever (parallel-tracks.md, Round 17 lessons). All four sessions archived. **#154 open, merge = the operator's "27"**: T-0007's grid as three axes. Phase 7 boxes "factor attribution on every judged tribute" and "counterfactual line rendering" now have their code; they tick on the first judged tribute. Operator items unchanged: Block A (T-0002), the CRSP bars block, the three decisions (grid / droplet runner / Amendment 7).
- **2026-09-16** — Operator ran Block A, the CRSP pulls, the backfill and the standing-units install, and decided all three items: **grid → 27 (#154 merged)**, **droplet runner approved → built (D-180)**, **RULES Amendment 7 approved → appended (D-179)**. Block A's droplet snapshot drowned the terminal (a NumPy generic-unit deprecation per hour-chunk, ~2,900 chunks for three feeds that fit in memory) — fixed: explicit units, single read for feeds ≤ 2M rows, arcticdb quieted, block re-issued with a log. CRSP universe ✅ (26,010 tickers); bars pull and backfill exit status unknown/failed (exit 1 within seconds) — both log tails requested. Standing units ✅ 7 timers. Runner setup block issued; `ops/droplet.known_hosts` lands when the operator pastes the host key.
- **2026-09-12 (W3, Round 15)** — **The Warden can now be pointed at the real system.** `flows.warden.default_dependencies()` imported `lifecycle.predicates.PredicateEvaluator` and `lifecycle.warden.CryochamberRegistry`; neither existed, so the nightly loop's production bundle raised on import and a test faked around the drift. Built both, plus the reviver the same function was mis-calling (**D-155**). **`PredicateEvaluator`** sources ONE readings snapshot per sweep from `observatory.regime_journal` — the only Observatory store that records *when* a reading became known — asks it only for what was knowable at the run instant (two-timestamp rule), refuses anything older than two nightly runs, and evaluates through the existing `evaluate_predicate` (no comparison re-implemented, no operator's meaning changed). **Fail closed, stated as the rule:** a missing, NaN/±inf/non-numeric, stale or unreadable reading RAISES — `holds()` has no path that returns `True` without a measured number behind it — and `sweep_once` already isolates that tribute, records it failed, and turns the run red. The tribute stays frozen; nothing is ever revived on a guess. **`CryochamberRegistry`** reads the committed manifests (`tributes/**/T-*.md`, `status: cryo`) through `tools.lint_manifests`/`intake`, not Supabase: a revival predicate is pre-registration, and the thing it authorises is an automatic trial, so it belongs where changing it is a reviewable diff. **`CryochamberReviver`** assembles record/family/district/sha/trial-registry honestly and *refuses* rather than defaults the gauntlet data window (`WARDEN_REVIVAL_DATA_START`) — everything up to the re-entry still runs. **`deploy/commonwealth-warden.{service,timer}`** (oneshot, 04:00 UTC, half an hour after QC) + `python -m flows.warden`, added to the runbook's §deploy install block. `tests/flows/test_no_live_infrastructure.py` now exercises the REAL bundle under the D-112 blocker instead of faking around it. Suite **5,769 passed / 72 skipped / 18 xfailed** (was 5,635; +134, no regressions). **Next:** PR opened against `main`, not merged. Still open for the operator: state `WARDEN_REVIVAL_DATA_START` before the Warden is expected to actually revive anything, and install the three timers with the §deploy block.

- **2026-09-14 — SESSION CLOSE (the 2026-08-29 re-orientation session, at the operator's request).**
  Final sweep of everything this session planned and had not delivered, checked against the *current*
  main (which the scouting/design sessions moved from D-128 to D-158 in the meantime — every item was
  re-verified as still absent before being done, and three were dropped as superseded: a design-language
  doc and reference folder (the operator's canvas-first design round, D-136…D-147, made an Aug-29 token
  doc wrong), the Tardis queue row (D-133), and the parked disk/recorder call (D-144/#131/#134 resolved
  it: droplet resized to 50 GB, recorder recording trades-only)). **Delivered:** (1) `docs/testing-
  methodology.md` — the plain-language end-to-end pipeline owed since the 08-12 handoff (answer #4),
  written against the code as it stands (STAGE_ORDER, gauntlet NOT_RUN semantics, lifecycle graph,
  D-135/D-137 positions) and linked to `docs/continuous-testing.md` rather than duplicating it;
  (2) this file's **false branch-protection claim corrected** (line 88 + blocked table) — the fact,
  not the held decision; (3) `trade_id` root cause recorded in `docs/recorder-data-usability.md`:
  Kraken WS v1 carries no trade id and cryptofeed builds `Trade` without one — a venue/library
  limitation, not a recorder bug; two honest fixes named, neither taken unilaterally; (4) the Supabase
  migration ledger **repaired** to match `supabase/migrations/` (mechanism_floor row added with its
  file version; verdict_evidence's auto-version aligned to `20260811120000`) — `supabase db push` will
  no longer try to re-apply either; (5) D-159 records all of it. **Not done, and why:** nothing else
  remains from this session's plans; the sweep-grid confirmation and the 60 GB local `data/` question
  stay HELD at the operator's word. **State at close:** VPS four units active, disk 48 GB / 50% free,
  Capitol live on the tailnet, recorder trades-only (D-144). Tests: no code changed this close; docs
  only. Worked in an isolated worktree so the shared checkout (on the scouting session's branch) was
  never switched.
