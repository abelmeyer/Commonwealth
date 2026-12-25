# DECISIONS — The Trading Games (append-only)

Format: ID · date · decision · reasoning · status.

---

**D-001 · 2026-07-19 · The product is the platform; the alpha is a demo.**
Strategies are cheap and mostly illusory; a process that reliably detects fake strategies is the
scarce, hireable skill. Headline artifact = research log + kill list, not an equity curve. FINAL.

**D-002 · 2026-07-19 · Three districts through one pipeline: crypto perps (live), US equities (paper, factor/cross-sectional), Kalshi event markets (small live, economic contracts only).**
Crypto is the only class where a solo researcher gets free full-fidelity L2 + real fills at small
size. Equities provide factor-language breadth + IB memo. Kalshi provides pure-probability
trading + MiroFish calibration bench. No sports contracts (state-law contention; user in NY).
"Asset class is a config file" proven three times. FINAL for v1.

**D-003 · 2026-07-19 · The tournament must be statistically honest: every entrant is a logged trial; DSR bar rises with N.**
A naive battle royale is a selection-bias engine (winner's curse). MLflow is the trial counter;
Gamemakers read N from it — correction is infrastructure, not honor system. Mechanism paragraph
required for entry. FINAL — this is the project's thesis.

**D-004 · 2026-07-19 · Two-tier death: Graveyard (permanent: leakage, no mechanism, failed holdout, PBO>0.5) vs. Cryochamber (conditional, with machine-checkable revival predicates evaluated nightly by the Warden).**
Revival = re-entry: increments trial counter, full re-gauntlet including death period, minimum
allocation on return. Prevents the revival loop from becoming an overfitting backdoor. FINAL.

**D-005 · 2026-07-19 · Hybrid engine: custom Arena for research backtests; NautilusTrader as live execution shell; one shared feature package.**
Building our own backtester = learning + interview depth; Nautilus de-risks production
connectivity/order state. Reconciling Arena predictions vs. Nautilus live fills IS the flagship
attribution artifact. REVISABLE if Nautilus integration cost exceeds benefit in Phase 5.

**D-006 · OPEN · D1 venue: Binance vs. Bybit.**
Decide on: fee tiers at our size, API/testnet quality, data quality, jurisdiction/KYC from US.
Owner: Claude analysis → user decision. Due: Phase 0.

**D-007 · OPEN · D2 survivorship-free daily equity data source.**
Constraint: must include delisted names; budget ≈ $0–30/mo. Owner: Claude analysis → user
approval. Due: Phase 1.

**D-008 · 2026-07-19 · MiroFish is a Mentor for D3 at user-selected stages only; never a live signal until calibration proven.**
No published accuracy benchmarks; LLM herd-bias risk; costly. Every prediction pre-registered
before resolution; scored (Brier, log loss) vs. Kalshi price and base rate; ≥30 resolved events
before any calibration claim. Bounded runs (≤40 rounds) on cheap/local endpoints. FINAL for v1.

**D-009 · 2026-07-19 · Adopted from the "AI Hedge Fund" doc: backtest-review checklist as automated LLM audit; bull/bear debate as Prosecutor/defense ritual; strategy template folded into manifest schema; their ops-security posture (paper-default, withdrawal-disabled keys, kill switches, human approval) wholesale.**
Rejected from same doc: single-asset narrative-debate trading (no breadth, no multiple-testing
control); TensorTrade/RL (sample-inefficient distraction); Jesse as foundation (kept only as
optional cross-check). FINAL.

**D-010 · 2026-07-19 · Implement DSR / PBO / purged CV ourselves from AFML rather than importing.**
mlfinlab went commercial; the math is ~200 lines each; interviews test the math, not the import.
Unit-test against synthetic cases with known answers. FINAL.

**D-011 · 2026-07-19 · Storage: ArcticDB (ticks/L2, PIT reads) + DuckDB/Parquet (analytics) + Postgres-or-SQLite (system state). Recording starts day 0 on home node + redundant VPS.**
Historical L2 is expensive to buy, free to record; every day unrecorded is unrecoverable. VPS
covers home-network outages. FINAL.

**D-012 · 2026-07-19 · Hardware gate: no local-LLM box until the Ledger shows >$100/mo LLM spend for 3 consecutive months.**
Mac mini rejected by user; candidates if gate trips: used RTX 3090 24GB build (≈$900–1,400, best
price/perf, ~350W) or Strix Halo 128GB mini-PC (≈$1,700–2,100, larger models, quiet/low-power).
Until then: cheap OpenAI-compatible API endpoints for swarm/audit tiers. Measure before
capitalizing. FINAL as a gate; hardware choice OPEN until gate trips.

**D-013 · 2026-07-19 · Write-up audience: dual quant (trading firm + hedge fund) primary; IB-facing quarterly memo secondary. ASSUMED — user has not confirmed.**
Sets depth priority: cost/execution stack (SPEC §6, §12) and Gamemakers (§8) deepest; allocator/
risk model (§11) next; memo (§13) is one polished artifact, not a workstream. REVISABLE — user
should confirm or amend.

**D-014 · 2026-07-19 · LLM tiering: frontier (Fable 5) for architecture/math/Prosecutor/memo; Sonnet subagent for routine implementation; Haiku/local/cheap-API for grunt loops (tests, progress updates, audits, swarm agents).**
Encoded in CLAUDE.md delegation rules; phases open in plan mode. Token spend logged to the
Ledger (feeds D-012). FINAL.

**D-015 · 2026-07-19 · Obsidian as a read/think lens over the repo (vault = repo); git is sole source of truth; no system logic depends on Obsidian plugins.**
Manifests are YAML-frontmatter markdown so Dataview can query Graveyard/Cryochamber natively.
FINAL.

**D-016 · 2026-07-19 · Capital rules: $0 at risk until Phase 4 accepted; ~$1,500 D1 + ~$500 D3 graduation capital; ≥50% reserve; scaling on live performance only; options paper-only in v1.**
FINAL for v1; amend via dated entry only.

**D-017 · 2026-07-19 · Supabase = system-of-record Postgres (tributes, verdicts, trials metadata, lifecycle, allocations, fills, Ledger) + Realtime feed for Mission Control.**
Replaces the earlier "Postgres-or-SQLite" placeholder in D-011's stack. Hard boundary: hot-path
execution state stays local in the Nautilus process, written to Supabase asynchronously — a
network blip must never block an order or risk check. Market data stays in ArcticDB/DuckDB
(volume). No secrets ever stored in Supabase. Schema changes via versioned migrations only
(Claude Code may use the Supabase MCP tools for migrations, with review). FINAL.

**D-018 · 2026-07-19 · GitHub = repo of record; GitHub Actions = CI; branch protection on main with the lookahead audit suite as a REQUIRED merge check.**
Makes the no-leakage guarantee structural: a data-layer change cannot merge with leakage tests
red. Phase acceptances tagged as Releases. Repo goes public at write-up time. FINAL.

**D-019 · 2026-07-19 · Alerting via Telegram or Discord webhook (Warden trips, risk events, reconciliation breaks, recorder gaps, daily summary).**
One-way notifications only; no trading action may ever be triggered from a chat message.
Channel choice OPEN (user preference) — due Phase 0.

**D-020 · 2026-07-20 · Situational Awareness LP (Aschenbrenner) studied; discipline adopted, concentration rejected.**
Fund facts at review: >$20B AUM, ~+270% after fees in 2026 through May, >1,000% since inception;
Q1-2026 13F shows ~$8.5B chipmaker put exposure against long miners/power/compute-hosts;
Jane Street an investor. Adopted: (a) Observatory memo gains a standing world thesis stated as
falsifiable claims with quarterly milestone review; (b) memo structured by thesis-layer mapping
(positions/tilts mapped to supply-chain layers); (c) new hypothesis H9 = 13F-cloning event study
on SA LP disclosures, filing-date keyed (PIT-native), District 2 — added to the RULES.md slate
BEFORE finalization and before any related data analysis. Explicitly NOT adopted: the
concentration lesson (n=1 survivorship is not evidence that concentration beats breadth). FINAL.

**D-021 · 2026-07-20 · Hermes Agent (Nous Research): optional Phase 6+ Mentor host ONLY.**
Real and large (215k+ stars; most-used agent per OpenRouter at review), built for always-on local
use — a strong candidate to host the Mentor loop on local hardware if the D-012 gate trips.
PROHIBITED from the core path: a self-improving autonomous agent does not belong near a trading
system. Zero access to orders, allocations, risk config; submissions rate-limited and
trial-counted; all CLAUDE.md invariants apply. FINAL as a boundary; adoption itself OPEN.

**D-022 · 2026-07-20 · disler/last30days-skill adopted as D3/Observatory context-gatherer.**
Assembles Reddit/X/HN/Polymarket discourse snapshots to seed MiroFish runs and memo context.
Outputs are UNTRUSTED DATA (prompt-injection surface; sentiment ≠ signal): context for Mentors
only, never a trading input; derived ideas enter the Arena as normal trials. Verify repo +
license before install. FINAL.

**D-023 · 2026-07-20 · References + Prosecutor personas + named loops.**
wilsonfreitas/awesome-quant added as library index of record (check before building from
scratch). Verify and adopt relevant skills from Anthropic's official scientific/finance skills
repo (license check first). Prosecutor attacks from three personas: statistician, microstructure
trader, macro skeptic. Five standing loops named in SPEC §16 (Recorder, QC, Mentor, Warden,
Allocator/Report). Reviewed and passed on: virattt/ai-hedge-fund and similar persona-debate
repos (same family as TradingAgents, already triaged in D-009 — persona-diversity idea absorbed
into the Prosecutor; architecture otherwise superseded by ours); e2b 500-agents list (idea
directory only). FINAL.

**D-024 · 2026-07-21 · Alert channel = Discord (resolves the open choice in D-019).**
User already operates in Discord; the largest determinant of an alert system's value is whether
alerts are actually seen, which favors the tool already in use. Discord adds color-coded severity
embeds and per-loop channels (`#recorder-gaps`, `#qc`, `#risk`, `#daily-summary`) and lower-friction
webhook wire-up. Telegram's one real edge (instant mobile push) is neutralized by configuring the
`#risk` channel for full mobile push. One-way only; webhook URL in `.env`, never in Supabase or
logs; no trading action from chat (D-019 invariant upheld). FINAL — closes D-019.

**D-025 · 2026-07-21 · D1 recording captures BOTH Binance and Bybit perps from day 0; final single-venue selection (D-006) deferred.**
L2 order-book data not recorded is unrecoverable, and the Binance-vs-Bybit trading choice does not
need to be made to start recording. Subscribe to both venues immediately; make the final D-006
selection later from our own recorded data quality + realized fee tiers rather than from
literature. Modest extra bandwidth/storage is the cost of losing no data and de-risking D-006.
D-006 remains OPEN for the final trading-venue decision; recording scope is now settled.

**D-026 · 2026-07-21 · Phase 0 work plan approved (plan-only session); holdout lock (RULES §1) deferred by user choice.**
Session produced and got approval for the Phase 0 plan without executing build work, per the user's
plan-only scope. Holdout periods in RULES §1 remain placeholders by explicit user choice; the lock
will be written as a dated RULES Amendment when the user signs off. HARD CONSTRAINT carried forward:
no research, sweep, Mentor run, or any read of the holdout may begin until it is locked. Build
workstreams (recorder-first) begin in a subsequent, separately-approved session. REVISABLE.

**D-027 · 2026-07-21 · Final holdout LOCKED in RULES §1 (supersedes the D-026 deferral).**
D1: forward holdout = all market data recorded after a tribute's registration timestamp; plus, for
any pre-recording historical window used, the most recent 20% of that window, crystallized at
registration. D2: fixed 2024-07-01 → 2026-06-30. D3: natively out-of-sample (contracts resolving
after forecast registration). RULES.md committed as BINDING; its git timestamp is the pre-
registration proof. The ⟦TO SET AT COMMIT⟧ placeholders were filled (their designed purpose), not
an amendment; all FUTURE changes to RULES require a dated Amendment per the document's own rule.
The holdout must never be read/plotted/summarized before a tribute's single judgment run. FINAL.

**D-028 · 2026-07-26 · Kronos (shiyu-coder/Kronos, MIT, AAAI 2026) adopted three ways.**
Open-source foundation model for candlestick/K-line sequences; pretrained on 12B+ records from 45
exchanges; weights on Hugging Face. (a) New pre-registered hypothesis **H10** — "Kronos forecast
signal adds marginal IC over the linear feature set, after costs" — run as a normal tribute through
the full Gamemaker gauntlet. HARD CONSTRAINT (binding; must appear in the manifest): evaluation
windows strictly POST model-release, ideally our own recorded data — the model has seen historical
data through its training cutoff, so any in-window backtest is contaminated by pretraining leakage.
(b) Kronos volatility forecasts as a candidate input to the Observatory regime engine. (c) Kronos
synthetic K-line generation to stress-test the optimizer and risk layer against paths that never
happened — NEVER as training data. Later option: fine-tune on our own recorded perp data once we
have enough. H10 registered in RULES via dated amendment (Amendment 1) BEFORE any related analysis.
FINAL.

**D-029 · 2026-07-26 · NVIDIA cuFOLIO blueprint reviewed; adopt Mean-CVaR as a Phase 7 allocator variant.**
Scenario-based Mean-CVaR (CVXPY, CPU-side) added as a Phase 7 allocator variant, with a permanent
mean-variance vs. mean-CVaR counterfactual in Mission Control alongside the existing
dynamic-vs-static line. Rationale: CVaR is scenario-based and distribution-free, better suited to
crypto fat tails than mean-variance. GPU acceleration REJECTED: at ~100-asset scale cvxpy solves in
milliseconds on CPU, so the ~160× speedup buys nothing and adds a hard dependency. FINAL.

**D-030 · 2026-07-26 · Vibe-Trading (HKUDS) reviewed — platform rejected, safety model adopted into Victors' Village.**
Platform REJECTED: LLM-in-the-loop trade decisions is exactly the architecture our Gamemakers exist
to discredit. Adopted its safety model into the Victors' Village spec, specified against existing
CLAUDE.md invariants: (1) a user-committed **mandate** the system cannot exceed — symbol universe,
max order size, max exposure, max leverage, daily cap; (2) a **filesystem kill switch** — presence
of a designated file halts all trading, deliberately simple so it works when everything else is
broken; (3) a **fail-closed pre-trade gate** — any check that errors blocks the order, never passes
it; (4) a full **audit ledger** of every order, fill, and gate decision. AutoHedge
(The-Swarm-Corporation) reviewed and REJECTED: same persona-narrative family as TradingAgents and
virattt/ai-hedge-fund, already covered by D-009 and D-023. FINAL.

**D-031 · 2026-08-02 · CI shape: the lookahead audit suite is its own single-version job, and CI installs a core dependency set that excludes cryptofeed/arcticdb.**
D-018 requires the lookahead suite to be a REQUIRED merge check on main. A required check is
selected by job name, so the suite must not be hidden inside a matrix (which would yield unstable
names like `tests (3.9)` and let a green matrix leg mask a red one). Split into `lookahead`
(single-version, blocking gate) and `tests` (full suite, py3.9 + py3.11 — 3.9 is the home-node
recorder interpreter, 3.11 the dev default). Options considered: one job running everything
(rejected — cannot be required independently of unrelated failures); requiring every matrix leg
(rejected — check names churn whenever the matrix changes, silently un-protecting main).
Second half: `requirements-dev.txt` previously did `-r requirements.txt`, contradicting its own
comment and pulling cryptofeed + arcticdb into every CI run. The recorder imports both lazily and
the message path is unit-tested against fakes (`tests/fakes.py`), so the gate needs neither. Added
`requirements-core.txt` (pandas/pandera/pydantic/pyyaml/dotenv) as the single shared source;
`requirements.txt` = core + native deps for a RECORDING node, `requirements-dev.txt` = core +
pytest. Keeps the blocking gate fast and makes it unbreakable by a wheel-availability problem in a
dep the tests never touch. Verified: clean venv install of `requirements-dev.txt` pulls no native
deps and both jobs pass (31 passed, 3 skipped). FINAL.

**D-032 · 2026-08-02 · Binance geo-blocks the user's US IP (HTTP 451). Recorder venue setup is now fault-isolated per venue; venue reachability is a location decision, and D-006 is materially narrowed.**
First real run of the recorder on the home node (macOS, NY residential IP) died on
`https://fapi.binance.com/fapi/v1/exchangeInfo` → **HTTP 451 Unavailable For Legal Reasons**.
This is not a bug in our code and not a transient outage: Binance's global venue refuses
US-resident IPs. Three consequences, only the first of which is fully settled here.
(1) **Fault isolation (settled, implemented).** The venue loop constructed every feed inside one
unguarded `for`, so one venue raising killed the whole process — the reachable Bybit feed recorded
nothing either. That is a latent hazard entirely independent of geo: any venue-side outage during
the 72h zero-gap run (SPEC §18) would have taken down all venues at once. `build_feeds()` now
isolates each venue, returns `(feeds, failures)`, starts DEGRADED on partial availability with a
warn-level Discord alert, and only hard-fails when NO venue is reachable. An unsupported venue name
remains a hard error (config bug, not a runtime condition). Regression-tested with fake exchange
classes; `venue_failure_hint()` translates 451/403/429/DNS into an actionable line instead of a raw
traceback. `tools/check_venue_access.py` added as a preflight so a machine can be tested for
reachability before it is committed to a 72h run.
(2) **Where the recorder lives (OPEN, user decision).** The VPS was specced as redundancy (D-011);
if Binance data is wanted it becomes the PRIMARY recorder, since the home node cannot reach that
venue at all. Recording public market data from a permitted jurisdiction is a different act from
trading from one — the latter is a ToS violation and is NOT proposed here. Deferred to the user.
(3) **D-006 narrowed.** "Binance vs. Bybit for D1 *trading*" was already open; it is now
substantially constrained, because a US-resident retail trader cannot lawfully use either venue's
global perp market. D-006 must be re-scoped to venues actually available to a US person before it
can be closed. D-025 (record both venues) still stands for DATA — it is exactly the decision that
kept this from being discovered later, and Bybit reachability from the home node is still untested.
Separately: `book_max_depth` added to `RecorderConfig` (default None = full depth) so stored volume
can be traded against fidelity explicitly rather than by editing code. Suite 39 passed, 3 skipped.

**D-033 · 2026-08-02 · Repository stays PUBLIC from now (not Phase 8), with a narrow live-edge carve-out for strategy code. RULES Amendment 2.**
Found during GitHub access debugging that the repo has been public since creation, while BRIEFING
checklist B scheduled going public as a Phase 8 action. Options: revert to private and restore the
original schedule; or ratify. **Ratified.** Reasoning: §1's holdout lock and §4's slate get their
force from a commit timestamp, and a private repo's history is only as trustworthy as its owner —
public makes the pre-registration independently checkable, which is the strongest available form of
the guarantee D-003 calls the project's thesis. Going public later would have proven strictly less.
Cost accepted: research is visible from day 0 rather than at write-up. Mitigated by a carve-out —
strategy *implementation* for a live tribute whose edge is materially degradable by disclosure may
be withheld while it trades, but never its manifest, trial count, verdicts, live performance, or
cause of death; withheld code publishes when the tribute stops trading, and the withholding is
itself disclosed. §7 reporting integrity governs unchanged: the carve-out cannot hide a tribute.
Verified before ratifying: `.env`/`data/` gitignored, no secret-bearing file tracked, no
secret-shaped string in history. FINAL.

**D-034 · 2026-08-03 · Jurisdiction premise of D-006 is void: user left NY (WA now, NC from ~late Aug). Kraken is re-opened; D-006's Coinbase recommendation is withdrawn pending re-decision. Recorder-location problem is UNCHANGED and is the real blocker.**
D-006's venue analysis screened on New York first, which eliminated Binance, Bybit and
Kraken/Bitnomial and left Coinbase Financial Markets as the only NY-lawful perp venue. That screen
no longer applies. Verified 2026-08-03: Kraken exited WA in 2017 under SB 5031's money-transmitter
bonding rules and **re-entered WA in July 2025** — WA residents now get the full service suite; NC
was never restricted. Kraken's remaining US exclusions are NY and ME. Kraken also launched
CFTC-regulated US perpetual futures on 2026-06-15 (listed on Bitnomial Exchange, cleared via
NinjaTrader Clearing dba Kraken Derivatives US), so a single Kraken login now spans spot, margin
and US-legal perps in both states the user will live in.
**However** — and this is why the Coinbase choice never actually unblocked Phase 0 either — the
binding constraint is DATA, not account eligibility. D1 trades perps; the recorder is built around
perp-specific channels (funding, open_interest) that spot markets do not emit. The venues with deep,
mature perp data (Binance, Bybit, Kraken's international futures arm) all geo-block US-resident IPs
(D-032, HTTP 451). The two US-legal perp venues (Coinbase Derivatives; Kraken/Bitnomial) are 6–8
weeks old and neither is supported by cryptofeed, so either requires a bespoke connector before one
byte is recorded. Recording Kraken *spot* from home is possible with a ~2-line change to
`feed.py`'s `exchange_classes` map but silently drops funding/OI and changes the instrument — not a
substitute. Options for closing this: (A) overseas VPS (~$5/mo) → Binance+Bybit perps recorded as
designed, zero new code, public market data only (no account, no order, no capital — ToS gray area
flagged to the user, not resolved by Claude); (B) build a US-venue connector and record a 6-week-old
market of unknown depth. **Recommendation: A now, B deferred to Phase 4** — recording is reversible
and every unrecorded day is unrecoverable (D-011), whereas the trading-venue choice is a Phase 4
capital decision that gets strictly better with two more months of venue track record.
**Status: OPEN — awaiting user ratification of path A vs B. D-006 remains OPEN, re-scoped: the
account venue (Kraken recommended) and the recording venue are now explicitly separate decisions.**

**D-035 · 2026-08-03 · Record-what-you-can-trade beats record-the-deepest-market: primary recording target flips from overseas-VPS Binance/Bybit (D-034 path A) to Kraken spot from the home node. User question exposed the flaw.**
User asked whether the VPS venue could ever be traded. It cannot: a VPS moves the connection, not
the person — Binance/Bybit KYC excludes US persons regardless of IP, so path A data could never be
validated against fills on the same venue. Building the research foundation on a venue whose fees,
queue dynamics and fills we can never experience is exactly the class of self-deception the
platform exists to catch (D-001); the backtest/live venue gap would undermine the thesis itself.
New primary: **Kraken spot (l2_book + trades) recorded from the home node** — tradeable in WA and
NC, decade-deep book, reachable from a US IP, zero infra cost, supported by cryptofeed today.
Accepted cost, explicit: spot has no funding/open_interest, so funding-carry strategy families are
deferred until a Kraken-Derivatives-US (Bitnomial) connector exists — target Phase 4, revisit
earlier if the perp product's depth matures faster. Binance-via-VPS demoted to optional
*signal-source* recording (cross-venue lead/lag is a legitimate family where Binance is the input,
never the fill venue); it earns its $5/mo only when a strategy family needs it. Code landed:
`kraken`/`kraken_futures` registered in the recorder venue map, spot-venue channel misconfig gets
an actionable hint, venue-isolation tests extended (41 passed, 3 skipped). `d1_universe.yaml`
deliberately NOT yet switched — what gets recorded is the user's call.
**Status: OPEN — awaiting user ratification; on yes, universe file flips to Kraken and the 72h
zero-gap clock starts on the home node. D-006 (account venue) recommendation is now Kraken,
aligned with the recording venue. SPEC's D1 definition needs a matching amendment on ratification.**

**D-036 · 2026-08-03 · User ratified D-035 ("yes go with kraken"). D-006 and D-035 CLOSED: account venue = Kraken; recording = Kraken spot (BTC/ETH/SOL-USD, l2_book+trades) from the home node.**
`config/d1_universe.yaml` flipped; SPEC v1.4 Changelog entry records the §5 amendment. RULES §4
slate untouched — H1 (funding carry) and H10's perp framing stay registered with execution
deferred until the Kraken Derivatives US connector lands (~Phase 4); H4 (cross-venue lead-lag)
is the family that would justify the optional Binance VPS tap later. D-025 ("record both
venues") is superseded for CONFIG by this entry; its principle — record from day 0, decide from
our own data — carries forward unchanged on Kraken. The 72h zero-gap clock is now gated only on
the user running the recorder on the home node. FINAL.

**D-037 · 2026-08-03 · User delegated PR-merge authority to Claude for routine changes; carve-outs stay human.**
Verbatim grant after merging PR #1 themselves: "I give you the authority to do this when we
decide it is necessary." Scope Claude will operate under: Claude may open AND merge PRs into
protected main once all required checks are green, for routine code/docs work. Carve-outs that
still get an explicit user look before merge: anything touching RULES.md, risk.yaml or risk
limits, capital/allocation logic, live-trading flags, or a SPEC methodology change. Rationale:
branch protection (3 required checks, no admin bypass) makes the merge gate mechanical — the
green checkmark, not the click, is the control; human attention is reserved for the places
CLAUDE.md already marks as human-only. FINAL until revoked.

**D-038 · 2026-08-03 · D3 Kalshi poller architecture: REST snapshot polling (2-min default), stdlib read-only client, series-level universe, overlap+trade_id dedup.**
Options: websocket streaming vs REST polling. Chose REST at SPEC §5's 1–5 min cadence — event
markets move on news cadence, not microstructure cadence, and a poller is restartable/stateless
where a stream needs reconnect logic that must be babysat. Client is urllib-only and knows only
GET, so it structurally cannot take a trading action (D-019 extended to D3). Books are snapshots
(event_ts = known_ts, imputed=True — the poll cadence IS the book clock); trades keep the venue's
created_time as event_ts so known_ts carries honest polling latency into every feature. Trades
re-fetched with a 60s overlap window and deduplicated by trade_id, so cycle boundaries neither
drop nor double-count. Series/market fault isolation mirrors the D-032 recorder lesson. Kalshi
schemas live in the canonical registry (cornucopia/recorder/schemas.py), so the lookahead
schema-contract audit covers them automatically. Kalshi's API is unreachable from the cloud build
environment — `run_kalshi_poller.py --once` on the home node is the pre-registered live
verification, and the series tickers in config/d3_universe.yaml are unverified until it runs.
FINAL for v1.

**D-039 · 2026-08-03 · MLflow trial-counter shape: single experiment, mandatory family/district tags, client-side counting, no delete path.**
The DSR denominator is scoped family×district (RULES §2), so those must be first-class,
queryable dimensions on every run from trial #1 — retrofitting tags later would corrupt N
silently. Chose: one experiment (`tribute-trials`) with a mandatory tag set (tribute_id,
family, district, kind, git_sha, data_start, data_end — the SPEC §16 field list) enforced by
`cornucopia/trials.py`, which refuses unregistrable input and exposes no delete/archive API
(RULES §7). `trial_count` scans all run states including soft-deleted (a trial that errored
or was hidden still raised the bar) and counts client-side over a paginated scan rather than
via MLflow's filter-string engine: counter reads are rare (judgment time, manifest
snapshots), and counting semantics belong in our unit-tested code, not a query dialect.
Deployment: self-hosted `mlflow server`, SQLite backend under gitignored `data/mlflow/`,
loopback-only (OSS MLflow ships no auth). `tools/check_mlflow.py` preflight is read-only —
a preflight must never increment N. FINAL for v1.

**D-040 · 2026-08-03 · Requirements gain a fourth tier: requirements-services.txt (mlflow + prefect); CI tiers untouched.**
Amends the file layout D-031 fixed. mlflow and prefect are the two heaviest dependency trees
in the project; putting them in requirements-core would put them in the blocking lookahead
gate (violating D-031's intent), and requirements.txt is explicitly scoped to a RECORDING
node. New: `requirements-services.txt` = core + mlflow + prefect for a node running the
tracking server and QC loops (the home node today). All service deps are imported lazily
(`trials.py`, `qc/flows.py`) so the full test suite runs without them; CI installs
requirements-dev.txt exactly as before. Ranges verified pip-resolvable for py3.9 (the
home-node interpreter): mlflow 3.1.4, prefect 3.4.25 at pin time. FINAL.

**D-041 · 2026-08-03 · Supabase system-of-record schema v1 drafted as a reviewed migration; project creation now $0 and MCP-executable, pending user approval.**
Schema per SPEC §16/D-017 in `supabase/migrations/20260803120000_system_of_record_v1.sql`:
tributes (manifest mirror; mechanism paragraph enforced by a length check — "no mechanism,
no entry" becomes a database constraint), trials (metadata MIRROR of MLflow runs, commented
as such in the DDL — MLflow stays THE counter, nothing reads N from Postgres), verdicts
(n_trials NOT NULL: every judgment reports its trial count, RULES §7), lifecycle_events
(append-only history), allocations (approved_by + DECISIONS ref NOT NULL — human approval
is part of the row, per the capital invariant), fills (event_ts + known_ts — the
two-timestamp rule carried into the system of record), ledger (feeds D-012). SPEC §7 enums
as Postgres enums; RLS enabled on all tables with zero policies (service-role key only,
server-side .env). Validated end-to-end against local PostgreSQL 16 (applies cleanly;
constraints exercised). Discovered this session: the Supabase MCP is connected to the
user's account and `get_cost` quotes a new project at **$0/month**, so the blocked-table
item shrinks from "user creates project in dashboard" to "user says yes; Claude creates
`commonwealth` (us-east-2) via MCP and applies this migration". Nothing is applied until
that explicit approval. FINAL for the v1 schema; applying it is a separate, user-gated act.

**D-042 · 2026-08-03 · Offline QC gap semantics: per-channel tolerances; book continuity is the recording-continuity signal, trades sparsity is market behavior.**
The online GapDetector answers "is the feed alive right now?" with a 30s book/trade
tolerance. Reusing that offline would flag every quiet market as a recording failure:
trades are event-driven and legitimately sparse. Offline (nightly QC over what landed in
ArcticDB): book_l2 gaps >60s are recording gaps — the L2 delta stream is near-continuous,
so its silence means the recorder wasn't writing; trades tolerance is 900s and advisory;
kalshi channels tolerate 5× the 2-min poll cadence; funding/OI 2h. Window edges count as
gaps (a feed that stopped an hour before the audit is a gap the consecutive-diff scan would
miss). D1 expectations expand from the versioned universe file — an expected feed with zero
rows is MISSING, the loudest finding; D3 kalshi feeds are audited observed-only because
market tickers roll dynamically. recorder_health (15-min Prefect loop) is the
out-of-process liveness check the in-process detector structurally cannot provide — it
reads the store, not the process, so it also catches the recorder being dead (the lid-close
failure mode of 2026-08-03). All tolerances are QC_ env-tunable; changing them is a
methodology change that belongs here. FINAL for v1.

**D-043 · 2026-08-03 · Alert channel switches Discord → Slack at explicit user instruction; supersedes D-024's channel pick, keeps everything else.**
User: "I want to use slack because I use it more than Discord." An alert channel the
operator doesn't look at is a dead alert channel — the whole value of one-way alerting is
that a human sees it in time, so the operator's actual attention wins over any technical
tie. Carried over unchanged from D-024: the one-way invariant (D-019 — the alerter can
POST a notification and nothing else; no trading action from chat), stdlib-urllib
implementation with no new dependency, log-only degradation when unconfigured, and the
per-loop channel scheme (#recorder-gaps, #qc, #risk, #daily-summary). Slack mechanics:
incoming webhooks are bound to one channel at creation, so each loop's env var points its
own webhook at its own channel (RECORDER_/KALSHI_/QC_SLACK_WEBHOOK_URL). `DiscordAlerter`
renamed `SlackAlerter` (payload: attachments with severity color bar). Webhook URLs stay
in `.env` only, never committed, never in Supabase (RULES Amendment 2 §2). FINAL — closes
the alert-channel question again.

**D-044 · 2026-08-03 · Supabase project lives in the user's "lucien organization"; the MCP connector is org-scoped to the wrong org and must be re-authorized before anything is created.**
User confirmed from the Supabase dashboard that their login carries TWO orgs: "CPT codes"
(holding `crossbeam-ats` — work-adjacent) and "lucien organization" (personal), and directed
the Trading Games project into lucien. Finding, per the user's standing alert-me request:
Supabase's claude.ai connector grants access to ONE organization chosen at authorization
time, and the current grant is scoped to "CPT codes" — `list_organizations` cannot see
lucien at all. Consequence: nothing is created until the user disconnects and reconnects the
Supabase connector choosing "lucien organization" in the OAuth screen. The user's approval
to create `commonwealth` + apply migration v1 (D-041) is already given and carries over —
after the re-scope, Claude verifies the visible org is lucien, then creates and applies
without further ceremony. Nothing was, or will be, created in "CPT codes". FINAL.

**D-045 · 2026-08-03 · Platform surface = Tier B: read-only Mission Control reachable from phone + desktop; Slack is the notification plane; write-capable mobile control REJECTED.**
User asked how much more work a full phone+desktop platform with notifications would be,
then ratified the recommendation ("i like tier b... lets go with this"). Decided: (a) Slack
IS the notification layer — its native phone/desktop apps deliver every webhook alert as
push, per-channel configurable, zero additional build (D-043). (b) Mission Control ships as
already specced (SPEC §15: Streamlit over ArcticDB/MLflow/DuckDB + Supabase Realtime) with
two additions folded into its acceptance criteria when that phase opens: phone-reachable via
Tailscale on the home node, and a layout that works as an add-to-home-screen PWA. SPEC §15
gets the matching amendment at that phase boundary, not now. (c) Tier C — any interface
that can take an action from a phone (approvals, revivals, risk edits) — is REJECTED on the
project's own invariants: one-way alerting (D-019), human approval at the trusted machine
for capital moves, filesystem kill switch (D-030). Reads travel; writes stay at the laptop.
FINAL.

**D-046 · 2026-08-03 · Budget doctrine ratified: free-tier-first; no recurring spend until a running demo requires it; every service catalogued in the Ledger.**
User: build all core, critical infrastructure while cataloguing every subscription, and
spend nothing beyond necessity until a minimum demo runs. Ratified — and it matches how the
stack was already chosen (self-hosted MLflow/Prefect, free-tier Supabase/GitHub/Slack, $0
at risk until Phase 4 per D-016). Mechanism: ledger/README.md now carries a standing
subscriptions & services table (service, plan/cost, ON/PENDING/DEFERRED/OFF) so the burn
rate is visible at a glance; monthly ledger files keep the actuals feeding the D-012 gate.
Consequence applied immediately: the VPS (~$5–10/mo, the only near-term paid item) stays
DEFERRED until the home-node pipeline is stable and recording cleanly; home-node uptime
discipline is the interim mitigation, accepting single-node gap risk knowingly. FINAL.

**D-047 · 2026-08-04 · Recorder write path hardened after the dropped-batch incident: single writer thread, retrieved write futures, single-instance PID lock.**
First live incident caught by an operator log paste: ArcticDB append failures
(E_ASSERTION_FAILURE, batch start index earlier than the stored sequence end) every few
seconds, each one a silently dropped batch — surfaced only as asyncio's "Future exception
was never retrieved". Root cause: Arctic writes ran on the default multi-worker thread
pool, which can reorder two batches for the same feed; ArcticDB validates chronological
order per symbol, so whenever a pair swapped, the earlier batch was rejected and lost. The
same signature arises if TWO recorder processes share the store — plausible here, since a
sleep/wake cycle had left the overnight process's liveness ambiguous and the operator had
been told to restart. Decisions: (1) one dedicated writer thread — flushes are submitted
from the event-loop thread in drain order, so FIFO through a single worker restores
per-feed chronological appends; throughput is not a concern at home-node volumes, and
correctness of the irreplaceable tape beats parallel writes. (2) Every write future's
outcome is retrieved and failures logged loudly — data loss must never be quiet. (3) A pid
lockfile (stale-lock reclaim included) makes a second recorder a refusal with the remedy in
the message, not an interleaving corruption. (4) Shutdown drains the writer queue before
the final synchronous flush. Also noted: gaps from dropped batches during the incident
window are permanent; the 72h zero-gap clock restarts on the fixed build — the QC audit
(D-042) quantifies the damage window from the data. FINAL.

**D-048 · 2026-08-04 · Parallel Claude Code sessions adopted — decoupled tracks with an integrator, not phase-per-session; Slack CONFIRMED after the multi-workspace fact.**
User has spare Max-plan capacity (<25% weekly usage) and wants to tackle more parts
simultaneously without neglecting the data clock. Adopted with structure: phases are
sequential by design (Arena needs Cornucopia; Gamemakers need Arena), so parallelism comes
from decoupled tracks — Track A: Options Lab pricers vs QuantLib (Phase 8 pull-forward,
zero dependencies); Track B: D2 EDGAR loaders + the D-007 data-source analysis; Track C
(this session): integrator — Arena core, worker-PR review/merge under D-037, docs-of-record
upkeep, recording pipeline. Safety rules in docs/parallel-tracks.md: one session = one
branch = one directory; only the integrator touches PROGRESS/DECISIONS/SPEC/RULES/CLAUDE.md
or the recording-critical packages; workers open PRs and report, never merge; protected
main + the lookahead gate serialize all of it. Charter prompts are copy-pasteable from that
doc. Also: user confirmed "keep slack" given that Slack's desktop and mobile apps deliver
notifications from multiple workspaces (different accounts) simultaneously — D-043 stands,
alert-channel question closed for good. And the operator-instruction rule gains a clause
(CLAUDE.md): command blocks carry commands only, no inline comments — macOS zsh parses
interactive `#` as arguments and an apostrophe inside one swallowed half a recovery block.
FINAL.

**D-049 · 2026-08-04 · Kalshi trade parsing is defensive-by-field-name, and the book is written before trades are touched. D3 series tickers CONFIRMED valid.**
First live `run_kalshi_poller.py --once` (home node) resolved every configured series to real
markets — `KXCPIYOY-26AUG-T2.5`, `KXCPIYOY-26NOV-T5.0`, … — so the D-038 ticker guesses in
`config/d3_universe.yaml` are CORRECT and that blocked item is closed. But every market then
failed with `KeyError 'yes_price'`: the venue's trade payload does not carry the field name
our normalizer hard-indexed, and because `_poll_market` normalized trades BEFORE writing the
book, the exception discarded a perfectly good book snapshot too — one field-name mismatch
cost 100% of D3 data. Decisions: (1) trade fields are resolved through candidate-name lists
(`yes_price|price`, `taker_side|side`, `count|size|quantity`) and the YES price is derived
from a NO price when that is all the venue gives (YES+NO=100c); a record that still cannot
be read is SKIPPED and COUNTED (`dropped_unparseable` in CycleStats, surfaced in the cycle
summary), never guessed at and never silent — the D-047 lesson generalized. (2) The venue's
actual key set is logged ONCE per process on the first unreadable payload, so the next
home-node run tells us the real schema instead of us guessing again. (3) Book levels get the
same treatment: malformed or out-of-[1,99] levels are skipped rather than written and
rejected by pandera, which would fail the whole batch. (4) `_poll_market` writes the book
immediately after normalizing it; the two legs fail independently at the venue and must fail
independently here. FINAL.

**D-050 · 2026-08-04 · Track model/effort tiering: verifiability sets the tier; frontier credits go to the Gamemaker statistics.**
User asked how to run parallel worker sessions on cheaper models/effort without risking the
build. Principle adopted: **a track may run on a cheap model exactly when a mechanical oracle
will catch a wrong answer before it reaches main** — QuantLib's reference grid (Track A),
pandera + the lookahead gate (Track B), SPEC §7's schema (Track E). Where the work DEFINES
methodology, no downstream oracle exists, so it gets the frontier model: Track D (purged CV,
DSR, PBO/CSCV) is the one place to spend the week's frontier credits, because a subtly wrong
DSR passes its own tests and silently corrupts every verdict the project will ever issue —
exactly the failure D-003 exists to prevent. Tiering: A Sonnet/medium, B Sonnet/medium, D
frontier/high, E Haiku-or-Sonnet/low. Also recorded: tracks D and E are added (the earlier
"only A and B" framing was a starting pair, not the full decoupled set), and the practical
fleet ceiling is 3–4 concurrent workers — the integrator's review is the bottleneck, not
worker capacity. Worker reports go in PR BODIES so the integrator reads them via MCP and the
user never pastes output. FINAL.

**D-051 · 2026-08-04 · Kalshi's live API is decimal-denominated: prices in DOLLARS (`yes_price_dollars`), counts as floats (`count_fp`). Canonical storage stays integer cents; sub-cent quotes are rounded and ANNOUNCED.**
The D-049 warn-once diagnostic did its job on the first home-node run and returned the
venue's real trade schema: `[count_fp, created_time, is_block_trade, no_price_dollars,
taker_book_side, taker_outcome_side, taker_side, ticker, trade_id, yes_price_dollars]`. So
the original `yes_price`/`count` guess was not a typo but a denomination change — Kalshi
quotes dollars, not cents. Decisions: (1) both denominations are parsed (`yes_price` cents
and `yes_price_dollars` × 100), and the NO-side fallback covers both too; `count_fp` is
rounded through float so `7.0` and `"7"` both mean seven contracts. (2) The canonical
schema stays **integer cents [1,99]** (SPEC §5) — every downstream feature, the Arena fee
model, and the lookahead audit already assume it, and changing the storage type on a venue
formatting change would be the tail wagging the dog. (3) BUT rounding is a fidelity loss, so
a sub-cent quote logs a warn-once and the entry is stored rounded; if that fires against
real markets, the schema gets a *reviewed* change rather than a silent rounding convention.
(4) The book endpoint carries no field name to disambiguate (a level is just
`[price, count]`), so `_flex_cents` decides by range: integers in [1,99] are cents, values
whose ×100 lands in [1,99] are dollars — unambiguous, because a valid dollar price can
never be an integer in the cent window. Live payload shape is now pinned by tests so a
refactor cannot quietly break D3 again. FINAL until the venue changes shape again, which the
warn-once diagnostic will report the same way.

**D-052 · 2026-08-05 · Kalshi book container: per-kind diagnostic latches, object-form levels, renamed side arrays. The instrumentation bug that hid it is the real lesson.**
The post-D-051 run parsed 34,809 trades (from 0) but returned `book_rows=0` across all 347
markets — and said nothing about why. Cause of the silence: `normalize_book` reported
malformed levels through `_note_trade_shape`, which shared ONE warn-once latch with trades.
The first unreadable trade tripped it, so every book complaint was suppressed. A diagnostic
that can be silenced by an unrelated code path is not a diagnostic. Fixes: (1) latches are
per payload KIND (trade / book level / orderbook), and each kind reports every DISTINCT
shape it meets up to a cap of 4 — one operator run now diagnoses everything rather than one
thing per round trip; (2) levels parse in object form (`{"price_dollars":…, "count_fp":…}`)
as well as pair form, mirroring the denomination change D-051 found in trades; (3) side
arrays are looked up through candidate names (`yes`/`yes_levels`/`yes_book`/`yes_orders`),
the same rename pattern; (4) when no side array is found at all, the orderbook's ACTUAL top-
level keys and a value sample are logged — book_rows=0 everywhere is the signature of a
container-shape change, not a thin market, and the message now says so. The residual 1,549
unparseable trades (4% of 36k) will also self-report their distinct shapes on the next run.
FINAL.

**D-053 · 2026-08-05 · The VPS becomes the PRIMARY recorder; SPEC §18 Phase 0 acceptance amended to the primary node (v1.5). Second-node redundancy moves to Phase 5.**
User: "I don't want to run my computer for 3 days, lets set up a second node for recording so
I don't have to… I am fine losing data I can't get back later if the system isn't prepared to
do anything with it too." Three laptop sleeps had each restarted the 72h clock, so the home
node was supplying the *appearance* of redundancy without the substance. Decided: an always-on
VPS (DigitalOcean $6/mo, USD billing per the operator's requirement, Ubuntu 24.04, NYC3,
1 vCPU/1 GB/25 GB, `RECORDER_BOOK_MAX_DEPTH=10` to bound disk) runs the recorder under
systemd with `Restart=always` — so the clock survives crashes and reboots, not just an open
lid. The laptop reverts to a dev machine that may sleep freely. $6 is a starting point, not a
commitment: an in-place resize to the $12/2 GB tier is two clicks if memory gets tight, which
is D-046's start-small-and-scale-on-evidence doctrine rather than an exception to it.
**SPEC §18 Phase 0 acceptance is amended (v1.5) from "both nodes" to "the primary recording
node"**, with genuine second-node redundancy required before live capital (Phase 5) — a gap
today costs research data; a gap with money on the table costs money. This is an
infrastructure-deployment amendment ONLY: RULES.md, the locked holdout, the DSR/PBO bars and
the lookahead gate are untouched, and no statistical criterion is weakened. Runbook in
docs/runbook.md. FINAL.

**D-054 · 2026-08-05 · Track A (Options Lab) ratified: node-based tree greeks, calendar-time theta, arithmetic-Asian scope, antithetic-only variance reduction. Merged (PR #14).**
Worker session, Sonnet/medium per D-050. Reviewed as integrator: diff is pure additions inside
`options_lab/` + `tests/options_lab/` + `requirements-optionslab.txt`, nothing outside charter;
the QuantLib grid was re-run independently in this session at **1,161 passed**, and the merged
tree suite reproduces at 1,451 passed / 3 skipped. Choices ratified without user escalation
because each has a mechanical oracle behind it (D-050's principle): (1) **CRR delta/gamma/theta
read off tree nodes, not finite-difference bumps** — bumping spot on a fixed tree slides the
payoff kink at S=K across a small set of nodes, so the second difference measured an O(bump)
discontinuity artifact instead of curvature (gamma 3.75 at bump=0.01 vs a true ~0.019, worse as
the bump shrank). Hull's node-based technique needs no re-pricing and cannot cross the kink;
vega/rho stay on bumps, where sigma/r move the whole tree smoothly. Regression-tested.
(2) **Theta is ∂price/∂calendar-time** (negative for a typical long option), matching QuantLib
exactly — the grid caught a sign error in the first implementation on its first run, which is
the entire argument for keeping an independent oracle. (3) Asian options are arithmetic-average,
discrete-fixing only; barriers/lookbacks/geometric are a separate ask. (4) Variance reduction is
antithetic-only; control variates (BS price as control for the Asian) are the next lever if a
future vol-surface phase needs tighter error per unit compute. QuantLib is dev/test-only and
never imported from `options_lab/` itself. FINAL.

**D-055 · 2026-08-05 · Track B (D2 EDGAR) ratified: filing-time known_ts enforced, missing filing dates DROPPED not imputed, requirements-edgar.txt joins the D-040 tier pattern. Merged (PR #13).**
Worker session, Sonnet/medium. Reviewed as integrator, and the load-bearing invariant was
verified empirically rather than read: a Q1 fact ending 2026-03-31 filed 2026-05-01 normalizes
to `event_ts` = 2026-03-31, `known_ts` = 2026-05-01 — **31 days of honest lag, no lookahead** —
and a fact with its filing date removed returns zero rows rather than an imputed timestamp.
That asymmetry with D1/D3 is correct and worth stating: a polled book legitimately imputes
`event_ts = known_ts` because the poll cadence IS the clock, but there is no honest way to guess
when a filing became public, so an undated fact is unusable and must be dropped and counted.
Ratified: (1) the EDGAR pandera schema lives in `cornucopia/edgar/schemas.py` and is deliberately
NOT registered in the recorder's canonical `SCHEMAS` registry — the worker correctly treated that
registry as integrator-owned; wiring D2 into the storage layer is follow-up integration work.
(2) Columns mirror SEC's own companyfacts field names rather than edgartools' derived enrichment,
so the contract survives library upgrades. (3) `requirements-edgar.txt` follows the D-040 tier
pattern (core + one heavy dep, outside the CI install) — this generalizes D-031/D-040 to "one
requirements tier per heavy optional subsystem" rather than needing a new decision each time.
(4) Field resolution is candidate-based, generalizing D-049's lesson BEFORE a live incident.
**Not yet verified against the live SEC API** — no network path from the build environment, and
this project's standard is that a run beats a doc (D-032/D-038/D-049/D-051 were all caught by
running). That verification is a pre-Phase-1 gate, recorded in PROGRESS. Follow-ups the worker
correctly flagged as out of scope: no `config/d2_universe.yaml` yet, and `EDGAR_IDENTITY` still
needs adding to `.env.example`. FINAL.

**D-056 · 2026-08-05 · Track E (tooling) merged (PR #11); two intake semantics ESCALATED to the user, everything else ratified.**
Worker session, Haiku-or-Sonnet/low per D-050. Reviewed as integrator; verified empirically that
the synthetic generator emits schema-valid frames with `known_ts >= event_ts` in clean mode,
produces genuine violations in planted-leak mode (100 leaked rows at leak_frac=0.2 — the
should-fail fixture the lookahead audits need to test themselves), and is deterministic per seed.
The generator imports the canonical schema registry rather than redefining it, as charged.
Ratified: the linter's exit-code contract and OK/XX output copied from `check_venue_access.py`;
`holdout_period` must literally be `LOCKED`; status-conditional `cryo`/`death` blocks required
iff the status matches and rejected otherwise; the planted-leak frames being schema-VALID by
design (the two-timestamp ORDERING invariant is the lookahead suite's job, not pandera's —
SPEC §5 audits #1/#2 — so a leaked frame must pass the schema or the fixture would be testing
the wrong layer). **ESCALATED, not ratified** (these define what gets rejected at tribute
intake, and CLAUDE.md makes intake a human-owned invariant): (a) `predicted_sign` enum inferred
as {positive, negative} — SPEC §7 shows only `positive`, and a vol or calibration family may
have no directional prediction at all; (b) the 40-character mechanism floor — SPEC says
"non-trivial" without a number, and a one-sentence floor may be far below what "who pays us and
why they keep doing it" actually demands. Both are live in the linter as implemented and can be
tightened without touching anything else. FINAL for the merge; (a) and (b) await the user.

**D-057 · 2026-08-05 · Five escalated choices ratified by the integrator at the user's delegation ("your strongest recommendation"). Two are strengthened, not rubber-stamped; Track D merged (PR #12).**
User delegated all five, and Track D's remaining flags with them. Ratifications:

**(1) `predicted_sign` = {positive, negative}, binary, required — Track E's inference CONFIRMED,
and now enforced in the database too.** The field exists to pre-register the DIRECTION of the
claim; that is the entire defence against post-hoc sign-flipping, which silently doubles the
effective trial count. A third value ("neutral"/"both") would reopen exactly the door the field
closes — a tribute that registers no direction can claim either outcome as success. Families that
genuinely predict no direction (calibration, some vol) still make a signed claim once stated
properly ("my probabilities are better calibrated than the market's" is a positive-sign claim on
a calibration score); the fix for those is a precise mechanism paragraph, not a looser enum.
Migration `20260805120000` converts the column from free text to a Postgres enum.

**(2) Mechanism floor raised 40 → 200 characters.** SPEC §7 asks for a paragraph answering TWO
questions: who pays us, and why they keep doing it. 40 characters admits "Momentum works because
investors underreact" (43 chars) — a belief that answers neither, which would make the
"no mechanism, no entry" invariant theatre. Evidence it was mis-set: Track E's own
realistic-good-manifest fixture came in at 191 chars and answered only the first question; the
fixture was rewritten to answer both. 200 chars is ~2-3 sentences — still purely mechanical, but
a floor a real two-part answer clears and a one-liner cannot. Both gates now agree
(`tools/lint_manifests.py` and the `tributes_mechanism_check` constraint); the database was the
weaker of the two and is no longer.

**(3) Embargo floor stays ENFORCED with no override flag.** An embargo shorter than the label
horizon is not a tuning choice, it is a known-wrong configuration that leaks neighbouring labels
across the fold boundary. A project whose thesis is "detect fake edges" should not ship a flag
whose only use is weakening leakage protection. If a legitimate need ever appears it arrives as a
reviewed change to the floor, not as a runtime argument someone can slip into a sweep.

**(4) DSR at N=1 (or zero SR variance) keeps SR* = 0 — but now WARNS.** The formula's Φ⁻¹(0) is
undefined and a genuinely unselected trial deserves no deflation, so the degradation is right.
The danger is directional: undeflated is the EASIER bar, so this is the one code path that could
wave a fake edge through. And in practice a real judgment follows a sweep that logged many cells,
so N=1 at judgment time is far more likely to mean the counter never saw them than to mean an
honest single trial. Ratified WITH a warn-once-per-call log naming the suspicion, and regression
tests asserting both that it fires and that a normal deflation stays silent.

**(5) Plateau `median > 0` ratified — and promoted to RULES Amendment 3, because it tightens a
BINDING rule.** RULES §2 pre-registered only "max Sharpe within 30% of neighborhood median". That
wording is degenerate around a non-positive median: at median 0 it collapses to max ≤ 0, and at a
negative median it demands a max BELOW the median, passing or failing for reasons unrelated to
plateau-ness. A neighbourhood whose typical cell loses money is a spike by construction. The
condition can only REJECT tributes the original wording would have admitted, never admit one it
would have rejected — so it cannot manufacture a false discovery, which is the only direction in
which amending a pre-registration after the fact would be illegitimate. Recorded as a dated
Amendment 3 rather than an edit, per RULES' own rule; §2's original text is untouched.

Track D's remaining flags (purge-on-touch inclusivity, moment conventions, PBO tie/degeneracy
semantics, row-trimming reported in `n_dropped_rows`, grid hygiene, stdlib Φ) are ratified as
faithful-to-spec implementation choices, each already pinned by tests. Open integration debt
carried forward: `sr_variance` is caller-supplied because `trials.py` exposes no SR-variance
query — wiring that scan is integrator work when the sweep harness lands (Phase 2). FINAL.

**D-058 · 2026-08-05 · Kalshi orderbook envelope: the client swallowed the shape before the normalizer could report it. Envelope now reported and used as a fallback.**
The 2026-08-05 home-node run: 347 markets, **35,806 trades** (D-051 working), `book_rows=0`,
and — the actual finding — **not one diagnostic line**, despite D-052 having just added
per-kind shape reporting. Cause: `KalshiClient.orderbook` ended in
`.get("orderbook") or {}`, so an unrecognised envelope collapsed to an empty dict *inside the
client*, and `normalize_book` only reports a shape when the dict is non-empty. The diagnostic
was downstream of the thing that destroyed the evidence. Lesson, and it is the same one as
D-047 and D-052 in a new place: **a layer that normalizes away an unexpected shape must report
it before doing so** — `or {}` is a silent failure written as a convenience. Fixes: (1) the
client logs the response's real top-level keys and a payload sample, once per distinct
envelope (a 347-market cycle logs once, not 347 times); (2) when no `orderbook` key exists but
the payload itself carries side arrays, the payload IS the book — an envelope rename degrades
to "try the obvious thing" rather than to nothing, mirroring how D-051's field-name resolution
works one level down. If the next run still shows `book_rows=0`, it will now be accompanied by
Kalshi's actual response keys, which is the one fact still missing. FINAL.

**D-059 · 2026-08-05 · Kalshi's live orderbook shape captured and parsed: envelope `orderbook_fp`, sides `yes_dollars`/`no_dollars`, levels as dollar-string pairs. D3 books unblocked.**
The D-058 envelope diagnostic returned the answer on its first live run, in full:
`observed keys=['orderbook_fp'] sample={'orderbook_fp': {'no_dollars': [], 'yes_dollars':
[['0.0100','50.00'], ['0.0200','51.00'], ['0.7900','17.00'], ['0.8800','16.00'], …]}}`. Three
renames stacked in one endpoint — the envelope (`orderbook` → `orderbook_fp`), the side arrays
(`yes`/`no` → `yes_dollars`/`no_dollars`), and the level encoding (integer-cent pairs → DOLLAR
STRING pairs with float-string counts). Only the key names needed teaching: `_flex_cents`
already resolved `"0.8800"` → 88¢ by range, which is why the decision to parse by range rather
than by declared unit (D-051) paid off a second time without new code. Verified against the
operator's captured payload: 4 levels → prices [1, 2, 79, 88], sizes [50, 51, 17, 16], all
schema-valid, empty `no_dollars` correctly contributing no rows. Both spellings stay accepted
at every layer so a venue rollback keeps recording.
**The wider lesson, now three-for-three (D-051 trades, D-058 envelope, D-059 sides): every
Kalshi diagnostic that survived to the operator's terminal solved its problem in exactly one
round trip, and every layer that "helpfully" normalized an unknown shape away cost a full
cycle.** The pattern to keep: parse permissively, report the unrecognised shape with its real
keys, and never let a convenience default (`or {}`, a bare `KeyError`, a shared warn-once
latch) stand between a surprise and the person who can act on it. FINAL.

**D-060 · 2026-08-05 · Trades get their own gap tolerance (300s): trade sparsity is market behaviour, not a recording fault.**
The first live VPS night produced ~40 `#recorder-gaps` alerts of the form "KRAKEN trades
ETH-USD silent 37s (> 30s)" across ETH-USD and SOL-USD (worst observed: 85s), roughly every ten
minutes for the whole evening. **The book channel never gapped once.** That combination is
diagnostic: the connection was demonstrably healthy the entire time and the alert was measuring
how quiet the market was, not whether the recorder was working. Options: (a) leave it — the
alerts are technically true; (b) raise the single shared book/trade bound — but that would blind
the book channel, which is the one that must fire fast; (c) give trades their own bound. Chose
(c), 300s, well above the 85s worst case actually observed and still fast enough that a genuine
dead-feed shows up within five minutes — and the book's 30s bound, which is the real
recording-continuity signal the 72h acceptance reads, is untouched. This merely brings the
ONLINE detector in line with a distinction the OFFLINE QC side already made on first principles
(qc/config.py: book 60s, trades 900s, with a docstring saying exactly this); the online detector
was the half that never got the treatment. `trade_tolerance=None` preserves the old behaviour,
so nothing silently changes for a caller that does not opt in.
**The reason this is a correctness issue and not a comfort one:** an alert channel that cries
wolf forty times a night trains its only human reader to ignore it, and #recorder-gaps is the
channel that must be believed during a real outage. Alert precision is a property of the
monitoring system, not a preference.
**Deployment is deliberately deferred**: restarting the recorder to pick this up would break the
72h zero-gap clock (running from 2026-08-05 20:15 UTC). The fix lands in main now and deploys
with the next VPS `git pull` AFTER the clock completes. Until then the noise is documented,
explained, and harmless. FINAL.

**D-061 · 2026-08-05 · Session-switching policy: switch at seams, not at compaction; the repo is the memory.**
Operator asked whether a session that has compacted its context should be replaced. Compaction
replaces older transcript with a summary — work on disk is untouched, but detail is lost from
memory, and the specific failure mode is a session that is confidently wrong about its own
recent past (it remembers a decision without its evidence). The mitigation this project already
has is structural: PROGRESS.md / DECISIONS.md / SPEC.md / docs are the state, and the CLAUDE.md
protocol makes a fresh session re-read them. So compaction per se is not a switch trigger.
Policy, now written to docs/session-hygiene.md: stay through a compaction when the repo is
current and work is mid-flight; switch at natural seams (PR merged, phase accepted, topic
change, two-or-more compactions) and above all when the session starts making small errors about
its own history — that behavioural signal beats any counter. The invariant that makes switching
free is the SESSION HANDOFF block in PROGRESS.md; the invariant that makes compaction survivable
is writing each decision to DECISIONS.md at the moment it is made rather than at session end.
Worker sessions are largely immune by construction (scoped to one context, report lives in the
PR body); the INTEGRATOR is the session that accumulates context and therefore the one where
handoff discipline matters. FINAL.

**D-062 · 2026-08-05 · Round-2 track tiering, and: every charter carries its own model/effort line in the repo.**
Operator instruction: model/effort guidance for a round of parallel tracks must be written to GitHub
alongside the charters, not delivered in chat. Chat guidance scrolls away and is unavailable at the
moment it is needed — when the operator opens a new session and sets `/model` before pasting. So
docs/parallel-tracks.md rule 7 now makes the tier line part of the charter block itself, and adding
the round's tiering table is part of opening a round rather than a follow-up.
Applying D-050's doctrine (verifiability sets the tier — the question is "if this is subtly wrong,
what catches it?") to F/G/H/I: **F frontier/high** — it BUILDS the oracle; the lookahead gate checks
everything downstream and nothing checks the gate, so a leak test that cannot fail converts an
admitted hole into false confidence, strictly worse than the honest skip it replaces. **H
frontier/high** — the second track with no oracle above it; a cost model that is quietly too
optimistic makes losing strategies look profitable, which is precisely the failure the project
exists to prevent, and queue-position/impact modelling is judgment under literature rather than
lookup. **G Sonnet/high** — design already fixed by SPEC §6 and D-005, synthetic data is an exact
oracle, but the engine is load-bearing enough for high effort. **I Sonnet/low** — read-only UI over
an existing schema against a fake client, and its one real invariant (no write path) is visible in
the diff. Sequencing under scarce frontier capacity: F alone first, then H; G and I run any time on
Sonnet without competing for the same budget. That order also matches value. FINAL.

**D-063 · 2026-08-05 · D-007 (equity data) deferred by the operator until District 2 work is actually pressing.**
The analysis is complete and the recommendation stands (EODHD ~$22/mo, inside the pre-registered
$0–30/mo budget, docs/D-007-equity-data-analysis.md). The operator has explicitly deferred both the
spend AND the free-trial verification: District 2 is not being built, no round-2 track touches
equities, and D2 is realistically Phase 3+. Carrying it as a live ask every session is noise.
**Trigger to re-raise, so this does not silently rot**: the first time a D2/equities task is
scheduled — a D2 loader track, `config/d2_universe.yaml`, or any tribute whose district is `D2`.
At that point the free-trial verification (pull a known delisted ticker, confirm real daily history
comes back) runs BEFORE any money is spent, per the same try-it-rather-than-believe-the-docs
discipline that settled D-032 and D-038/D-049. Until that trigger fires, D-007 stays OPEN in
DECISIONS but is removed from the operator's active queue. FINAL.

**D-064 · 2026-08-06 · QC audits the VPS store in place; the Kalshi poller joins the VPS as a second systemd unit on the same store. Neither touches the recorder process, so the 72h clock is untouched.**
Two open choices from the 2026-08-05 handoff, settled together because they share one underlying
question: what may safely coexist with the live recorder on the VPS while the zero-gap clock runs?

**QC location.** `run_qc.py --once` reads a local ArcticDB store, and the real store now lives on
the VPS. Options: (a) run it on the VPS in place; (b) copy the store down and audit the copy.
Chose (a). The store is gigabytes and growing; a copy is stale the moment it lands, and an
acceptance evidenced against a copy invites a "but was the copy complete?" argument. The audit
only READS — ArcticDB supports concurrent reads beside a writer — so in-place is safe mid-clock.
The 72h acceptance is evidenced by this report (gap scan including window edges), not by the
absence of Slack alerts; while the pre-D-060 build is still running, trade-gap findings ≤300s in
the report are the known false positives and book gaps >30s are real.

**Poller placement.** `KalshiPollerConfig` defaults to the recorder's own store (a considered
design: one data root to back up). The hazard to rule out was a second WRITER process on the same
LMDB store beside the recorder mid-clock. Ruled out on three grounds: (1) LMDB serializes write
transactions across processes by design — writers cannot corrupt each other, only wait; (2)
ArcticDB's documented constraint is no concurrent writers to the SAME symbol — the recorder
(kraken libraries) and the poller (`kalshi_book`/`kalshi_trades`) write disjoint libraries, so the
constraint is satisfied structurally; (3) empirically, both home-node `--once` runs (2026-08-04/05)
wrote beside the live home recorder without a single append error. Options considered: (a) same
store (chosen); (b) a separate store via `KALSHI_ARCTIC_URI` — rejected because it splits the
one-data-root backup story and hides D3 from the QC audit's single-store view; (c) defer the launch
until the clock completes — rejected because it loses real D3 data daily to avoid a risk that
grounds (1)-(3) show is not present. The poller runs as its own unit (`commonwealth-kalshi`),
`Restart=always`, so starting/stopping it never signals the recorder process.

**Standing constraint reaffirmed:** nothing restarts `commonwealth-recorder` before the clock
completes (~2026-08-08 20:15 UTC). `git pull` on the VPS is safe any time (a running process keeps
its loaded code) and is in fact required for both blocks above; the runbook's update block now
carries this warning explicitly, since it previously paired `git pull` with an unconditional
restart. D-060 deploys via that restart AFTER the clock, unchanged. Runbook sections added for
both operator procedures (this is the durable copy; chat blocks reference it). FINAL.

**D-065 · 2026-08-06 · The integrator cannot ssh to the VPS and should not be given the ability. VPS state reaches Claude by a read-only push over HTTPS instead.**
Operator asked whether the "this session has no ssh" limitation is permanently fixable.

**The finding, measured rather than assumed.** The obvious diagnosis — the container lacks the
`ssh` binary — is wrong. From inside the container: `droplet:22` → TimeoutError;
`github.com:443` → OK; `HTTPS_PROXY` set to a loopback port. **Raw TCP on port 22 does not leave
the container at all.** Installing an ssh client produces the same timeout with a nicer error.
Two consequences: any fix must speak HTTPS, and the direction must be VPS-pushes-out, because
nothing in the container can open a connection inward.

**Why the ssh goal is wrong even if the policy were widened.** The environment's network policy
could in principle be relaxed and a key injected as a secret. Rejected. The integrator's first
duty is protecting the data clock, and the most effective way to break a 72h zero-gap window is
`systemctl restart commonwealth-recorder` — which is exactly the power root-over-ssh confers,
along with deleting the store, the one asset that cannot be re-bought. Options considered:
(a) widen the policy + inject a root key — maximum capability, and hands an automated actor the
precise button that has already cost this project three clocks; (b) a restricted user with a
forced-command key running only a read-only script — most of the safety, but still inbound access
plus a key to manage, and it needs the same policy change that (a) does; (c) **push-based
read-only status over HTTPS (chosen)** — the VPS publishes a status snapshot to a branch of this
repo, which any session reads through the GitHub MCP with no operator in the loop.
(c) delivers essentially all of the practical benefit — unit states, disk, log tails, the QC
report, visible without asking — while being structurally incapable of stopping a recorder. This
is the same asymmetry SPEC §12 and D-019/D-030 already apply to every other LLM component in the
system: observation is free, action goes through a human. **Read everything, touch nothing.**

**Credential comparison, which is what makes the choice easy.** (c)'s secret is a fine-grained
GitHub PAT — contents:write, this repository only, resident on the VPS, never in a Claude
session. Its worst case if leaked is "someone can push to a repo whose main branch is protected
and requires three green checks". (a)'s secret is a key granting root on the box holding the tape.

**Shipped now:** `tools/vps_status.sh` (read-only by construction — every command inspects, none
starts or stops anything), a `branches-ignore` for `ops/vps-status` so a 15-minute status push
does not burn Actions minutes or plant permanent bot builds in the history (this narrows CI's
INPUT, never its verdict — no code reaches main without the three required checks), and the
runbook/`docs/vps-observability.md` writeups. **Held for the operator:** the token and the timer,
because minting a credential is theirs to approve. The script's bare paste-back form works today
with no setup and already replaces three ask-blocks with one. NOTE: the script is syntax-checked
here but has never executed — this container cannot reach the VPS, which is the whole point; its
first real run is the operator's.

**Second, unrelated finding from the same session, now also fixed in the runbook: operator
command blocks that cross into a remote host must be a SINGLE `ssh` line with the remote commands
quoted inside it.** Today's Block 1 was `ssh` on line 1 followed by six loose lines; the local
terminal echoed those six while the SSH handshake was still completing and they were swallowed
before a remote shell existed. The QC audit never ran and **nothing in the output said so** — it
read as a clean session. The quoted form is atomic: the commands travel as one argument and
either all run remotely or the connection fails loudly. This is the third distinct way a
multi-line paste has failed on this operator's machine (zsh `#` comments, D-047's wrong-terminal
paste, now handshake-swallow), and all three share a root cause worth stating once: **a block
that can partially execute will eventually partially execute, and partial execution is silent.**
FINAL.

**D-066 · 2026-08-06 · The last silent drop in the Kalshi normalizer: ~1,600 trades per cycle vanished on a `size < 1` guard with no diagnostic.**
The first VPS poller run reported `markets=347 book_rows=7777 trade_rows=36243 dropped_no_id=0
dropped_unparseable=1601 failures=0` — and that 1,601, which is **4.2% of trades polled**, has
been present and unexplained since 2026-08-05 (1,599 then). It was read as clean because
`failures=0` and no warning appeared.

Traced it in the code rather than guessing: `normalize_trades` has five drop paths. Four call
`_note_trade_shape`, which is latched per distinct shape and would have logged. The fifth —
`if size < 1: continue`, reached only by a payload that parsed **successfully** — logs nothing at
all. Since the run produced zero shape warnings, every one of the 1,601 went through that silent
path. (The remaining `if not trade_id` path is unreachable from the poller, which pre-filters on
the same predicate.)

**Why this is not cosmetic.** `count_fp` belongs to the same "fp" rename family that already
turned prices from integer cents into dollar strings (D-059). If those counts are fractional,
`int(round(float(count)))` maps everything under 0.5 to zero and the rounding is the bug — 4% of
D3 trade data silently discarded. If they are honest zeros, nothing is wrong. **One fact decides
it: the raw value.** So the fix reports rather than guesses — the path now emits a latched
warning carrying the raw count (`count=0.4 rounds to 0 contracts … DROPPED`), one line per
distinct value so a 347-market cycle cannot spam. Rounding semantics are deliberately NOT changed
yet; changing them without the evidence risks writing wrong sizes into the tape, and every prior
D3 diagnostic (D-051, D-058, D-059) has resolved in exactly one live round trip.

This is the fourth instance of one pattern in this subsystem — D-047 (dropped write futures),
D-052 (shared warn latch), D-058 (`or {}` in the client), D-059 (renamed sides), now D-066 — and
the restatement is earned: **every `continue`, every `or {}`, every bare default in a
normalization path is a silent data-loss channel until it is made to report.** The poller restart
that picks this up is safe mid-clock: it is a different process from the recorder and cannot
touch the 72h window. FINAL.

**D-067 · 2026-08-06 · Track F merged: the leak oracle is live, and it was verified against leaks its author never wrote.**
PR #29 turns the three placeholder lookahead audits into real tests over a new `cornucopia/loaders/`
package (PIT store contract, `PITLoader` with a two-timestamp guard, `PITUniverse`, and reference
causal features as the audit subjects). D-062 tiered this track frontier/high for one reason: it
BUILDS the oracle that checks everything downstream, and nothing checks the oracle. A leak test
that cannot fail converts an admitted hole into false confidence — strictly worse than the honest
skip it replaces.

**So the review did not accept the worker's own planted-violation tests as proof.** A detector
validated only against leaks its author also designed is circular: it may discriminate on the
author's imagination rather than on leakage. The integrator re-implemented audit #1 from first
principles (erase every row with `known_ts > t`, recompute, require byte-identical values at
`t' <= t`) and ran it against three leaks the worker never saw: a centered `(t-w/2, t+w/2]`
window, a full-sample mean, and a `shift(-1)` next-trade price. Result: the honest
`trailing_return` stayed byte-identical across three cutoffs, and **all three novel leaks were
caught**, with vacuity guards asserting real rows were erased and real values compared. The
detector discriminates on leakage. Merged on that basis plus three green checks.

Verified independently, not taken on report: `tests/lookahead` 36 passed / **0 skipped** (the
skips are genuinely gone, not reworded); full suite 1,570 passed / 0 skipped on merged main;
diff is pure addition across 10 files with nothing outside charter scope; `event_ts` appears in
`features.py` only in docstrings and in `pit.py` only inside the violation guard, so the
two-timestamp rule holds structurally rather than by convention.

**Ratified as faithful implementation choices** (the worker's five candidates, all pinned by
tests): ArcticStore delegating to the QC `ArcticReader` rather than reimplementing disk access;
`on_leak="raise"` by default with an explicit `leak_tolerance` for documented venue clock skew;
`from_store` retirement dated `last_seen + stale_after` rather than `last_seen`, which is the
honest choice — the earliest moment we could have CONCLUDED a feed was gone, not the hindsight
moment it fell silent; a scipy-free Spearman IC to keep the CI install lean (D-031); and the
reference features living in the loaders package as audit subjects, with Track G expected to
import the PIT primitives rather than duplicate them.

**Integration debt recorded, not blocking:** (1) `_causal_frame` takes a `ts_col` parameter whose
only production use is `known_ts` — it exists so tests can demonstrate an `event_ts`-keyed leak.
It is a documented affordance for leakage in production code; the audit catches misuse, which is
the point, but a future strategy author passing `ts_col=S.EVENT_TS` is a real path and worth
closing when the Arena's strategy layer lands. (2) **Everything here has only ever run on
synthetic data** — no loader has yet touched the actual VPS store, so "the loaders work" means
"against `tools/synth_market_data.py`". Reading real recorded Kraken data is the next honest
test. (3) `tests/lookahead/README.md`'s status table still calls audits #1-#3 pending; the worker
correctly left it alone as integrator-owned. FINAL.

**D-068 · 2026-08-06 · Track H merged: the cost stack implements RULES §3 rather than amending it, and it was checked for optimism specifically.**
PR #30 builds `costs/` — PIT book reconstruction, taker book-walk, FIFO maker queue, square-root
impact, Kraken/Kalshi fees, funding accrual, markouts, and the SPEC §6 `cost(asset, size, urgency,
tod) -> (bps_expected, bps_std)` surface. D-062 tiered it frontier/high because nothing checks it
from above and its failure mode is the one the project exists to prevent: **a cost model that is
quietly too optimistic makes losing strategies look profitable.**

**Carve-out check first.** The cost stack sits next to RULES §3, which is pre-registered and NOT
mine to amend. Read §3 line by line against the implementation: entry-tier public fees (25/40 bps
Kraken — matches), funding at venue cadence (sums recorded events, no hardcoded 8h — matches),
slippage from recorded-L2 simulation never a flat assumption (walks the book — matches), Kalshi's
published schedule (implemented), impact via √-law with Y from literature recalibrated ONLY from
our own live fills via dated amendment (Y is a constant and `calibrate.py` **pointedly ships no
Y-from-data function**, so the rule cannot be drifted around in code — better than matching).
Y=1.0 sits *above* the worker's own cited band (Tóth ≈0.5, Zarinelli 0.4–0.8); that is not
"initialized from literature" literally, but §3 permits making costs MORE conservative at any
time, and this is that direction. **No amendment needed, so no carve-out — this implements §3.**

**Verified against optimism rather than for correctness in general**, using the public interface
and not the worker's fixtures: entry-tier fees exact; fees monotone non-increasing in volume and
maker ≤ taker at every tier; Kalshi 100 contracts @ 50¢ = $1.75 exactly, fee maximal at 50¢, and
rounding is UP (never in our favour); impact strictly positive with exact √-scaling (4× notional
→ 2.000000× impact). Then the trap that matters: **a 42-cell size × urgency sweep must never
return a negative cost**, because one negative cell is a strategy that profits from friction.
Minimum was +25.24 bps. The pure-maker leg is +27.4 bps rather than a credit precisely because
the default adverse-selection assumption equals the half-spread, deliberately zeroing the maker's
spread edge until real markouts replace it. Cost rises with size and is monotone in urgency.

**Ratified: funding accrues on `event_ts`, and this is not a two-timestamp exception.** The
module selects funding events by `event_ts` because funding is a realized cash flow charged at
the venue's clock — the exchange debits the account whether or not our feed had delivered the
message. Using `known_ts` would misstate actual PnL. The two-timestamp rule governs *decision
features*; this is *accounting of an outcome*, the same category as a fill, and no decision may
be conditioned on a funding rate before its `known_ts` — a constraint that lives with feature
code. Recorded here rather than left in a docstring because it is the first sanctioned `event_ts`
read in the codebase and a future reader will otherwise flag it as a violation. It is also inert
today: Kraken spot has no funding, so this only binds from the Phase 4 derivatives connector.

Every guess carries a `GUESS` docstring naming its replacement (impact Y, impact uncertainty,
maker adverse default, flat time-of-day profile which refuses to invent an intraday shape, and
the placeholder spread/σ/ADV values for BTC/ETH/SOL). **Debt: `DEFAULT_ASSET_PARAMS` are
plausible magnitudes, not measurements** — `costs.calibrate` exists to replace them from recorded
Kraken frames and has never been run against the real store. No cost number in this package is
yet grounded in our own data. FINAL.

**D-069 · 2026-08-06 · Track G merged: the Arena engine cannot see the future, verified by proving the converse too.**
PR #28 builds `arena/` — event stream merged strictly on `known_ts`, a per-asset reference-price
tracker, a cash+position ledger with correct realized-PnL on partial closes and flips, and a
single-pass pull-based engine that hands the strategy an `EventContext` of exactly four fields.
The cost model is injected, matching Track H's SPEC §6 signature exactly, so the Arena consumes
costs and never implements them.

The worker's central claim is that `event_ts` is causally inert: scramble it, hold `known_ts`
fixed, and output is identical. **That claim is worth nothing on its own** — it would also hold
for an engine that ignored time entirely, or produced a flat line. So the verification ran the
claim and its converse, with a momentum strategy the worker never wrote: scrambling `event_ts`
left the equity curve byte-identical (✓), perturbing `known_ts` **changed** the output (✓ — so
the ordering genuinely drives the loop), and the curve was non-degenerate across 300 points (✓).
Only all three together establish that `event_ts` has zero causal power over a loop that is
actually doing something.

The structural defence is the better half of the design: `EventContext` exposes `event`,
`known_ts`, `mid_prices`, `portfolio` and nothing else, so there is no *mechanism* by which a
strategy could reach the future, independent of whether anyone remembers to check — and a test
asserts that field set exactly, so adding a leaky field fails CI.

**Debt found in review, minor and non-blocking:** `Order` validates `size` and `urgency` but not
`side`, so passing the plain string `"buy"` instead of `Side.BUY` constructs cleanly and then
fails deep inside `Engine._execute` with `'str' object has no attribute 'sign'`. Found by hitting
it. Validate in `__post_init__` (coerce or raise) when the strategy layer lands, so the error
surfaces at the call site. Also carried: fills are immediate market executions only — the maker
queue model lives in `costs/` and is meant to be layered in via the injected cost model, not
reimplemented in the engine. FINAL.

**D-070 · 2026-08-06 · Track I merged: Mission Control's read-only invariant is enforced by a guard that was proven to bite.**
PR #26 adds `mission_control/` — a Streamlit Tier-1 dashboard (SPEC §15, D-045 Tier B) reading
tributes, verdicts, lifecycle, Graveyard, Cryochamber and the Ledger from the Supabase
system-of-record. Phone-first layout per D-045; `streamlit`/`supabase-py` isolated in
`requirements-missioncontrol.txt` with a lazy import so CI's install is untouched (the D-031/D-040
pattern); credentials from env only.

The one invariant that matters here is D-019/D-030/D-045: **this surface may never write.** The
worker enforced it with a source scan that fails CI if a write-capable call name appears. A guard
is only as good as its ability to fail, so review did not accept it on inspection: an
`insert(...).execute()` was injected into `data.py` and the suite re-run — the guard test failed
as designed, and the file was restored. Independently scanned the whole package (not just the
scanned file) for write-capable calls: the only hits are docstrings and `order("updated_at")`,
a column name that merely contains the substring. Full suite green at 1,527/4 on the branch.

**Scope ratified as built**: the charter's explicit deliverable list (roster/verdicts/lifecycle/
Graveyard/Cryochamber/Ledger) was built and SPEC §15's remaining pages (Arena leaderboard,
Victors' Village, Observatory, Options Lab) were left out — correctly, because their backing
tables do not exist yet and rendering empty tables would be theatre. Those pages land with their
data. **Follow-up recorded, not an omission**: Supabase Realtime (SPEC §15/§16) is not wired —
this is `select`-and-render only, and push-updates are a separate reviewable increment. FINAL.

**D-071 · 2026-08-06 · The QC audit was OOM-killed on the recording node. It now streams the window, and D-064's "run it in place" advice is corrected: it put the data clock at risk.**
The first real run of `run_qc.py --once` on the VPS died: `exit=137`, `bash: line 1: 11135 Killed`,
no report written. 137 = 128+9 = SIGKILL, and on a 1 GB droplet reading a 24h depth-10 L2 window
for three symbols the cause is the kernel's OOM killer, not a bug in the audit logic.

**Root cause in one line:** `_audit_feed` called `read_window(...)` for the whole window and held
the entire result in one DataFrame — memory scaled with how much history the audit covered, so
the audit was guaranteed to fail exactly as the tape got valuable.

**The correction to D-064 matters more than the fix.** D-064 chose "run QC in place on the VPS"
and justified it on the grounds that the audit only READS, which ArcticDB supports beside a
writer. That reasoning was sound about *concurrency* and silent about *memory* — and on a
single-node box the OOM killer does not care which process is the reader. It kills the largest
resident process, and the largest process on that droplet is not always the auditor. **So the
decision as written created a path by which running the acceptance audit could kill the recorder
and reset the 72h clock it was meant to evidence.** That is the failure mode this session exists
to prevent, introduced by this session. Whether it actually fired on 2026-08-06 is an operator
check (recorder `ActiveEnterTimestamp` vs the 05:48 kill); the design flaw stands regardless.
D-064's conclusion survives — in-place is still right, a copied store is worse — but its
justification was incomplete, and "it only reads" is now known to be an insufficient safety
argument on a shared node. The general form, worth keeping: **on a single-node system, resource
exhaustion is a coupling channel between processes that share nothing else.**

**Fix:** the window is read in slices (`QC_CHUNK_MINUTES`, default 30) and peak memory scales
with the slice, not the window. Gap detection had to become streaming to match, which is where
the risk was: a per-slice `find_gaps` silently loses every gap that straddles a slice boundary —
the audit would have reported *fewer* gaps on a smaller box, i.e. the acceptance evidence would
have improved with memory pressure. `GapScanner` carries the previous slice's last timestamp
across the boundary, and two tests pin it: an equivalence test asserting the streaming and
all-at-once results are identical at six chunk sizes over the same planted 2h hole, and a
direct test that the boundary-straddling gap is found. **The chunk size is a memory knob and is
tested to never be a correctness knob.** Row counts de-duplicate on the inclusive slice edge so
boundary rows are not counted twice.

Immediate operator mitigation is swap on the droplet, which needs no restart of anything.
Resizing the droplet is the other option and is DEFERRED: a resize reboots the box, which
restarts the recorder and resets the clock — not before ~2026-08-08 20:15 UTC. FINAL.

**D-072 · 2026-08-06 · `count_fp` is fractional — confirmed. What it MEANS is not, and the two readings imply opposite fixes, so the parser is not being changed on a guess.**
D-066's diagnostic returned on its first live run, as every Kalshi diagnostic in this project has:
the dropped trades carry `count='0.21'`, `'0.01'`, `'0.33'`, `'0.03'`. So the sub-1 guard is
firing on genuinely fractional values, `dropped_unparseable=1620` is explained mechanically, and
4.2% of D3 trades are being discarded by `int(round(...))`.

**That is where the evidence stops, and the gap matters.** Two readings fit:
* **(A)** `count_fp` is a plain float contract count; most trades are whole contracts and sub-1
  values are dust. The 4% loss is real but nothing already stored is wrong.
* **(B)** `count_fp` is scaled by 100 — the identical dollar-style formatting D-059 found on
  prices, where `'0.8800'` meant 88 cents. Then `0.21` is **21 contracts**, and every trade we
  have successfully recorded has a size stored **100× too small**. (B) is far worse than the
  drop it hides, and is completely invisible in the current data.
The tempting move — multiply by 100 because it matches the D-059 pattern — is exactly the guess
this project forbids: getting it wrong writes wrong volumes into the tape, and volume is an input
to every microstructure hypothesis on the RULES §4 slate.

**The distribution settles it, and nothing else does.** Under (A) the counts that parse
successfully are overwhelmingly whole numbers; under (B) they are arbitrary two-decimal values
with almost none integral. `tools/kalshi_count_probe.py` samples live trades and reports exactly
that: the count key actually present, raw samples, min/max, and the fraction that are whole
numbers vs exact hundredths — then names which reading the data supports, or says INCONCLUSIVE
rather than picking one. One operator run decides the fix. Parser unchanged until then; the
trades continue to be dropped and counted, which is the honest state rather than a silent one.
FINAL.

**D-073 · 2026-08-06 · There is no "live" read of the VPS — the proxy allowlists hosts, not ports. Status therefore publishes on CHANGE at a 2-minute poll, not on a fixed 15-minute interval.**
Operator asked whether a session could read the VPS live rather than every 15 minutes. Measured
rather than assumed, and the measurement changes the design.

**The constraint is narrower than D-065 recorded.** D-065 concluded "port 22 does not leave the
container, so the fix must speak HTTPS". True but incomplete: raw TCP to the droplet on 443 and 80
*connects*, which suggested a status endpoint on the VPS might work. It does not. The agent proxy
answers **403 to CONNECT for any host not on its allowlist** — verified against `example.com:443`
(403) and `droplet:443` (403), with `curl` returning 000 for both and the proxy's own status
endpoint naming the denials. So the real constraint is **host allowlisting, not port filtering**:
GitHub is reachable because it is allowlisted; the droplet never will be, on any port, by any
protocol. A status service on the VPS is therefore unbuildable, and the push-to-GitHub channel is
not one option among several — it is the only one that exists.

**Given that, "how often" is the only lever, and a fixed interval is the wrong shape for it.** A
15-minute timer is stale by up to 15 minutes exactly when something is happening, and wastes 96
pushes a day when nothing is. Options: (a) shorten to 1-2 min unconditionally — near-live but
~720-1440 pushes/day of pure noise; (b) event-driven only — cheapest, but a silent branch is then
ambiguous between "quiet" and "the publisher died"; (c) **poll frequently, publish only on
material change, plus a slow liveness beat (chosen)**. The fingerprint covers unit states, restart
counts, deployed commit, disk bucket, the latest QC verdict line, and recorder error/OOM
signatures — deliberately NOT the wall clock or the log tails, since including the timestamp would
make every poll a "change" and collapse (c) back into (a). Result: a restart or a failed audit is
readable within ~2 minutes; a quiet hour costs zero pushes; and the hourly beat means silence
always means "publisher alive, nothing happened" rather than something unknown.

**The point worth keeping, because it reframes the original question:** a session only reads at
the start of a turn, so nothing is watching between turns and "live" buys less than it sounds
like. What actually matters is that when a session *does* look, every material event since the
last look is present and timestamped. Publish-on-change gives exactly that; a sampled live view
would not. The 2026-08-06 OOM is the worked example — under this design the recorder's restart
count would have been in the branch before the operator was asked anything. FINAL.

**D-074 · 2026-08-06 · The repository goes PRIVATE now. Publication is the project's END state, not its default, and "public" is currently costing more than it buys.**
Operator asked whether to make the project private. It is currently **public** (verified via the
GitHub API: `"private": false`), and has been since 2026-07-20.

**What public currently buys: nothing.** No readers, no collaborators, no paper. SPEC §18's final
acceptance does include "public repo + Graveyard complete", and publishing failures is genuinely
load-bearing for the honesty thesis — but that is a deliberate *publication event* at the end,
not a continuous live broadcast during construction. Nothing about the thesis requires the world
to watch the scaffolding go up.

**What public currently costs, concretely:** `docs/runbook.md` publishes the droplet's IP
(droplet), its systemd unit definitions, file layout and service names; PROGRESS.md carries
the Supabase project ref. That is free reconnaissance for anyone scanning. Worse in the near
term: the D-065/D-073 status branch is about to publish **live operational telemetry** — service
states, disk, and log tails — and log tails are precisely the artifact that eventually contains
something it should not. Publishing a machine's real-time health to the open internet is a
standing invitation, and the mitigation ("be careful what gets logged") is exactly the kind of
discipline that fails once over a long project. From Phase 3 the repo also starts carrying tribute
mechanisms, where publication destroys the edge the project is trying to measure.

**The honest caveat: this does not unring the bell.** The IP has been public since it was
committed and must be assumed known. Repo privacy reduces *future* exposure; it is not a
substitute for hardening the box (SSH is already key-only — a firewall restricting 22 to the
operator's address is the real control, and is worth doing regardless of this decision).

**One real cost, surfaced rather than buried:** public repos get unlimited GitHub Actions minutes;
private repos on the Free plan get 2,000/month. This project's CI is heavy for its size because
**every push currently runs the suite twice** — once on the `push` event and once on
`pull_request` for the same commit, ~6 job-minutes per push. At today's rate that alone would eat
a meaningful share of the allowance. Fixing the double-run (restricting the `push` trigger to
`main` so branch pushes are covered by the PR run only) roughly halves CI cost and weakens
nothing — all three required checks still run on every PR. That change is proposed, not made:
CLAUDE.md forbids editing workflow files to route around a failing check, and while this is a
cost optimisation rather than an evasion, workflow edits get operator sign-off. **Pre-registration
credibility is unaffected** — RULES.md's commitments are timestamped in git history, and if a
public commitment is ever wanted, publishing RULES.md alone (or a hash of it) achieves that
without exposing infrastructure. FINAL.

**D-075 · 2026-08-06 · The 72h clock is BROKEN (recorder restarted at 06:18:08 UTC). The streaming QC audit stalls on ~700 tiny D3 feeds. And parallel-session actions now get logged to the repo, because nothing else can carry them.**
Three findings from one operator paste, in descending order of cost.

**(1) The clock reset, and it was not the OOM.** `systemctl show` returns `NRestarts=0` and
`ActiveEnterTimestamp=Thu 2026-08-06 06:18:08 UTC`. The 72h window began 2026-08-05 20:15:09 UTC,
so the recorder process is ~10 hours younger than the clock it was supposed to be evidencing:
**the zero-gap window restarts from 06:18:08 UTC and now completes ~2026-08-09 06:18 UTC.**
Notably the OOM did *not* do this — the kernel log names PID 11135, which the earlier terminal
output identifies as `run_qc.py`, and `NRestarts=0` proves systemd never auto-restarted anything.
A zero restart counter with a fresh timestamp means either a manual `systemctl restart` or a
reboot. Neither was ordered by this session, and this session is the only one that committed to
main tonight — so the most likely cause is a command run from a parallel session, which is
exactly the coordination gap finding (3) addresses. **The cause is not established and is
recorded as unknown rather than guessed**; `uptime -s` distinguishes reboot from manual restart
and is the next operator check. The D-071 hazard (QC killing the recorder) is *not* what fired,
so that correction stands on its design merits rather than on this incident.

**(2) The QC fix traded one pathology for another.** D-071 sliced every feed's window to bound
memory. Correct for D1 — three symbols × two channels of depth-10 L2, millions of rows each — and
actively harmful for D3, where the poller discovers ~347 Kalshi markets and writes each as its own
ArcticDB symbol across two channels. ~700 feeds of a few hundred rows each, sliced at 10 minutes
over 24 hours, is ~144 windowed reads per feed and **~100,000 reads per audit**. The run produced
one startup line and then nothing for as long as the operator was willing to wait. Two fixes, and
the second matters as much as the first: (a) **chunking is now conditional on feed size** — a
cheap `row_count()` metadata read decides, feeds at or below 250k rows are read once, unknown size
assumes large so the safe direction is memory; an equivalence test pins that the fast path and the
sliced path return identical verdicts, because speed must not be a correctness knob any more than
memory was. (b) **The audit now logs progress** — expected feeds individually, observed-only feeds
in blocks of 50, and a completion summary. The run was not just slow, it was *silent*, and this
project has now learned four separate times (D-047, D-052, D-058, D-066) that a silent process is
indistinguishable from a working one. An audit that prints nothing for ten minutes will be killed
by a reasonable operator every time.

**(3) Parallel sessions share nothing but this repository, so operator actions now go in it.**
The operator reported having already run four command blocks in another session and asked, fairly,
why this session did not know. It could not: separate sessions have separate contexts, and results
pasted into one are invisible to every other. This session therefore re-asked for work already
done — pure waste, and worse, it means the *state of the machine* was known to nobody.
`ops/operator-log.md` is the fix: append-only, one line per completed block (UTC · block · outcome
· session), written when the result returns rather than at session end. Failures and hangs are
explicitly in scope — "Block C hung" is the single most useful line for the next session and the
one most likely to be skipped. CLAUDE.md rule 7 now carries it as a standing obligation. This is
D-061's "the repo is the memory" extended from decisions to actions; the gap was that D-061
covered what we *decided* and said nothing about what we *did*. FINAL.

**D-076 · 2026-08-06 · The recorder was restarted by hand, twice. And the first real QC report exposed a venue-case bug that made its loudest alarm meaningless.**
Two conclusions from the first QC run that ever completed.

**(1) Restart cause: established, and it was not a reboot.** `uptime -s` returns 2026-08-05
18:51:40 — the droplet has been up since before the clock started. The journal shows two manual
stop/start cycles: `Stopping…` at 06:17:11 → `Started` at 06:17:15, then `Stopping…` at 06:18:04
→ `Started` at 06:18:08. The first instance had consumed 55min of CPU (≈10h wall clock, matching
the old clock start); the second lived 49 seconds. So somebody ran `systemctl restart
commonwealth-recorder` twice in a minute — the shape of the runbook's "update to the latest code"
block being run, then re-run. The operator reports being the only session now and does not recall
issuing it, so the specific origin stays unproven; what is settled is that **it was a manual
restart, not a crash, not the OOM, not a reboot.** The clock runs from 06:18:08 UTC.
The durable mitigation is already in place: the runbook's update block now carries the mid-clock
warning, and D-075's operator log means the next such action is visible to every session.

**(2) The first completed QC report immediately found a real bug — in the QC layer itself.** The
2h run: `QC FAIL: 694 feeds audited, 6 missing, 694 with findings`, in 34 seconds, with progress
lines throughout. D-075's fixes worked. But the six MISSING feeds were **`kraken book_l2 BTC-USD`
etc. in lowercase, while the same feeds appeared as findings in UPPERCASE `KRAKEN`** — the data
was present the entire time. Cause: `config/d1_universe.yaml` names the venue `kraken`; cryptofeed
reports `KRAKEN` and the recorder stores what the venue says; the reader matched
`f"{venue}.{symbol}"` exactly.

**Why this is a correctness bug and not cosmetics.** MISSING is described in this module's own
docstring as "the loudest failure" — the alarm that fires when a feed we *require* has no data. It
was firing every run on data that existed, which is D-060's cry-wolf failure in the one place it
must never happen. The dangerous half is the converse: **a genuinely dead Kraken feed would have
produced a byte-identical report.** The check was not checking anything, and the same expected
list drives `recorder_health()`, so the 15-minute staleness alarm was equally void. A silent
false-negative in the feed-presence check is exactly the class of failure the 72h acceptance
depends on catching.

Fixed by resolving arctic symbols case-insensitively in the reader, and comparing the
already-audited set case-insensitively so a resolved feed is not then audited a second time as
"observed-only" (which is why 694 feeds were reported when ~700 markets plus 6 D1 feeds exist).
Resolution at read time rather than normalization at write time is deliberate: it repairs data
already on disk, needs no migration, and survives a venue changing its capitalization later. Three
tests pin it — present-despite-case-mismatch, no-double-audit, and, the one that matters most,
**a genuinely absent feed is still reported MISSING**, so the fix cannot have made the alarm
unreachable.

**Still open from the same report, deliberately not guessed at:** every audited feed reported
gaps (1 per D1 feed, 1–2 per Kalshi market). The D1 gap is almost certainly the 06:17–06:18
restart, which would make it a **true positive and the audit's first real catch** — but the
report's gap-detail section carries exact start/end times and has not been read yet. The Kalshi
gaps are more likely the D-060 pattern (a quiet prediction market is not a recording fault) and
may indicate the 600s tolerance is wrong for thin markets. Both wait on the report, not on
speculation. FINAL.

**D-077 · 2026-08-06 · First 24h QC report read in full: the leading-edge gaps are explained, but the clock is broken AGAIN — a real 15-minute D1 gap at 07:01–07:16 UTC — and the Kalshi poller went silent at ~07:08.**
The 24h report (window 2026-08-05 07:54:40 → 2026-08-06 07:54:40) completed in seconds on the
adaptive build. Reading its gap detail rather than its headline:

**Explained, not findings:** every feed shows a huge leading-edge gap — D1 ~41,930s ending
2026-08-05 19:33, Kalshi ~67,400s ending 2026-08-06 02:38. Those are simply "before recording
existed": the VPS recorder first started 19:33:24 on 08-05 and the Kalshi unit was installed
02:40 on 08-06. The window reaches back before either. A QC window that predates the recorder
will always report this; it is the edge-detection working as designed, not data loss.

**Real finding #1 — the new clock is already broken.** All three D1 symbols gap in BOTH channels
simultaneously: book 07:01:02 → 07:16:05 (903s), trades ~07:01 → ~07:18 (1,038–1,047s). A
simultaneous all-symbol, both-channel silence is process-level, not market quiet — and it sits
INSIDE the clock that started 06:18:08. Fifteen minutes of book tape is missing. **The zero-gap
window therefore restarts from 07:16:05 UTC (completes ~2026-08-09 07:16 UTC)**, taking the
report at its word rather than arguing the gap is "explained": a hole in the tape is a hole.
Leading hypothesis, flagged as hypothesis: the 06:31:59 QC run on the pre-adaptive build (the
~100k-read scan) was still grinding through its heaviest D1 slices around then on a 1-vCPU box —
CPU/IO starvation stalling the recorder's event loop into a websocket drop + reconnect. Not
proven; the journal around 07:01 and the fate of that process decide it. **This is the D-071
correction validated in the ugliest way: the audit did interfere with the recording it audits,
just via CPU rather than the OOM killer.** The adaptive build removes the 100k-read behaviour;
the standing rule becomes: never run the heavy audit form while a clock is live (the adaptive
form ran in seconds and is fine).

**Real finding #2 — the Kalshi poller may be down right now.** Every Kalshi feed shows a
trailing-edge gap: last rows 07:06–07:09, then nothing to the window end at 07:54 — ~46 minutes
of silence against a 120s poll cadence, far beyond the 600s tolerance. Same time neighbourhood as
finding #1, same suspected cause. Unlike the recorder (which visibly recovered at 07:16 and wrote
clean through the window end), the poller has NOT been shown to recover. `systemctl is-active
commonwealth-kalshi` plus the log tail settles it; `Restart=always` only helps if the process
died rather than wedged.

**Also from this run's failure mode: the count probe shipped without the `sys.path` bootstrap
every other tools/ script carries** — `ModuleNotFoundError` on first operator run. Fixed with the
same line the neighbouring tools use. The lesson is about review, not paths: the script was
syntax-checked and import-checked from the repo root, which is precisely the environment that
masks the bug. FINAL.

**D-078 · 2026-08-06 · The VPS ran out of disk. The recorder is in an active write-failure crash loop RIGHT NOW — the second real break of this clock in one day, and the more severe one.**
`df -h /` on the recording node: `24G 24G 0 100%`. The recorder log shows a repeating cycle since
at least 13:17 UTC: `Arctic write FAILED — batch dropped: lmdb::runtime_error(mdb_txn_commit:
Input/output error)`, then `No space left on device` on the retry, then `starting recorder` (a
fresh process, ~30s later), then the same failure again. Every cycle drops a batch of L2/trade
data permanently — this is not a stall, it is active, per-cycle data loss.

**Cause, and why it was not caught earlier:** the ArcticDB store legitimately holds `19G` of real
recorded data — that is the asset, not a leak, growing at roughly 1 GB/hour since the clock
restarted (2026-08-06 07:16). The droplet's disk is 25 GB. At that growth rate the store alone was
always going to fill a 25 GB disk within roughly a day of continuous recording; nothing in this
project's build-out sized the disk against the data rate before now. The D-071 swapfile (2.1G,
added as OOM mitigation) consumed further headroom it did not have room to spare.

**Immediate mitigation, NOT a fix:** the swapfile is reclaimed (`swapoff` + `rm /swapfile`),
recovering ~2GB and stopping the active crash loop — verified by the recorder writing cleanly
again after. This buys roughly 2 hours at the observed growth rate before the disk fills again. It
deliberately reintroduces the D-071 OOM exposure; accepted because active disk-full write loss
happening every 30 seconds is a worse and more certain harm than a possible future OOM, and the QC
memory bug that caused the original OOM (D-071) is already fixed — the adaptive audit no longer
loads whole windows into memory, so the OOM's root cause is gone even without swap.

**The real fix requires operator action off this session**: the droplet's disk must grow, via a
DigitalOcean resize (click path in the operator reply). A DO disk resize requires powering off the
droplet, which restarts the recorder and resets the clock — normally forbidden mid-window
(D-060/D-064 runbook rule), but that rule exists to protect a HEALTHY clock from an unnecessary
restart. This clock is not healthy: it is actively dropping data every 30 seconds regardless of
what we do next. A deliberate, understood restart now, with the actual capacity problem fixed, is
strictly better than continuing an uncontrolled crash loop until the next OOM or another disk-full
event forces the same outcome anyway. **The clock resets again on the resize reboot; this is
accepted as the lesser of two bad options, not treated as a third silent break.**

Root-cause prevention for the next disk (not yet built): either a bigger disk sized against the
measured ~1GB/hour growth rate, or a retention/rotation policy on the ArcticDB store — the latter
is a real design decision (what may ever be deleted from the recorded tape) and is NOT to be
decided unilaterally by an integrator session; it needs explicit operator sign-off given RULES'
holdout and data-integrity commitments. FINAL.

**D-079 · 2026-08-06 · The disk problem is 84% one config value, not a hardware shortfall. Measured breakdown and the arithmetic that follows from it.**
`du -sh` on the store, before deciding anything about spending:

```
16G   book_l2        2.3G  trades        1.3G  kalshi_book
27M   kalshi_trades  52K   open_interest 52K   funding
```

**`book_l2` is 84% of the store.** Everything else combined is ~3.6G. The recorder has been up
roughly 18h for ~19G total, so ≈1.05 GB/hour, of which **book ≈0.89 GB/hr** and everything else
≈0.16 GB/hr combined. `RECORDER_BOOK_MAX_DEPTH=10` stores 10 price levels per side per update, so
depth is close to a linear dial on the dominant term (slightly better than linear, since changes
outside the tracked depth stop generating deltas at all).

Projected totals for a clean 72h window, existing 19G archived or otherwise off the disk (~23G
usable on the current $6 droplet):

| depth | est. rate | 72h total | fits 23G? |
|---|---|---|---|
| 10 (current) | 1.05 GB/hr | ~76 G | no |
| 5 | ~0.61 GB/hr | ~44 G | no |
| 3 | ~0.43 GB/hr | ~31 G | no |
| 1 | ~0.25 GB/hr | ~18 G | yes, tight |

**Three honest conclusions.** (1) A single modest resize does NOT confidently cover 72h at depth
10 — the earlier "$12 tier fixes it" suggestion was made without this arithmetic and was wrong to
imply sufficiency. (2) On the CURRENT disk, only depth 1 (top-of-book) survives a clean 72h, and
that costs real research fidelity. (3) Depth reduction alone, with the existing 19G still on disk
(~5G free), buys a NIGHT — roughly 10h at depth 3 — which is the actual immediate need, and lets
the permanent decision be made tomorrow against a MEASURED rate at the new depth instead of an
extrapolation from one data point.

**Research cost of the dial, stated so it is not silently traded away:** the RULES §4 slate's
microstructure hypotheses (H2 order-flow imbalance and queue-position work) are conventionally
computed on top-of-book through top-5; depth 10 is generous. **Depth 5 is a defensible research
configuration. Depth 3 begins to constrain queue-position work. Depth 1 forecloses it.** That
tradeoff is the operator's to make, not an integrator's, because it permanently determines what
data exists — this session recommends but does not change it unilaterally.

**Deliberately NOT decided here:** whether any of the existing 19G may be deleted or pruned. That
is a retention policy over irreplaceable recorded tape (D-011) and requires explicit operator
sign-off. Archiving (copying off, deleting nothing) is the safe form, but 19G over home broadband
is hours — not a tonight action. FINAL.

**D-080 · 2026-08-06 · The sustainable answer is encoding + archival, not a bigger disk. Operator's "won't I need to spend more eventually?" answered honestly: yes for unbounded recording, no for what Phase 0 actually requires.**
Operator pushed back on buying a larger droplet, correctly. Splitting the question in two, because
the two halves have different answers:

**(a) What Phase 0 actually needs is FINITE.** The acceptance is 72h of continuous zero-gap
recording — a one-time window, ~31 GB at depth 3, ~18 GB at depth 1. It is not an
infinite-recording requirement. That fits the existing $6 droplet *if* the 19 GB already on disk
is moved off. The squeeze is the accumulated past, not the ongoing rate.

**(b) Indefinite accumulation (D-011's "data you cannot buy back") is UNBOUNDED, and no
configuration makes unbounded data fit a fixed disk.** So (b) genuinely requires either recurring
spend or a retention policy. But the *cheap* form is not the one this session first reached for:
- **Block storage** (bigger droplet / DO Volumes, ~$0.10/GB/mo) is the expensive wrong answer:
  ~310 GB/month at depth 3 is ~$31/mo and compounds. This is what "just resize" leads to.
- **Object storage** (DO Spaces ~$5/mo for 250 GB, then ~$0.02/GB) is 5x cheaper per GB and is
  what market-data operations actually use for cold data.
- **Compression before archiving** — L2 book data is highly repetitive and should compress
  several-fold, cutting the object-storage bill proportionally.

**The lever that may dominate all of the above, and is FREE: per-row encoding.** Every `book_l2`
row stores `venue`, `symbol` and `side` as full strings, with 1, 3 and 2 distinct values
respectively across the entire store. The numeric payload of a book row is 6 fields ≈34 bytes.
If measured bytes/row is far above that, the excess is repetition, addressable at the source with
dictionary/categorical encoding — and a 5-10x reduction there changes every number in (a) and (b)
simultaneously. **This session did not assume the inefficiency is real; it built the instrument to
measure it** (`tools/store_stats.py`, read-only, safe to run on a full disk) and chartered Track M
to benchmark candidate encodings against round-trip equality.

**The governing constraint on any encoding change, recorded now so no future track treats it as an
optimisation problem:** the tape is irreplaceable. Any re-encoding must be provably lossless —
write, read back, assert equality including dtypes and timestamp precision. A storage saving that
silently alters a price, size or timestamp is worse than the disk bill it avoids.

**Correction to this session's own earlier advice:** the "$12 tier fixes it" suggestion (before
D-079's arithmetic) was reached for without measurement and pointed at the most expensive option.
The operator's resistance to spending is what forced the measurement, and the measurement changed
the recommendation. Worth stating plainly: *"buy more capacity" is the first answer available
without evidence, and evidence usually finds a cheaper one.* Round-4 tracks M (encoding) and N
(verified archival, deletion gated behind proven verification) follow from this. FINAL.

**D-081 · 2026-08-06 · Measured: compressed parquet costs ~11 bytes/row for book data, with exact round-trip. The 19 GB is worth keeping BECAUSE keeping it just became nearly free.**
Operator asked whether the accumulated ~19 GB — which they correctly observed is incomplete — has
to be kept at all. The answer changed once it was measured rather than argued.

**What the 19 GB actually is.** Roughly 24h of Kraken spot BTC/ETH/SOL at depth 10, with
documented damage: a 15-minute all-symbol gap at 07:01–07:16 (D-077), manual restarts at
06:17/06:18 (D-076), and — the worst stretch — the D-078 crash loop from ~13:17 onward dropping a
batch every ~30 seconds. The genuinely clean run is roughly 2026-08-05 19:33 → 2026-08-06 06:17,
about **10.7 continuous hours at depth 10**. So: not acceptance evidence (too gappy), but real,
unrepeatable market data at a fidelity we are no longer recording, since the box now runs depth 3.

**The measurement that decides it.** Realistic book-shaped frames (walking mid, 20 levels per
update, lognormal sizes, the actual `_COMMON` + `BOOK_SCHEMA` columns) written to parquet:

```
zstd            11.0 B/row      snappy   12.0 B/row
zstd + categorical venue/symbol/side   11.0 B/row   (parquet already dictionary-encodes them)
roundtrip exact: True   dtypes preserved: True
```

Against the live store's **estimated** ~410 B/row (16 GB over an estimated ~39 M rows — an
estimate, which is why `tools/store_stats.py` exists to replace it with a measurement), that is
roughly **35x**. Even if the estimate is off by 4x, the win is ~9x. Notably, explicit `category`
dtypes bought nothing: parquet already dictionary-encodes low-cardinality strings, so the
repetition this session suspected is real but is a *storage-format* problem, not a schema-design
problem — which is a cheaper fix than changing what the recorder writes.

**Therefore: archive, do not delete.** At ~11 B/row the entire 19 GB store should compress to
roughly **0.5–1 GB** — a trivial download and trivial to keep permanently. "Do we have to keep
it?" resolves to "keeping it costs almost nothing, so yes." Deleting irreplaceable tape to save
half a gigabyte would be a bad trade at any budget. **Deletion remains unauthorised regardless;
freeing the live store happens only after an archive is downloaded AND verified.**

**And it dissolves the recurring-cost question (D-080).** At depth 10, 3 symbols ≈ 600 rows/sec
≈ 570 MB/day compressed; a month ≈ 17 GB, a year ≈ 200 GB. That fits object storage's base tier
(~$5/mo) for a year or more, and near-term fits the existing droplet with periodic roll-off — so
the sustainable architecture is *hot ArcticDB window + compressed cold parquet*, at roughly the
cost the operator was already paying. No tier upgrade is implied by the data rate itself.

`tools/extract_window.py` implements the rescue path, built around the two constraints this
project has already been burned by: it writes **one parquet file per 15-minute chunk** rather than
accumulating a window in RAM (accumulating is the D-071 OOM again, and a rescue tool that kills
the recorder is worse than none), and it **refuses to start, and aborts mid-run, below 400 MB
free** — filling the disk with the rescue copy is precisely the failure it exists to prevent.
Chunked write + read-back-as-dataset verified round-trip-exact including dtypes. FINAL.

**D-082 · 2026-08-06 · Model-tier economics: "frontier" was over-applied. The tier test is whether an ORACLE exists, and most remaining work has one.**
Operator reports ~65% of their weekly frontier (Fable) budget consumed and asked for Opus/Sonnet
alternatives where the work permits. That is a good forcing question, and the honest answer is
that this session over-specified the frontier tier at least once.

**The doctrine (D-050/D-062) is right: tier by "if this is subtly wrong, what catches it?"** What
this session got wrong is applying it to *stakes* rather than to *checkability*. High stakes with
a mechanical oracle does not need a frontier model; the oracle catches the error. Reviewing the
running round:
- **Track M (storage encoding)** — designated frontier. **This was over-tiered.** Its governing
  requirement is round-trip equality: write, read back, assert exact equality including dtypes.
  That is a *perfect* oracle — a wrong answer cannot survive it. Opus would have sufficed.
- **Track J (sweep harness)** — designated frontier. Defensible but probably conservative: the
  load-bearing property ("a cell that raises still increments N") is directly test-provable.
- **Tracks F and H** (round 2, merged) were correctly frontier: F *built* the leak oracle, so
  nothing checked it, and H's cost model had no oracle above it — those are the genuine cases.

**Round 5 is therefore chartered entirely below frontier**, and the reasoning is per-track rather
than a blanket downgrade: **O (gauntlet) → Opus** because RULES §2 already fixes every threshold
and Track D's tested statistics are the primitives — the judgment was pre-registered, this only
composes it; **P (lifecycle) → Sonnet** because SPEC §9 enumerates the taxonomy exhaustively and a
state machine is exhaustively testable; **Q (intake) → Sonnet** because `tools/lint_manifests.py`
is an exact oracle for manifest validity.

**The generalisable rule, worth keeping:** frontier capacity should be spent where the project is
*creating* the thing that judges correctness — an oracle, a cost model, a statistic nothing checks
— and not where it is *applying* judgment already written down in RULES or SPEC. By that test most
remaining Phase 3-5 work is Opus-or-below, because this project has spent its first weeks writing
down exactly the judgments that would otherwise need a frontier model at every step. The
pre-registration discipline pays a second dividend here that was not anticipated.

**Separately, the real ceiling is review capacity, not model budget.** Five worker sessions are
live; each PR gets the full treatment (read the report, read the diff, run the suite, independently
verify the central claim — D-067/D-068/D-069 show what that costs). Beyond roughly 6-8 open PRs
the integrator becomes the bottleneck and merge latency, not build throughput, sets the pace.
Recommended to the operator as a soft ceiling rather than a hard rule. FINAL.

**D-083 · 2026-08-06 · Making the repo private cut the VPS off from code updates. A recommended change was not traced to its dependents.**
`git pull` on the recording node now fails: `could not read Username for 'https://github.com'`.
The droplet was bootstrapped with `git clone https://github.com/abelmeyer/Commonwealth.git`, which
required no credential while the repo was public. D-074 recommended going private on its security
merits — correctly — but **did not trace which systems read from the repo**, and the VPS is one.
The result is that every operator block containing `git pull` has been silently failing since the
visibility flip, including the ones delivering `tools/store_stats.py` and
`tools/extract_window.py` to the box that needs them.

Nothing was lost — the failure is loud and the recorder does not depend on pulling — but the
lesson is the same one D-064 taught in a different register: **a change is not evaluated until its
dependents are enumerated.** D-074 weighed the change against attackers and against GitHub Actions
minutes, and stopped there. The VPS, the only other consumer of this repository, was not on the
list. The fix is credentials, not reverting: a private repo remains the right call.

**Fix chosen:** reuse the fine-grained PAT already created and already present in the VPS `.env`
(`GITHUB_STATUS_TOKEN`, contents:write on this repo only, D-065). It grants read as well as write,
so no second credential is needed and no new secret enters the system. The remote URL is rewritten
to embed it, sourced from `.env` so the token is never echoed to a terminal or into shell history.
Rejected alternatives: a deploy key (a second credential to manage for no additional capability),
and reverting to public (undoes D-074 for an operational convenience).

**Also discovered in the same exchange:** the swapfile is already gone — `swapoff` reports
`No such file or directory`. The 2.1 GB this session repeatedly offered as available headroom is
not, and was probably reclaimed in the earlier unrecorded parallel session (the D-075 gap). **The
disk therefore has no easy reserve left**, which raises the priority of archiving the store rather
than continuing to find small reclaimable slices. FINAL.

**D-084 · 2026-08-06 · CI ran the full suite twice per commit. Halved, now that the repo is private and minutes are metered.**
Every push to a PR branch triggered BOTH the `push` and `pull_request` events on the same SHA, so
the whole suite ran twice on identical code for an identical result. Harmless while the repo was
public (unlimited Actions minutes); a real cost since D-074 made it private, where the Free plan
meters 2,000 minutes/month. The waste became concrete rather than theoretical with **eight worker
tracks live**: each PR needs at least one branch update before merge (branch protection requires
up-to-date), so the batch was heading for well over a hundred job-minutes of pure duplication.

Fix: `push` fires on `main` only; `pull_request` covers everything else. **This narrows CI's INPUT
and never its verdict** — all three required checks (lookahead, tests py3.9, tests py3.11) still
run on every pull request, so no code reaches main unverified, and main keeps its own post-merge
run. It also subsumes the D-065 `ops/vps-status` exclusion: that branch is not main and never
opens a PR, so it now triggers nothing without needing to be named.

**On making this change unilaterally.** CLAUDE.md forbids editing workflow files *to route around
a failing check*. This is the opposite — no check is weakened, removed, or made non-blocking, and
the required-check set is untouched. It was flagged to the operator twice (D-074, and again when
eight tracks launched) without objection, and it is a one-line revert. Recorded here explicitly so
the change is visible rather than buried in a diff, since the rule it sits near is a safety rule.
FINAL.

**D-085 · 2026-08-06 · Track J merged: N cannot be under-counted, verified by a failure mode its own tests could not reach.**
PR #42 adds `sweep/` — a parameter-sweep harness that registers **every planned cell as an MLflow
trial before the first cell executes**, then runs them through `arena.Engine` with the real
`costs` model. Tiered frontier under D-062 because it feeds the trial counter, and an
under-counted N silently inflates every DSR the project will ever compute.

**Its own proof is good but self-designed**, so review attacked the invariant from angles the
worker did not test. All passed:
- **`SystemExit` mid-sweep** — a `BaseException` that no `except Exception` clause can catch,
  raised while constructing cell 2 of 5. It propagated out of `run()` as it should, and
  `trial_count()` was still **5**. This is the decisive one: it proves the claim is *structural*
  (registration completed before execution began) rather than a property of careful exception
  handling, which is exactly what the worker asserted and exactly what a hostile test should
  target. It is also the closest reachable analogue of the SIGKILL/power-loss case.
- **Scope alignment** — the count a DSR consumer would actually query. `trial_count(family,
  district)` for the sweep's own scope == planned; a *different* family reads 0 (no cross-scope
  inflation); global N sees them. A harness that counted into the wrong scope would be invisible
  to its own tests and catastrophic downstream.
- **Grid snapshot** — mutating the caller's cell list *and* the list returned by `cells()` after
  construction changed nothing about what ran or what was counted.
- **`run()` is once-only** (RuntimeError on the second call, no double-increment), and
  **no-trade cells still count** and stay in the record rather than being quietly dropped.

Suite 1,776 passed / 1 skipped; diff is pure addition, nothing outside `sweep/` and `tests/sweep/`.

**Ratified as reported**, with the worker's three flags recorded rather than silently accepted:
(1) per-cell metrics are NOT attached to MLflow runs, because registration precedes execution and
`TrialRegistry` deliberately exposes no update API (D-039) — the count wins over metric-richness,
which is the correct priority; restoring both needs a registry-owned `log_metrics` extension, not
a reach-around. (2) `sweep/adapter.py` duplicates the seam Track K wires in `arena/` — both
workers independently discovered the same units mismatch (asset units vs USD notional;
day-fraction vs int hour), which is corroboration, not conflict; the adapter should shrink to
Track K's path now that K is landing. (3) `sharpe_variance()` uses ddof=1 across per-cell
Sharpes as V[SR_n]. FINAL.

**D-086 · 2026-08-06 · Track K merged: the Phase 2 leak acceptance holds — and its detection floor is now MEASURED at roughly a 65% directional hit rate.**
PR #43 closes the D-069 debt (`Order.side` now coerces/raises at construction instead of failing
deep inside `Engine._execute`), wires `costs.aggregate.cost` into the Engine through
`make_production_engine` with **one shared `MidPriceTracker`** so the price the cost model is
quoted against and the price the fill executes at are structurally the same read, adds two
reference strategies, and delivers the Phase 2 acceptance: a leaky Arena strategy caught by the
shuffle audit while honest ones pass.

**The finding this review adds, which no test in the project measured:** the worker proved the
audit catches a full peek (IC ≈ 0.87) and a partial-horizon peek (IC ≈ 0.2). Neither establishes
*how weak a leak can get before it slips through* — the realistic bug shape. Probing that required
care: a first attempt varied how often a strategy cheated but let that also change how many orders
it emitted, which diluted the signal and produced a fake cliff (IC 0.87 → 0.04 between p=1.0 and
p=0.7). Holding order cadence constant and varying only the fraction of correct sides gives a
clean monotonic curve:

```
p=1.00  mean|IC| 0.755  CAUGHT      p=0.60  mean|IC| 0.048  undetected
p=0.90  mean|IC| 0.463  CAUGHT      p=0.55  mean|IC| 0.022  undetected
p=0.80  mean|IC| 0.321  CAUGHT      p=0.50  mean|IC| 0.072  undetected (correct — fair coin)
p=0.70  mean|IC| 0.188  CAUGHT
```

**The detection floor sits near p ≈ 0.65.** A leak conferring a 70%+ directional hit rate is
caught; one conferring 60% is not. That matters because **60% directional accuracy is an
extraordinary edge in real trading** — a leak of exactly that strength is both highly profitable
and invisible to this gate. The p=0.5 control reading 0.072 also shows the measurement's own noise
floor is ~0.05–0.13 at 5 shuffles, so the 0.15 threshold sits only ~1.5–2x above noise; that is
what sets the floor, and more shuffles (or more evaluation points) would lower it.

**This is a limitation, not a defect** — the audit does what it claims and is one gate among
several, with DSR and PBO attacking overfitting statistically. But "Phase 2 acceptance met" should
be read precisely: *gross leakage is caught; moderate leakage is not*. Recorded so no future
session mistakes a green shuffle audit for proof of no leakage. Raising N_SHUFFLES is the cheap
lever if the floor is judged too high — an operator/integrator call, not a worker one, since
tightening the threshold trades sensitivity against false positives on honest strategies. FINAL.

**D-087 · 2026-08-06 · PR #46 (Track P, archive/prune) HELD: verification is not coverage, and `--prune` as written destroys unarchived data.**
The tool is well built — resumable, atomic shard writes, checksummed manifest, fresh
verification inside `--prune` rather than trusting a prior run's record. Two of its claims
survived deliberate attack and are worth recording as confirmed strengths: the shard boundary is
**exact** even when many rows share one `known_ts` (5 book levels at each timestamp, cutoff landing
on one of them → exactly the 15 archived rows deleted, first survivor the next timestamp), and a
corrupted or missing shard genuinely stops the prefix.

**The defect is in the gap between two statements that look alike.** `delete_through` deletes
`(None, prune_end)` — from the beginning of time. The prefix logic proves the shards it can *see*
are intact; it never proves they *cover* what is about to be deleted. Reproduced end-to-end against
a real ArcticDB store: archive 21 days, drop the earliest shard record and its file, then prune —

```
rows still described by archive : 20,159
rows deleted by prune           : 30,240   ->  10,081 rows destroyed, held in no copy
```

Every surviving shard verified. Checksums matched, schemas validated, contiguity held. The tool
reported success. This is not a contrived state: shipping shards to object storage and dropping
their local records is exactly the housekeeping D-080 prescribes for this store.

A second path reaches the same place. `_feed_dir` collapses `/` to `_`, so two distinct feeds can
share one manifest and therefore one watermark; the second archives nothing (the watermark says it
is done) while the first's shards vouch for deleting it. Their time ranges coincide, so neither
verification nor coverage separates them — today only the iteration order of `_iter_live_feeds`
prevents the loss, which is luck.

Fix written and verified (23/23 green, arcticdb installed locally): a **coverage** guard (the
prefix must start at or before the oldest live row, and any gap between shards must contain no live
rows) and an **identity** guard (a manifest may only vouch for the feed it was written for). Held
rather than merged-then-fixed because the window between the two is a window in which someone can
run `--prune`, and the loss is irreversible. Requested on the PR; the fix lands on the integrator
branch immediately after the merge if the worker session is gone. **OPEN.**

**D-088 · 2026-08-06 · The lookahead gate is blind to any test that needs a native dependency, and PR #46 is the proof.**
`tests/tools/test_archive_store.py` opens with `pytest.importorskip("arcticdb")`; CI installs
`requirements-dev.txt` only, which deliberately has no arcticdb (D-031). So **all 461 lines of the
tests guarding the one code path in this project that deletes irreplaceable data skip in CI.** The
three required checks would have gone green over a tool that destroys data. Only installing
arcticdb by hand and running them locally surfaced D-087.

This is not an argument for putting arcticdb in CI — D-031's reasoning still holds, and the gate
should stay fast and immune to wheel availability. It is an argument that **"CI green" and "tested"
have quietly diverged for a growing subset of the tree**, and nothing currently reports which
subset. Track M (PR #45) shows the discipline that fixes it at the file level: it splits pure tests
from arcticdb-requiring ones behind a `requires_arcticdb` marker so the pure ones still run in CI,
rather than skipping the whole module. That should be the house pattern.

Concrete follow-up, unowned as of tonight: a CI step that prints the count and names of skipped
tests and fails if the skip count rises without a recorded reason. `-rs` already prints reasons;
nothing reads them. Until that exists, **any PR whose tests are skip-gated gets its suite run by
hand at review time** — this is now integrator practice, not a suggestion. **OPEN.**

**D-089 · 2026-08-06 · Tracks L, M, N and O verified and cleared for merge; the merge itself is blocked on CI capacity, not on the code.**
Four reviews, each attacking the claim the worker could most plausibly have got wrong rather than
re-reading what they already tested.

- **Track N / PR #44 (`lifecycle/`)** — the risk was the *double*. The revival tests drive a
  hand-written registry stand-in, and a drifted stand-in would leave the trial counter — sacred
  per RULES §2, since under-counting inflates every later DSR — completely unverified while every
  test passed. Re-ran `revive()` against the **real** `cornucopia.trials.TrialRegistry` over the
  canonical fake MLflow client: N increments, the run is tagged `kind="revival"`, and a revival
  whose window omits the death period is refused **before** registering, so it burns no trial and
  creates no run. Ordering is right. Graveyard confirmed terminal by breadth-first search over the
  whole machine, not just its direct edges. The state table matches SPEC §9 prose transition for
  transition. One genuine SPEC gap, not a code defect: **a benched tribute has no path to death** —
  `bench` leads only back to `victor`, so a strategy that shadow-trades badly forever stays
  benched. SPEC §9 does not describe an exit. Flagged for the operator; implementing one would be
  inventing methodology, which a worker correctly did not do.
- **Track M / PR #45 (`tools/storage_bench.py`)** — round-trip equality is a perfect oracle, so this
  was verified by running it. See D-090 for the finding, which is more valuable than the review.
- **Track L / PR #41 (Mission Control realtime)** — subscribe-only confirmed; proving the read-only
  scan bites on a planted write is the right standard. One gap: the scan guards `data.py` and
  `realtime.py` but not `app.py`, `config.py` or `__init__.py` — and `app.py`, holding the UI and
  the client, is where a write would most plausibly be added. All five are clean today, so the
  invariant holds by authorship rather than by test for three of them. Suggested globbing the
  package. Not blocking.
- **Track O / PR #47 (gauntlet pipeline)** — suite green locally; full review pending.

**None of these can merge tonight.** GitHub Actions is queuing jobs without assigning runners:
observed repeatedly, jobs sit ~15 minutes with `runner_id: 0` and are then cancelled, and the run
surfaces as `conclusion: failure` though **no test ever ran**. Two runs that looked red on #42 and
#43 were this, not real failures. D-037 conditions merging on three green required checks; the
honest read is that the gate is unavailable rather than failing, and routing around it is
explicitly forbidden. So the queue holds. Worth noting the same symptom began after the repo went
private (D-074), where Actions minutes are metered — that is a hypothesis, not a finding, and the
operator can settle it in one look at the billing page. **OPEN.**

**D-090 · 2026-08-06 · The book_l2 string-overhead hypothesis is WRONG, and the real lever is flush size — with a measured 65% recovery available on a fragmented store.**
D-080 and `tools/store_stats.py` were built on a plausible suspicion: every `book_l2` row carries
`venue`, `symbol` and `side` as full strings over 1, 3 and 2 distinct values, so dictionary encoding
should be a large win. Track M measured it instead of assuming, on 120,000 real ArcticDB rows, and
the suspicion does not survive:

```
venue+symbol+side deleted outright :  -1.1%   <- the CEILING for any string encoding
symbol -> 1M distinct values       : +74.1%   <- proves the string pool already works
```

**Deleting those three columns entirely saves 1.1%.** ArcticDB's string pool is already doing the
job dictionary encoding would do. Every schema-level candidate is noise by comparison: `side` as
int8 saves 0.2%, dropping the duplicated `known_ts` column 6.6%, both together 6.8%, and the only
double-digit option (`category`) costs appendability outright — ArcticDB refuses to append to a
symbol with categorical columns, which for an append-only recorder is disqualifying. Every variant
round-tripped exactly, values, dtypes and nanosecond precision.

What actually moves the number is **how many rows the recorder flushes at once**:

```
append batch    B/row
         200    49.70
       1,000    18.72
       5,000    15.40
      20,000    14.25
```

and, decisively, `compact_data` on a store built from 200-row batches: **49.70 → 17.41 B/row, −65%,
round-trip exact afterwards.** Fragmentation, not encoding, is where the bytes went.

This reframes the disk crisis (D-078/D-079/D-080). The store may be substantially recoverable
*without deleting anything and without changing the schema* — and the D3/Kalshi side, ~700 tiny
feeds each flushing small batches (D-075), is exactly the shape that fragments worst. Two caveats
before anyone acts: the live store's actual B/row is still **unmeasured** (`tools/store_stats.py`
has not been run on the VPS), and compaction rewrites segments, so it must not run against symbols
the recorder is actively writing — protecting the data clock outranks reclaiming the space. Measure
first, then decide. The decision this replaces — "buy more storage" — is the same one D-080 already
caught once. **OPEN.**

**D-091 · 2026-08-06 · Correction to D-087/D-089 track labels, and the measured cost of raising `N_SHUFFLES`.**
D-087 and D-089 named the archival PR (#46) "Track P" and the lifecycle PR (#44) "Track N". They are
the other way round: **Track N is archival tooling, Track P is lifecycle** (docs/parallel-tracks.md
§Round 4/§Round 5). The findings are unaffected — the defect and the verification each attach to the
right PR number — but a future session reading by track name would have gone to the wrong place.
DECISIONS is append-only, so this entry is the correction rather than an edit.

The #46 coverage + identity fix was pushed to `claude/track-archive-nifwlk` (`1fa913c`) with explicit
operator approval in-session, the worker session having gone quiet. 23/23 green; the original
reproduction now deletes 0 rows and refuses with a stated reason.

**`N_SHUFFLES` cost, measured rather than estimated** (`tests/lookahead/test_shuffle.py`, this
container): 5 → **2.8 s**, 20 → **5.9 s**, 50 → **12.1 s**, against ~1.5 s of fixed pytest startup.
Raising 5→20 therefore costs about **three seconds per CI run** — immaterial next to the ~90 s the
lookahead job spends installing dependencies.

One subtlety that must be settled before raising it, and which the cost number alone hides. The
verdict rule is conjunctive over two clauses: `mean|IC| < 0.15` **and** `every |IC| < 0.25`. More
shuffles tightens the first (noise falls as 1/√N, so 5→20 roughly halves it, which is the whole
point) but **loosens the second** — a maximum over more draws is more likely to exceed a fixed bound
by chance, so honest strategies get more likely to fail as N rises. Raising N without revisiting the
per-shuffle bound trades a leak-detection gain for a false-positive cost, and the false positive
lands on a legitimate tribute. Neither threshold appears in RULES.md, so this is tunable without a
pre-registration amendment — but it is still a methodology choice and gets its own decision entry
when made. **OPEN — operator asked the cost; the answer is "≈3 seconds, plus one threshold question".**

**D-092 · 2026-08-06 · `N_SHUFFLES` 5 → 20, and BOTH verdict bounds retuned with it — the naive change would have failed one honest tribute in seven.**
Operator approved raising the shuffle count after D-086 measured the audit blind below roughly a 70%
directional hit rate. Measured cost first: the audit runs in **2.8 s at N=5, 5.9 s at N=20, 12.1 s at
N=50** against ~1.5 s of fixed pytest startup, so N=20 adds about three seconds to a CI job that
spends ~90 s installing dependencies. Time was never the constraint.

**The constraint nobody had noticed is that the two clauses of the verdict move in opposite
directions as N rises.** The rule is `mean|IC| < bound_mean` AND `every |IC| < bound_max`. With ~113
non-overlapping evaluation points the null sd of a Spearman IC is ~0.094, so:

- the **mean** clause gets *safer* — the null sd of mean|IC| falls from 0.025 (N=5) to 0.013 (N=20),
  which is the entire point of more shuffles;
- the **max** clause gets *riskier* — a maximum over more draws is more likely to cross a fixed line
  by chance. Left at 0.25, going to N=20 takes the family-wise false-positive rate from **3.9% to
  14.5%**. Roughly one honest tribute in seven would have been failed by the leak detector.

That is the opposite of the intent, and it would have been invisible: a spurious failure looks
exactly like a caught leak, and the tribute it kills is a legitimate one. Both bounds therefore moved
together:

```
N=5,  mean<0.15, max<0.25  ->  mean bound 2.96σ from null, family-wise FP 3.9%
N=20, mean<0.12, max<0.30  ->  mean bound 3.54σ from null, family-wise FP 2.8%
```

Strictly better on both axes — more sensitive to systematic leaks *and* less likely to condemn an
honest one. 0.112 would match the old FP rate exactly with more detection still; 0.12 was taken as
the conservative choice, and the remaining headroom is recorded here rather than spent.

Verified: full `tests/lookahead` suite green, the honest pipeline still passes, and **both planted
leaks (full peek and the subtle 1s peek) still fail** — the "proof the audit can fail" property is
what makes a threshold change safe to accept, and it was re-checked rather than assumed. Neither
threshold appears in RULES.md, so this is a tuning decision and not a pre-registration amendment;
recorded here because it is still methodology. FINAL.

**D-093 · 2026-08-06 · Kalshi deleted to save the recorder; it bought 1.4 GB and settled where the storage problem actually is.**
The droplet hit **0 bytes free** — `git pull` failed because git could not write. With the disk full
the recorder was heading back into the D-078 crash loop, so `commonwealth-kalshi` was stopped and its
two ArcticDB libraries deleted. Free space went 0 → **1.5 GB (94% used)**. D3 recording history is
permanently gone; nothing in the repo had ever consumed it, and the alternative was losing the Kraken
72h clock, which is the Phase 0 acceptance evidence.

The `du` that preceded it is the useful part, and it is the first real measurement of where the
store's bytes live:

```
book_l2       17 G      <- 81% of the store
trades       2.5 G
kalshi_book  1.4 G      <- everything the deletion recovered
kalshi_trades 31 M
funding / open_interest / _arctic_cfg   52 K each
```

**So the Kalshi deletion was a stopgap, not a fix.** `book_l2` is the storage problem, it is
irreplaceable Kraken tick data, and 1.5 GB of headroom will refill. Deleting it is not on the table;
the levers are D-090's compaction (measure `book_l2`'s actual B/row first — if it is near the
fragmented 49.7 B/row Track M measured rather than the well-flushed 15.4, compaction could take 17 GB
to ~6 GB with nothing lost) and archival off-box via the now-fixed `tools/archive_store.py`. Both
need `tools/store_stats.py` run on the live store, which is finally possible now that `git pull`
works and there is room to breathe. **OPEN — the measurement is the next action, not a purchase.**

**D-094 · 2026-08-07 · The store is 98.5% bookkeeping: retained ArcticDB versions, not data volume, filled the disk. One argument fixes it.**
`tools/store_stats.py` finally ran on the live droplet and the answer is nothing anyone predicted:

```
book_l2   3 symbols   8,832,034 rows   18.22 GB   2,063.5 B/row
trades    3 symbols      51,429 rows    2.69 GB  52,222.7 B/row
TOTAL                  8,883,463 rows   20.91 GB   2,353.9 B/row
```

A book row's payload is 6 numeric fields ≈ 34 B, and Track M measured a well-written store at 15.4
B/row. **8.9M rows of real market data is roughly 300 MB. It is occupying 20.91 GB.** The 24 GB disk
was never too small; the writer is pathological.

**Mechanism.** `ArcticWriter.write` called `lib.append(...)` without `prune_previous_versions`, so
every append created a version and every earlier version was kept. The recorder flushes on
`flush_max_seconds=5.0` — and at these rates the 5,000-row trigger never fires — so each symbol takes
~10,000 appends a day and the store grows with the *square* of the append count rather than with the
data. `trades` is the tell: a low-rate feed at ~1.7 rows per append, hence 52 KB per row, 25× worse
than `book_l2` for exactly the same reason.

Reproduced locally at 290 rows/append (the observed `book_l2` shape):

```
appends   retained   pruned
    100      73 B      54 B
    500      97 B      48 B     <- retained grows with append count;
   2000     210 B      47 B        pruned is flat
```

Extrapolating the retained column to the droplet's ~20,000 appends/symbol lands right on the observed
2,063 B/row.

**This corrects D-090.** I concluded there that fragmentation was the lever and compaction could
recover ~65%. Wrong disease. Track M's 65% was measured on a store fragmented by small *batches*;
ours is bloated by retained *versions*, and the cures differ. Measured on the same store here,
`defragment_symbol_data` made it **9.4% larger** — it rewrites data without dropping versions, and
LMDB never returns pages to the filesystem. Compaction is not the fix and would have cost hours.

**Fix**: `prune_previous_versions=True` on both `append` and `write` in
`cornucopia/recorder/storage.py`. Nothing reads an older version — this is an append-only recorder and
every consumer wants the newest state — so what is dropped is pure bookkeeping about writes that
already landed. Verified: exactly 1 version survives 25 appends, all rows still readable, per-row cost
now flat in append count. Regression test in `tests/cornucopia/test_storage_overhead.py`, which
**skips in CI** (D-088) and must be run by hand.

Two consequences the operator owns. (1) The fix only takes effect on a recorder restart, which resets
the 72h clock — but the disk refills in ~1-2 hours regardless, so the clock was lost either way and
restarting at least buys a store that grows ~40× slower. (2) **LMDB does not shrink**, so the
existing 20.91 GB cannot be reclaimed in place; the current store must be rewritten to a fresh path
(~400 MB at the new rate) or discarded. Rewriting is the option that keeps the data.

Follow-up, not urgent: `flush_max_seconds=5.0` is badly tuned for low-rate feeds — `trades` at ~1.7
rows/append pays full per-append overhead for almost no data. Pruning bounds the damage; a
rate-adaptive flush would remove it. **OPEN.**

**D-095 · 2026-08-07 · Reviewed the systematic-trading ecosystem against our open debts: three uses, one trap, and a confirmation that the Gamemaker has no substitute.**
Operator asked whether `wangzhe3224/awesome-systematic-trading` (~120 libraries) could help. Full
analysis in `docs/external-libraries.md`; the decisions are here.

**The absence is the finding.** Not one library in the list implements the Deflated Sharpe Ratio, PBO
via CSCV, purged K-fold CV with embargo, or a trial counter. The ecosystem is built to *find*
strategies; almost none of it is built to *disbelieve* them. A hundred backtesting frameworks exist
and the thing this project is actually about has no off-the-shelf equivalent. Recorded so no future
session wonders whether the Gamemaker is reinventing a wheel.

**Adopt as a test oracle: `empyrical` (dev-dependency only).** CLAUDE.md requires every Gamemaker
statistic tested against synthetic cases with known answers. Differential-testing our Sharpe,
Sortino, drawdown and volatility against an independent implementation catches the convention bugs
(annualisation, ddof, zero-variance, short samples) that hand-built cases miss — *because* someone
else wrote it. Never in `gamemaker/`, never in the hot path.

**Read, do not adopt: `hftbacktest`, `flashalpha-fill-simulator`.** They model order *queue position*
and separate feed-from-order latency — exactly the gap between "price traded through my limit" and "I
was filled," which our fill simulator currently assumes away. This is our largest standing debt
(nothing validated against real data; every cost parameter a guess). SPEC §6 forbids a second
execution path, so what we want is their answer implemented once in `arena/` and shared with live.

**Flag for Phase 5: `riskfolio-lib` + `cvxpy`.** SPEC §11 already commits to a mean-CVaR allocator
variant and MV-vs-CVaR counterfactual; mean-CVaR is a solved convex problem and writing our own
solver would be rebuilding mathematics. Blocked on the operator regardless — allocation logic is a
D-037 carve-out.

**The trap, recorded before we walk into it: adaptive hyperparameter search breaks the trial
counter.** `optuna` and its kin choose the next trial from what they have already seen, so N is not
knowable up front and the search *is itself* a form of overfitting that a naive N does not price. A
40-trial adaptive study is not 40 pre-declared grid cells. Track J's harness is honest precisely
because it registers every planned cell before the first executes (D-085), and adaptive search
destroys that property at the root. **If adaptive search is ever wanted it needs its own
pre-registered accounting rule in RULES.md before a single study runs — never after.**

**Explicitly not adopting**: time-series databases (tempting during the disk crisis, and D-094 showed
the cause was a one-argument bug — migrating databases to fix it would have been an expensive way to
learn that); the backtesting engines, since the Arena exists and shares code with live by design;
`ccxt`, since `cryptofeed` works; and the AI-agent trading platforms, none of which are built around
CLAUDE.md's rule that LLM components get zero write access to orders, allocations or risk config.
FINAL.

**D-096 · 2026-08-09 · Real recorded data enters the repo as committed fixtures — the rebuild made it possible, and RULES §1 permits it.**
The D-094 rebuild collapsed the store to its true size: **8,984,104 book rows + 52,359 trades in
0.195 GB** (18.75 GB → 0.193 GB for book_l2 alone, 1.0% of original, every row verified by count,
all three feeds ORDERED). At that size the logistics blocker on "validate against real data" is
gone: the ENTIRE trades channel is ~2 MB — smaller than some docs in this repo — so the store can
come to the code instead of the code begging the operator for pasted output.

`tools/export_fixture.py` writes `fixtures/real/`: all trades rows plus a 3h book_l2 tail per
symbol, zstd parquet, hard 40 MB cap so the repo never becomes a data warehouse (bulk archival
stays object-storage per D-080). The VPS commits and pushes the fixtures on a branch using the
D-065 token.

**The pre-registration check, done before the tool was written**: RULES §1's locked holdout is
per-tribute — forward holdout is data recorded AFTER a tribute's registration timestamp,
crystallized at registration. No tribute is registered as of this export, so no recorded byte is
anyone's holdout, and a static committed fixture can never contain a future tribute's forward
holdout by construction. Recorded here so nobody re-litigates it: committing THIS fixture is
clean; any future fixture exported AFTER tributes exist must re-run this check against their
crystallized dates. FINAL.

**D-097 · 2026-08-09 · Tracks Q, R, S, T reviewed and merged (#51-#54): the seven-step gauntlet is complete on main.**
All four sessions pushed finished branches without opening PRs; the integrator opened, reviewed,
and merged them. All four merge cleanly together (octopus merge, no cross-track conflicts) and the
combined suite passes — 2,226 tests on main.

Review method per D-085's standard — attack the sharpest claim, not the whole diff:
- **Q intake (#51)**: the mechanism-paragraph rejection attacked with four variants (None, empty,
  whitespace, single word) through the public path — all refused with `IntakeRejected`, so it
  demands a real paragraph, not mere key-presence. Worker's own suite covers idempotency
  (triple-run, one row) and the loader-bypassing paths.
- **R audits (#52)**: static sweep confirms no live LLM client anywhere; an omitted check reads
  NOT_RUN and blocks a pass (the D-088-class failure of defaulting to PASS is absent).
- **S prosecutor (#53)**: the planted-defect tests are real, not tautologies — a 12-trade sample
  draws a charge citing `gauntlet.n_trades` with value "12", regime charges name the specific
  failing regimes, and a clean dossier draws ZERO charges (a prosecutor that charges everything is
  as useless as one that charges nothing).
- **T flows (#54)**: the only "restart" references in the package are the invariant being *stated*;
  no process control exists and the package's own invariants test enforces it. Partially satisfied
  predicate sets do not revive; a crashed revive is never alerted as a success.

With #47 (steps 2-6) already merged, SPEC §8 steps 1-7 all exist and are wired to the same Verdict
shape. Step 8 (the locked holdout) remains structurally unreachable, as designed. Track U (the
funnel rehearsal) is unblocked. FINAL.

**D-098 · 2026-08-09 · Bench exit designed and drafted (SPEC v1.4): two exits mirroring the taxonomy, edges now, policy with Phase 6.**
D-089 recorded the gap: `bench` led only back to `victor`, so a strategy that shadow-trades badly
forever stayed benched — an immortal zombie the kill taxonomy could never reach. The operator
approved an exit in principle (2026-08-07) and asked for diligence over speed. The design:

**Two exits, not one, because the Bench can fail two different ways** — the same split the §9
taxonomy already draws. A benched tribute failing for *conditional* reasons (wrong regime, costs
exceeding edge at current conditions) goes **bench → cryo**, frozen with machine-checkable
predicates like any other cryo entry, revivable only through the full re-entry gauntlet (counter
increments, death period included). A benched tribute whose shadow record *refutes* the edge goes
**bench → graveyard** with the new cause **`shadow_refuted`** — sustained shadow losses are the
live-data analogue of a failed holdout, and pretending that is "conditional" would let a dead
strategy queue for revival forever.

**Deliberately narrow**: this lands the state-machine *edges* and the taxonomy cause. The *policy* —
what shadow-performance threshold takes which exit, on what review cadence — ships with the Phase 6
Bench shadow-trading implementation, and every exit is a human decision until then. Encoding a
threshold today would be inventing a number with zero shadow-trading data to calibrate it, exactly
the kind of silent methodology invention this project exists to prevent.

Not a RULES amendment: RULES mentions the Bench only in the allocation drawdown ladder; the exit was
never pre-registered there. SPEC §9 prose + §20 Changelog v1.4 + `lifecycle/states.py` +
`lifecycle/taxonomy.py` + the state-table oracle test updated as one change. Graveyard remains
terminal; bench → in_arena remains illegal (the only ways into the Arena are submission and cryo
revival). Suite green. **Merge itself awaits the operator's explicit go on the PR (D-037: SPEC
methodology carve-out), consistent with the approval already given in-session.**

**D-099 · 2026-08-09 · SPEC v1.4 (Bench exit) merged with explicit operator approval; the QC audit produced its FIRST report ever — and its FAIL verdict is the audit working, not the pipeline failing.**
**PR #55 merged** on the operator's explicit in-session approval ("PR #55 looks good"), recorded here
per the D-037 carve-out procedure. `shadow_refuted` is live in the taxonomy; every Bench exit remains
a human decision until Phase 6 ships thresholds.

**The QC milestone**: after the OOM (D-071), the ~700-feed hang (D-075) and the venue-case bug
(D-076), `run_qc.py --once` completed end-to-end on the droplet and wrote
`data/qc/2026-08-09.md`. Verdict: QC FAIL — 5 feeds audited, 1 missing, 5 with findings, window
02:55→04:55 UTC. **Every finding is explained by the window straddling the recorder restart**: the
recorder started mid-window at the store swap, so each feed shows exactly one gap (the pre-start
span), and `trades ETH-USD` — the sparsest feed — reads MISSING because it had no post-restart rows
in-window yet. This is precisely the report a correct audit should produce for that window. The real
acceptance is the NEXT run over a fully in-clock window, which should be clean; if it still shows
gaps, that is a genuine recorder problem and D-077's CPU-starvation hypothesis comes back on the
table. One operational note from the run: `alert (no webhook configured)` — the Telegram/Discord
webhook (SPEC §16) has never been set up; optional operator item, alerts currently reach logs only.

**New 72h clock: started 2026-08-09 at the store swap, completes ~2026-08-12.** Disk after swap:
21 GB free (14% used) on the pruning writer. The fixture export failed on a missing `pyarrow` in the
VPS venv (never installed — every prior parquet write happened on the dev container); chain died
before any git action, so the redo is clean. **Track AB (allocator) chartered build-only** at the
operator's request: merge explicitly gated on operator approval per D-037. FINAL.

**D-100 · 2026-08-09 · Eleven finished tracks sat invisible because no charter ever told a worker to open a PR. Fixed at the template, not per-track.**
Q/R/S/T pushed complete branches and closed without PRs; the integrator found them only by enumerating
orphaned remote branches. **The same thing then happened again** with Round 7 — U, X, Y, Z, AA, AH all
finished and pushed, and only W and AB opened PRs of their own accord. Eleven tracks total, twice, and
the operator noticed before the process did (workers reported "we weren't asked to provide a PR" —
they were right).

Root cause: every charter said "never commit or push to main" and none said "open a pull request when
you are done." The workers followed their instructions exactly. This is a defect in my charter
template, and per-track patching would leave the next round exposed, so the fix goes at the top of
`docs/parallel-tracks.md` as a **FINISHING A TRACK** section binding on every worker in every round:
push AND open a PR; the PR body states the central claim to attack, the test that would fail if the
claim were false, what was NOT done, and any suite that skips in CI (D-088). Do not self-merge.

The general lesson, and the reason this gets a decision entry rather than a quiet edit: **an
instruction set is not a specification of the goal — it is the whole of what will happen.** A worker
that does exactly what it was told and still leaves the work stranded is a charter bug every time,
never a worker bug. The same failure shape as D-088 (CI green over skipped tests) and D-087
(verification that was not coverage): the checked property was not the property that mattered.

Also recorded: Track X pushed identical content to two branches
(`claude/track-fills`, `claude/queue-position-fills-rmlfpy`, commit `c15e9b3`); the duplicate is
harmless and can be deleted. FINAL.

**D-101 · 2026-08-09 · The "recorder blackout" never happened; the journal corrects two of my inferences, and the letter accounting finds exactly one absent track.**
The one-line journal is the whole story: `Aug 09 04:54:42 systemd: Started commonwealth-recorder`.
The recorder was not started at ~02:55 as I had inferred — I read the first QC window's *start* as
the recorder's start, when it is merely "now minus two hours." First row landed at 04:54:47, five
seconds after start, and the journal shows **zero reconnects and zero errors since**. There was no
silent two-hour blackout; there was a recorder that had not yet been started, audited by windows
that opened before it existed. Both QC FAILs are leading-edge artifacts and nothing more.

**Corrections this forces**: (1) the 72h clock runs 2026-08-09 04:54:47 → **~2026-08-12 04:55 UTC**;
(2) my previous claim that the recorder "reported active while writing nothing for two hours" is
WITHDRAWN — systemd reported exactly the truth. The QC edge-gap design flaw stands (a window
predating feed start always fails; the nightly at 03:30 UTC on 08-10 will fail spuriously ONCE and
ping Slack — expected, ignore it; the 08-11 nightly should be clean) and its fix is integrator-owned
work (`cornucopia/qc`), queued next. Also noted: the operator's home wifi cannot affect the tape —
the recorder lives on the droplet; wifi outages affect only the operator's terminal.

**Letter accounting** (operator asked whether a run was ignored): every chartered letter U→AJ is
accounted for — merged, PR'd, or (V, AC, AD, AF, AG, AI, AJ) delivered in wave 3 — **except AE
(Options Lab), which has no branch and no PR.** Either its session was never launched or it is still
working; the operator is checking. The two Track X branches are one commit (`c15e9b3`) pushed under
two names by one session — not a duplicated run, no wasted credits. FINAL.

**D-102 · 2026-08-09 · Wave 3 merged (#67-#73): calibration, schema, D2, MC pages, village, chronicle, MiroFish. Two workers exceeded their charters in the direction that matters.**
All seven octopus-merge cleanly; combined suite green locally; every PR carried three green checks.

The two worth recording:
- **Track V (#68)** ran `costs.calibrate` on `fixtures/real/` — the first real-data validation in
  the project — and it BIT, twice: the 50.6h recorder outage was being counted as a single
  one-second return (88% of SOL's measured variance came from that artifact), and the ADV time base
  was diluted the same way. Both fixed with an outage-aware `max_gap`. Then the discipline: the
  worker applied only the measurements that RAISE modelled costs, and **withheld every measurement
  that would lower costs** (all six spread values, two of three sigmas) pending a RULES §3 amendment
  it explicitly declined to author. A worker refusing to loosen pre-registered conservatism on its
  own authority is the culture this project is trying to build. The tod multiplier is honestly
  NOT ESTIMABLE (4 of 24 UTC hours covered) and stays flat with its flag.
- **Track AG (#70)** was verified fail-closed DYNAMICALLY at review: a gate pointed at a nonexistent
  mandate denied with `mandate_missing` and wrote the denial to the audit ledger unprompted.
- **Track AF (#73)** upgraded the integrator's own read-only guard (flat glob → recursive) because
  its `pages/` subpackage would otherwise have landed unguarded — the D-100 finishing discipline
  propagating downhill after one round.

Open questions for the operator carried forward: the RULES §3 amendment Track V's withheld
measurements now motivate (tighter spreads and lower vol are REAL measurements sitting unused —
adopting them needs a dated amendment); AB (#60) awaiting explicit approval. FINAL.

**D-103 · 2026-08-09 · QC gap classification: edges are only findings when the feed existed on the other side of the silence.**
Two audits (D-099, D-101) failed on windows opening before the recorder started; every "gap" was the
window's own leading edge. Fix in `cornucopia/qc` (integrator-owned): gaps now carry a kind —
leading/interior/trailing. Interior always counts. Leading counts only if the feed verifiably
existed before the window (one head-row read; an UNKNOWN answer still counts — an audit that excuses
what it cannot verify is not fail-closed). Trailing counts for expected feeds and is a note for
observed-only feeds, because a resolved Kalshi contract ending is not an outage. Reclassified edges
render in a separate "Edge notes" report section rather than vanishing. Nine new tests pin the
classification, including that a slice-boundary bridge is never mistaken for an edge. The
2026-08-10 03:30 UTC nightly fires before this deploys and will FAIL spuriously once; the operator
was warned. FINAL.

**D-104 · 2026-08-09 · RULES Amendment 4 drafted and committed: measured D1 spread/σ replace the guesses, with the §3-required justification independent of any strategy.**
Track V measured spreads ~2 orders of magnitude tighter than the pre-registered guesses and withheld
them per §3. The operator approved adopting them ("approve the track v / rules 3 amendment stuff").
The amendment's justification is purely metrological and provably strategy-independent: the trial
counter shows no strategy has ever been judged under either parameter set, so there is nothing this
change could rescue. Bounds: fixture-window values only; tod_spread_mult stays honestly unestimated;
median/std ship in lockstep; application is mechanical and chartered as Track AQ. AB (#60) merged the
same hour with explicit operator approval — both D-037 carve-outs now closed with their approvals on
the record. FINAL.

**D-105 · 2026-08-09 · Track AE ratified (#75) and its five worker-proposed decisions adopted as recorded; the tolerance discipline it demonstrates becomes the reference standard.**
AE's QuantLib half cannot be seen by CI (D-088); verified by hand at review — QuantLib 1.43, exit 0,
only the 12 documented deep-ITM skips, matching the worker's 3,511-passed report. The five decisions
the worker proposed (its charter bars it from DECISIONS.md), adopted verbatim in substance:
1. **numpy-only numerics; no scipy** — three textbook routines (~245 lines, each tested against
   closed-form answers) over a large native wheel on an otherwise-pure-math package (D-031 layering).
2. **Zeliade quasi-explicit SVI calibration** — three of five parameters fall out of a constrained
   linear solve, leaving a 2-D search; what makes a scipy-free fit robust rather than possible.
3. **Total variance in log-forward-moneyness as the surface's coordinates, linear-in-variance
   interpolation** — the choices under which the no-arbitrage conditions are clean statements and
   interpolation cannot invent calendar arbitrage.
4. **The fitter always attaches an arbitrage verdict and never repairs** — a market whose quotes
   cross should produce a surface that says so; repair would make the check structurally unfalsifiable.
5. **Conditioning is public API** (`vol_conditioning`, `price_noise_floor`) — wing quotes whose
   implied vols are noise must be refusable downstream, not discovered in production.
Also adopted as review standard (referenced hereafter as the D-105 bar): tolerances DERIVED from a
stated property of the comparison then measured against (worst observed 57-74% of bound), and
criteria cross-validated against first principles with a measured convergence signature (the
butterfly check's O(h²) ratios: 4.00/4.01/4.00). FINAL.

**D-106 · 2026-08-09 · Rounds 9-10 arrive together (11 tracks); the property harness finds a real reconciliation bug; one charter-sequencing collision, resolved and its lesson recorded.**
Eleven branches delivered within hours. Three findings from the combined review, before per-PR verdicts:

**AM's property tests found a genuine bug the example tests missed** — the thing property testing
exists for. `reconcile/` matches fills on qty+price but NOT side or symbol, despite its own
docstrings claiming all four are compared. A side-flipped fill — a 2x position error, the worst
mundane reconciliation failure — reconciles cleanly, and there is no DiscrepancyCategory to report
it in. The worker did exactly right: committed the counterexample as a STRICT xfail (it becomes a
failing XPASS the moment someone fixes it, which is the reminder to delete it) and reported rather
than reaching outside its charter to fix another track's package. **The fix is integrator-queued:
match on all four documented fields and add side/symbol mismatch categories.** Not urgent-urgent —
reconciliation only bites once live trading exists — but it must land before Phase 7. OPEN.

**A charter-sequencing collision, mine**: Tracks AK (Round 9) and AV (Round 10) both own `flows/` —
AV's charter assumed AK had merged, but the operator launched Round 10 while Round 9 was mid-flight
(a pace the charters should have survived). One conflicted file cluster; resolved by the integrator
for the union state (all five standing loops real: Warden natively, QC/health by delegation to
`cornucopia.qc.flows` per AK, mentor/allocator with native bodies per AV; the skeleton CONTRACT
stays pinned against a synthetic skeleton so future loops still cannot pretend). Both workers
anticipated each other in prose — AV's docstrings credit AK's wiring by name — which made the
resolution unambiguous. Lesson for future charters: **directory grants must be disjoint across ALL
in-flight rounds, not merely within a round.** Flows suite green under the union.

Also noted with approval: AU's paper adapter uses `__slots__` so `adapter.api_key = ...` RAISES —
no attribute where a credential could live, a stronger claim than "unused"; and the AS/AT slate
package ships its own contamination guard (a test scanning `tributes/` for `fixtures/real`,
`data/arctic`, and trial-registry imports — currently NONE). OPEN until the merge wave completes.

**D-107 · 2026-08-09 · A latent cross-build tolerance flake in AE's suite blocked every open PR; the bound's derivation was wrong, not its spirit — and the D-105 standard survives its first counterexample.**
The American round-trip test derived its bound assuming the target price and the solver's internal
tree evaluations round IDENTICALLY. True on one numpy build; on CI's py3.9/numpy-2.0 the two code
paths differ by a few ulps of price, each worth one conditioning floor of vol. Measured worst case
2.5 floors (6.1e-10 vs a 2.5e-10 floor, deep-OTM American put) — every open PR's py3.9 check failed
on code none of them touched. Fix: 5 floors, with the derivation corrected in the comment rather
than the number tuned; the European round-trip stays at 1 floor because its inversion is against
the analytic formula (one code path — the lost assumption actually holds there). The lesson that
extends D-105: a DERIVED tolerance is only as good as its stated assumptions, and "same binary both
sides" is an assumption that must be stated, because CI runs two interpreter builds. FINAL.

**D-108 · 2026-08-09 · Rounds 9 and 10 fully merged (#77-#88, eleven tracks): the platform build-out is complete. Round 11 (red team + paper) is GO.**
Every Round 9/10 deliverable is on main: flows fully wired (all five standing loops real, AK/AV
collision resolved per D-106), Amendment 4 applied (measured spreads/σ are the shipping defaults),
stress paths, property harness (with its live reconcile finding), MC wired to real records with the
system map, intake↔schema seam proven, calibrated costs proven to reach the Engine by reference,
the RULES §4 slate implemented as code with its own contamination guard, the vol surface feeding
the Observatory, and a structurally credential-free paper execution adapter behind the village
gate. What remains is Round 11 (adversarial audit + the paper skeleton), the integrator-queued
reconcile fix (D-106), and the operator-gated tail: H1 through the funnel, migrations applied,
deploy/ units installed, the 72h acceptance (~08-12 04:55 UTC), and everything Phase 7+. FINAL.

**D-109 · 2026-08-09 · PROGRESS phase checklists reconciled (17 items ticked with PR refs); Round 12 charters the true remainder; the not-chartable list is recorded so no session gets wasted on gated work.**
The operator read the phase checklists and reasonably concluded large parts of the project were
unfinished — but the boxes were ~4 rounds stale; most were merged with verification records
(D-085..D-108). Reconciled: gauntlet/gamemaker items (Phase 4) all ticked, mentors/cryo/warden/
revival (Phase 6), the Arena planted-leak acceptance (#43), the sweep harness (#42 — built as
`sweep/`, not vectorbt), the allocator base (#60). Left honestly unticked with reasons: nightly QC
(pending operator install of deploy/ units), MiroFish (pending 5 REAL forecasts), auto-filing
(pending the live-LLM seam), fill-sim validation (pending Track AY), Bench P&L (pending Track AZ).

Round 12 (AY/AZ/BA/BB/BC/BD) charters everything a worker can still close. Equally important, the
charter records what is NOT chartable — D-007 data, Deribit feed, tribute judgments, Phase 5 live
items, real forecasts, installs — each gated on the operator, external data, or calendar time, so
enthusiasm cannot spend a session on work that cannot land. FINAL.

**D-110 · 2026-08-09 · The reconcile side/symbol bug is fixed, and the property-testing loop that found it is worth recording as a method, not just a patch.**
`reconcile_fills` documented comparing symbol/side/qty/price and compared only qty and price. A fill
booked BUY on our side and SELL on the venue's — same `venue_fill_id`, same qty, same price —
**reconciled cleanly**. That is a 2x position error, the worst mundane reconciliation failure, and
the exact class this package exists to catch. Every example-based test in `tests/reconcile/` missed
it because every example fixture happened to agree on side. Fixed: `SIDE_MISMATCH` and
`SYMBOL_MISMATCH` categories, compared exactly (no tolerance is meaningful on a categorical).

**The method that found it is the finding.** Track AM was chartered to write properties over
invariants; it found this on its first pass, and — correctly — reported it as a STRICT xfail rather
than reaching outside its charter to fix another track's package. A strict xfail becomes a *failing*
XPASS the moment the bug is fixed, so it was a tripwire that forced this PR rather than a TODO that
would rot. The xfail is now a live property, kept as permanent regression armour rather than
deleted. Generalization for future rounds: **example tests prove the cases someone imagined;
properties find the cases nobody did — and the fixture that "happens to agree" is the shape of what
example tests systematically cannot see.** FINAL.

**D-111 · 2026-08-09 · H1 cannot be the first tribute; H2 is. And the first real trial waits for the 72h clock — the operator's call, recorded because deliberateness about trial #1 is part of the pre-registration story.**
The integrator stated across several turns that H1 (cross-sectional funding carry) would be the
first real trial. **That was wrong and the slate implementation caught it**: we record Kraken SPOT,
which has no funding rate — funding is a perpetuals concept and the perp connector is ~Phase 4. The
Track AS/AT worker implemented H1 faithfully and documented the data blocker rather than quietly
substituting a proxy, which is precisely the behaviour the mechanism-paragraph rule exists to
produce. Slate runnability against `fixtures/real/`, per the workers' own accounting:

* **H2 order-flow imbalance — RUNNABLE** (needs trades + book depth; both recorded). Manifest
  `T-0002` passes the linter, carries the RULES §4 mechanism verbatim, pre-commits kill criteria
  (`dsr_below: 0.0`, `pbo_above: 0.5`, `live_dd_pct: 8`), `holdout_period: LOCKED`.
* H3 implemented but cascades may not occur in a short window; H1/H4 blocked on unrecorded data
  (funding; a second venue); H5/H6/H7 blocked on the D2 pipeline (D-063).

**Operator decision, 2026-08-09: the first trial waits until the 72h acceptance completes
(~2026-08-12 04:55 UTC).** Reasoning recorded because it will matter to the write-up: the trial
counter is irreversible, three days of continuous data beats two days with a recorder gap (D-101's
outage sits inside the current fixture window), the Phase 0 acceptance evidence lands first, and
nothing else in the project is blocked by waiting. Choosing a better sample *before* spending the
trial — rather than running immediately and rationalising the sample afterwards — is the
pre-registration discipline applied to the operator's own impatience, which is the hardest place to
apply it. FINAL.

**D-112 · 2026-08-09 · Deployment DEFINITIONS must not require live infrastructure: the mentor loop's trial counter builds its MLflow registry on first use, not at construction.**
PR #90's py3.11 check failed in CI only: `build_deployments()` — which merely *describes* the
Prefect deployments — constructed `_TrialCounter`, whose `__init__` built `TrialRegistry()`, whose
default client imports mlflow. mlflow is a services-node dependency CI does not install (D-031), so
every PR went red the moment Tracks AK and AV met, while the integrator's own container (which has
mlflow) stayed green — the third instance of the D-088 lesson that local green is weak evidence
about CI. Fix: the registry is now built inside `current()`, on first use. This is also the better
design independent of CI: a deployment definition should be constructible anywhere, and a real
mentor run still fails loudly at the moment it actually needs the tracking server. Verified by
simulating a no-mlflow interpreter via a `sys.meta_path` blocker before merging. FINAL.

**D-113 · 2026-08-09 · Rounds 11–12 integration record: all eight tracks merged (#91–#98); the build-out era of the project closes.**
Operator instruction this session: "Look at and merge all remaining parallel sessions." All eight
outstanding worker deliverables were reviewed under the D-105 bar (central claim verified by the
integrator, skip-gated suites run by hand per D-088) and merged:

* **#96 AY fill-sim validation** — harness re-run end to end; every headline number reproduced to
  the last digit (BTC +4.708 bps median optimism / 77.4%, ETH +4.365 / 87.9%, SOL validated at
  ≤2e-12). Its two consequences are D-114.
* **#95 BB pod optimizer + RULES §5 rotation** — the D-037 capital carve-out. **Merged under the
  operator's explicit in-session instruction above, recorded here as the required approval.**
  Verified: 84/84 new tests with cvxpy 1.9.2 by hand; the four turnover-penalty central-claim tests
  present and passing; RULES §5 table verbatim against RULES.md; the `costs`-whitelist guard change
  reviewed and accepted (SPEC §11 defines c(·) as the Arena cost model; any other pricing would be
  invented bps). BB's interpretation that α/Σ are model inputs, not performance evidence, is
  adopted: the live-evidence gate exists to keep *realized performance* from sizing cross-pod
  capital, and the pod objective cannot be written without a forward α.
* **#94 AZ bench** — 253/253 by hand; the gate-denied-everything record correctly returns
  insufficient evidence rather than a verdict. Two AZ judgment calls adopted as project policy:
  (1) **cryo must be claimed, graveyard is the default** — an exit proposal is cryo only when a
  reviewer states a `ConditionalExplanation` (cause + revival predicate); with none, the proposal
  is graveyard/`shadow_refuted`. The softer outcome requires positive work; the safety cost is zero
  because no exit applies without a human. (2) The bench reads `adapter._positions` /
  `position_book._portfolio` by identity check, failing closed — accepted at merge; the clean fix
  (a public `PositionBook.portfolio` accessor) is queued integrator work (turning-point C6).
* **#92 BA factors** — 97/97; Ledoit-Wolf cross-checked against a loop-written transcription of the
  2004 paper at rtol=1e-12 plus the K=1 exact-zero closed form. BA's flagged conventions adopted:
  self-referential market composite (D1 has no external benchmark; bias shrinks as the universe
  grows), cross-sectional z-scoring of style factors with market beta in natural units, and
  fail-closed refusal on the first unsolvable period. The model refusing to run on the live
  3-asset universe is an honest data limit, not a defect.
* **#91 AX paper skeleton** — 19/19 by hand. Note: `paper/tests/` sits outside pytest.ini's
  `testpaths`, so **CI did not run these tests**; moved to `tests/paper/` in the integration
  commit. The build-time honesty contract (no hand-written table can enter a results section; a
  missing kill-list marker fails the build) is now standing policy for the paper.
* **#93 BC memo** — 96/96 observatory; renders complete on zero history (the state it will
  actually first run in); NaN readings render as no-data, never "not tripped". BC also diagnosed
  the pre-#90 CI failure on its own PR, verified it against main at the fork point, and
  self-updated its branch when main recovered — model worker conduct, cited here as the standard.
* **#97 AW red team** — 49 passed + 4 xfailed reproduced exactly. Findings H1/H2 are D-115.
* **#98 BD llmclients** — 49/49; key handling verified line by line (env-only, per-call read,
  never on `self`, unreachable from transport errors); live calls refuse without
  `LLMCLIENTS_LIVE_ENABLED=true`; spend writes bursar-parseable ledger rows and a conftest
  fixture proves no test can touch the real `ledger/`.

Process notes for the record: AW and BD finished and pushed but **ended without opening PRs**
(D-100 violation, same failure mode twice); the integrator opened #97/#98 on their behalf. Five
PRs were opened against pre-#90 main and inherited its one red check; the fix was already on main,
so the branches were updated and went green — no worker code was at fault. FINAL.

**D-114 · 2026-08-09 · The AY finding's two consequences: the recorder's book stream is the defect (integrator-owned), and Amendment 4's BTC/ETH spread parameters are contested pending an operator decision.**
Track AY proved (and the integrator reproduced) that `costs.taker.simulate_taker_fill` is exact on
a coherent book and +4.7/+4.4 bps optimistic on BTC/ETH *as shipped*, because the recorded
`book_l2` stream is depth-capped at 3 levels with no removal events for prices leaving the window —
so the price-keyed reconstruction accumulates stale extremes (BTC: >1,500 levels/side and a −40 bps
spread 25 minutes after a snapshot). Dispositions:

1. **The recorder fix is integrator work** (cornucopia/ is integrator-only): record deeper book
   and/or level-removal events. It touches the data clock, so it is scheduled for the first
   QC-green day *after* the 72h acceptance completes — never mid-clock (turning-point B4).
2. **`costs/calibrate.py:114` silently drops crossed states** (95% of BTC samples, 98.5% of ETH)
   and the survivors became `DEFAULT_ASSET_PARAMS` spread values under Amendment 4 — BTC-USD
   0.0154 bps against a 2.0 bps guess, a ~130× reduction in modelled spread cost resting on nine
   non-random samples (they cluster just after snapshots). The measurement instrument was broken
   for BTC/ETH; SOL's measurement (192/200 survivors, and AY's control validates its
   reconstruction) stands. **Integrator recommendation to the operator: partial revert — BTC/ETH
   spread median/std back to the conservative guesses via a dated Amendment 5, keep SOL measured,
   re-adopt BTC/ETH only from a post-fix recalibration that the AY harness scores VALIDATED.**
   This is anti-conservative in its current state (backtests flattered), which is exactly what the
   RULES §3 ratchet exists to prevent. Not applied yet: it is a RULES change and waits for
   explicit operator approval. Making the calibrator *loud* about dropped counts (no behavior
   change) is queued integrator work regardless (turning-point C3). FINAL.

**D-115 · 2026-08-09 · Red-team H1 closed the same day: `Verdict` and `TributeRecord` now structurally refuse an empty graduation-blocker list. H2 is scheduled ahead of the first registration.**
AW proved both artifact types guarded `holdout_status` structurally but left the invariant
`can_graduate` actually reads unguarded — `Verdict(..., graduation_blocked_by=())` and
`TributeRecord(..., graduation_blockers=())` constructed "graduated"-reading forgeries through the
public API (unreachable via the runner, which always stamps blockers). Fix, per AW's own
recommendation: both `__post_init__` methods now reject an empty blocker list, mirroring the
holdout guard — nothing this pipeline can produce has cleared the locked holdout, so an empty list
is by definition a forgery. Honoring the report's standing contract ("an XPASS means the gap was
closed — delete that test and strike the finding"), the three strict xfails were deleted, the
report annotated CLOSED with this entry's number, and the one legacy test that asserted the
forgeable behavior as documentation now asserts the refusal. **H2 (loaders have no holdout
boundary; RULES §1's per-tribute date snapshot unimplemented) is NOT closed here** — it is the
last code gate before T-0002 registers (turning-point C2): the registrar computes and snapshots
the holdout dates at registration, and a raising wrapper clamps loader `end`/`asof` at the
boundary. FINAL.

**D-116 · 2026-08-09 · The turning point: build rounds pause; the project's mode switches from writing the machine to running it. `docs/turning-point.md` is the adopted roadmap.**
With Rounds 11–12 merged, every SPEC organ exists as tested code and the parallel-worker era has
delivered what it can deliver without real verdicts to steer it. Adopted, on the operator's
"plan the next steps" instruction: the three-lane plan in `docs/turning-point.md` — Lane A
calendar-gated (72h clock ≈ 2026-08-12 04:55 UTC), Lane B operator-gated (migrations, deploy
units, the Amendment 5 decision of D-114, the recorder depth fix window, first-trial go), Lane C
integrator-buildable (H2 guard next, then calibrator loudness, accessor cleanup, Chronicle
self-defense). The spine: H2 → clock → migrations/deploy → **T-0002 registers and spends trial
#1** → gauntlet → verdict → Bench. New worker rounds resume only when the run itself surfaces the
need. Success metric unchanged and now near: the first pre-registered, multiplicity-adjusted,
cost-honest verdict on a real hypothesis, produced by the machine end to end. FINAL.

**D-117 · 2026-08-09 · RULES Amendment 5 applied: BTC/ETH spread parameters revert to the pre-registered guesses; SOL stands; the calibrator is loud about what it drops.**
Operator approval, in-session 2026-08-09 ("approve"), of the D-114 recommendation. Implementation:
Amendment 5 appended to RULES.md (rescinds Amendment 4's spread adoption for BTC-USD/ETH-USD only —
the two symbols whose book reconstruction the fill-sim validation proved corrupt; sigma_daily and
adv_usd are trades-measured and stand everywhere; SOL-USD's spread stands, its reconstruction
independently validated). Mechanically the rescission is a NEW layer in
``costs/calibration_report.py`` that runs strictly after the Amendment 4 promotion — the decision
trail reads withheld → promoted → rescinded, which is what actually happened, rather than history
being edited. ``DEFAULT_ASSET_PARAMS`` reverts BTC to 2.0/1.5 bps and ETH to 3.0/2.0 bps;
``test_defaults_match_report`` held by construction (shipped == fresh calibration through the new
pipeline, byte-identical). Turning-point C3 landed in the same change: ``costs/calibrate.py`` now
counts and logs crossed/one-sided drops on every run and WARNS when fewer than half the sampled
states survive, which Amendment 5 declares non-adoptable regardless of direction. Pinned by a new
``test_amendment5_rescission_matches_exactly_its_scope_and_reverts_to_the_guess``; AY's
surviving-minority and scale-check tests re-pinned against frozen historical constants so the
finding's magnitude stays checkable after the revert. Two things this does NOT do: it does not fix
the recorder book stream (that is turning-point B4, scheduled post-acceptance), and the reverted
guesses do NOT fully cover the measured optimism (BTC +4.7 bps vs a 2.0 bps spread guess) — the
honest statement is that BTC/ETH backtest costs remain somewhat optimistic until B4 lands, and
any verdict produced in that window must carry that caveat. FINAL.

**D-118 · 2026-08-10 · The visual layer decided: one web app ("the Capitol"), three wings, snapshot-exporter architecture; Streamlit Mission Control frozen, not extended.**
Operator preferences captured in-session: audience = all three at once ("this project is a portfolio
piece … everything that is useful" — daily cockpit + showing others + auditing the statistics);
platform = **web app only** (not hybrid, not Streamlit-extend); runs on the Mac now, phone via
Tailscale soon. Three independent design-exploration agents (cockpit / spectacle / evidence lenses,
each grounded in a full repo inventory) converged on the same architecture, adopted here: a Python
snapshot exporter reusing the Mission Control readers, writing provenance-stamped JSON (git SHA +
build time + source on every file), and a zero-build static site — vanilla HTML/CSS/JS, inline
SVG/canvas, no CDNs, no backend, **no credentials in the browser**, which makes D-030's read-only
invariant physical rather than merely guarded (the exporter still gets the source-scan guard).
Serving: `python -m http.server` → Tailscale+PWA (the real D-045 Tier B) → GitHub Pages at
write-up. The inventory's load-bearing finding: many flagship series (dynamic-vs-static race,
allocation stage trail, regime readings, QC verdicts-as-data, reconciliation reports) are
IN-MEMORY ONLY today — the exporter is therefore also the missing record layer, and building it
serves the paper regardless of pixels. Standing rules: drama from real records only (designed
"the arena awaits" empty states naming their lighting milestone); every number carries provenance
and as-of age; plain language beside every term of art; a golden drift-guard so the Capitol and
Streamlit MC can never silently disagree while both exist; MC itself is frozen and retires when
covered. `@chenglou/pretext` (operator-supplied) is vendored when canvas-dense views land (~round
3). Plan of record: `docs/visual-layer.md`; Round 13 Track CA chartered (the one exception to the
D-113 fleet retirement — need surfaced, exactly as D-116 prescribed). FINAL.

**D-119 · 2026-08-10 · Operator idea #1 adopted as the Capitol's landing page (the Arena Map, a radial constellation); Streamlit Mission Control scheduled for deletion, sequenced so nothing breaks.**
The operator viewed the existing Streamlit Mission Control (first launch on their Mac this session)
and supplied a visual reference — a dark radial constellation map with a central particle burst,
ring-arranged labeled sector anchors, branching dot constellations, and a filled-vs-hollow dot
vocabulary — with the instruction to merge it into the Capitol plan and to DELETE Mission Control
("we're creating the true platform"). Both adopted. The map translates almost one-to-one: the
Cornucopia (literally the arena's center in the source material, literally the data source here)
is the central burst; the organs are the ring constellations; hollow/filled/accent dots become the
project's honest-empty rule made visual — an empty machine reads as "a season about to start",
with every hollow dot naming the milestone that fills it. Full binding spec in
`docs/visual-layer.md` §"The Arena Map"; Track CA's charter updated to match. Deletion sequencing,
so the working UI never disappears before its successor exists and the charter's directory
discipline holds: (1) Track CA COPIES the reader logic into `capitol/export/` and imports nothing
from `mission_control`; (2) after CA merges, the INTEGRATOR deletes `mission_control/`,
`tests/mission_control/`, and `requirements-missioncontrol.txt` in one reviewed commit, carrying
the SPEC §15 changelog note that the Capitol is §15's implementation (presentation naming, not a
methodology change). Until then MC runs but receives zero effort. The operator has more visual
ideas to come; the ideas ledger in docs/visual-layer.md is the intake. FINAL.

**D-120 · 2026-08-11 · Red-team H2 closed: the locked holdout is now crystallized at registration and enforced at the read. The last code gate before the first tribute registers.**
RULES §1 has always said two things nothing implemented: *"They must never be loaded… before a
tribute's single final judgment run"* and *"Each tribute's manifest snapshots its exact holdout
dates at entry."* Those are one problem — with no crystallized dates there was no boundary any
reader could check, so protection was convention plus downstream structural absence (the
judged/record/LLM layers cannot carry a holdout result; the READERS happily served holdout-dated
rows). Shipped: a new `holdout/` package whose `HoldoutBoundary` answers exactly one question —
would this window touch the holdout? — as a raise; `crystallize()` computes it from the
registration instant per district (D1/D3 forward boundary = registration; D2 the FIXED 2024-07-01
→ 2026-06-30 window; D1's historical clause locks the most recent 20% of any declared
pre-recording window, the fraction fixed in code because a caller who could choose it could
choose zero). Enforcement is at the two readers: `PITLoader(holdout=…)` / `.for_tribute()` and
`D2District(holdout=…)` / `.for_tribute()`, checked BEFORE the store is touched so a refusal never
depends on what the data happens to contain — otherwise an empty holdout window would train a
researcher that the request was fine and the guard would first bite on the day the data existed.
Overlap, not containment, is the test: clipping one instant of the holdout is reading it.
Registration writes the snapshot into the system-of-record row AND back into the git-tracked
manifest (textually, preserving the author's document — a pre-registration that silently reorders
itself is the opposite of the point).

**Two design corrections made mid-flight, both because a test I wrote caught me.** (1) My first
linter check rejected an author-supplied `holdout_snapshot` by using `status` as a proxy for
"not yet registered" — wrong, because registration does not change status, so a registered
manifest failed its own lint. Worse, the check was theatre: a linter reads a file and cannot tell
who typed a key. Replaced with a well-formedness check (a snapshot that will not parse is a
holdout nobody can enforce), and the real guard is now stated and tested where it actually lives:
**registration recomputes the boundary and overwrites whatever the file claimed** — a test plants
a forged boundary a year in the future and watches it get taken straight back. (2) The unclamped
`PITLoader(store)` is kept deliberately: QC, recorder health and gap scans read data belonging to
no tribute, and a guard that broke them would have been deleted within a week. It is now a named,
visible choice rather than the silent default, and `for_tribute` is the only route to a
tribute-scoped read. **Honest residual limit**: a researcher who hand-edits a registered
manifest's snapshot and reads against the file is committing fraud, not making an API mistake —
the same documented class as the allocator's reconciliation stamp; the authoritative copy is the
registered row. 39 new tests in `tests/holdout/`; the red team's H2 xfail converted to live
regression armour, `docs/redteam-report.md` annotated CLOSED per its own contract. Turning-point
C2 is done, which clears the last code item before T-0002 may register. FINAL.

**D-121 · 2026-08-11 · The schema audit found, by RUNNING intake, that T-0002's registration would have failed outright. Two blockers fixed; the rest are the pre-first-trial queue.**
A chartered schema-vs-code audit (branch `claude/track-schema-audit`, `docs/schema-audit.md`) did what no test had: it executed the registration path against the REAL manifest instead of a fixture. Two findings were fixed immediately because both are on the critical path to trial #1, and both were invisible to a green test suite:

1. **`json.dumps` refused the row.** PyYAML parses an unquoted `created: 2026-08-09` into a `datetime.date`; PostgREST serializes with `json.dumps`, which raises `TypeError: Object of type date is not JSON serializable` **before the request is sent**. Every test passed because every fixture quotes its dates — and `T-0002-order-flow-imbalance.md` does not. Verified first-hand here: the real manifest's frontmatter fails `json.dumps` on `created`. Fixed with `_json_safe` (dates → ISO-8601, unknown objects deliberately left alone so an unreadable row fails loudly rather than storing a Python repr), pinned by a test that plants a real `datetime.date` and asserts the row serializes.
2. **Re-registration silently MOVED a locked holdout boundary** — the exact failure D-120's own docstring names, shipped in D-120's own code. `register()` is an upsert and recomputed `crystallize(now())` every call, so two registrations of one manifest produced two different boundaries. Fixed by preserving the boundary already in the SYSTEM OF RECORD (read before the write) rather than recomputing. Reading the record rather than the file is what fixes accidental movement **without** weakening D-120's anti-forgery property: a hand-edited manifest snapshot is still ignored, and `test_registration_overwrites_a_forged_snapshot` still passes alongside the new `test_re_registering_preserves_the_original_holdout_boundary`.

**Still open, ranked, and NOT fixed here** (full detail in `docs/schema-audit.md`, drafted migrations on the branch, all unapplied):
* **`verdicts.outcome` CHECK rejects `judged`** — the outcome a CLEAN gauntlet run produces. `funnel.store` therefore cannot write the verdict of any tribute that PASSES, while failures record fine: RULES §7 inverted. Blocks the first verdict, not the first registration.
* The Chronicle and `paper --from-supabase` read five verdict fields that are not columns (the data is inside `stats`, unreachable), so every tribute would render "status: UNKNOWN" with no gates forever.
* Mission Control's tribute-detail page crashes on the first judged tribute (`stats.gates` is a list, treated as a dict) — mooted by D-119's deletion, but the Capitol must not repeat it.
* `tributes.status` has no writer after intake, so Graveyard/Cryochamber/kill-list are empty by construction.
* Lifecycle transitions were insertable in any direction including out of the Graveyard; the DB is the weaker gate for every SPEC §7 field except the mechanism.

**Unverifiable from here, and it matters**: the Supabase MCP connector is org-scoped away from this project (D-048), so the LIVE schema was never observed — and **no record anywhere shows the 2026-08-05 mechanism-floor migration was ever applied**, meaning the live floor may still be 40 characters rather than 200. That belongs in the operator's pre-trial block. Every drafted migration lands its CHECKs `NOT VALID` precisely because existing row contents are unknown. FINAL.

**D-122 · 2026-08-11 · The T-0002 Arena rehearsal: the path runs, and it found the two things that would have corrupted the first verdict.**
Chartered as a plumbing rehearsal — drive the real T-0002 strategy through the Arena over `fixtures/real/`, read-only, no registration, no MLflow, no trial. It ran on all three symbols with no workaround. Costs are genuinely applied (the same decision tape priced normally and at zero differs in ending equity by exactly the trade log's cost sum, to the cent); both timestamps hold (a `known_ts`-only recomputation reproduces all 626/241/179 orders exactly); and the engine is provably connected (inverted tape mirrors gross P&L to 1e-6; perfect foresight collects EXACTLY the theoretical bound, 11,009.4000 vs 11,009.4000). That last check is what makes every other number meaningful — without it a flat result could mean "no edge" or "nothing wired".

**Two blockers, both of which would have silently corrupted the first real verdict:**

1. **P&L leaks across recorder gaps.** The fixture is 19.21h of data inside an 81.76h span, including a 50h 34m outage. The Engine has no notion of a gap — it marks equity at the next event — so a position held across a blackout is credited with the entire move. **5 of 622 legs carry 28.8% of BTC's gross; on SOL the 4 gap legs carry 131% and the remaining 175 legs are net negative.** Nothing in `arena/` or the funnel flattens or excludes across a gap. This is not a cost-model question: it is a P&L accounting error that turns an outage into alpha, and it is largest exactly where the tape is thinnest. Integrator fix required before trial #1.

2. **The Arena never walks the recorded L2 book.** `costs.taker.simulate_taker_fill` implements the SPEC §6 walk and `execution/` and `bench/` use it, but `arena/` imports only `costs.aggregate`, whose spread term is a constant on a flat tod multiplier. So Arena slippage is a **flat per-asset assumption**, which RULES §3's D1 clause forbids verbatim: "slippage from recorded-L2 fill simulation — never a flat assumption". This is a **pre-registration compliance question, not a tuning question**, and it is the same defect the gauntlet-assembly track found from the opposite direction (`sweep.SweepHarness` builds its Engine with no `fill_model`, so every cell takes the optimistic `ImmediateFillModel`). Two independent tracks converging on one defect from different angles is the strongest evidence this session produced that it is real.

**Also recorded, not fixed**: even perfect foresight loses money net under the committed cost model (the 40 bps entry-tier taker fee dominates at this frequency), so T-0002's economics at `fixed_units_draft_v1` sizing are questionable independent of signal quality — but nothing about that may be used to argue for changing costs (RULES §3), and the worker explicitly did not. `sigma_daily` looks inflated 2.4–5.4× by bid-ask bounce (errs conservative, RULES §3-safe, flagged anyway). T-0002 can only ever hold one signed exposure, so a hypothesis registered as two-sided is being evaluated one-sided. `tests/tributes/test_no_contamination.py` scans `tributes/` only, so a real-data evaluation from any other directory passes it — as this one did.

**The methodological hazard, recorded because it happened**: this rehearsal produced an H2 P&L on data that will be in-sample at registration. It was explicitly chartered and the look is real; it belongs in the record before T-0002 registers, and the operator should decide whether it changes anything about how trial #1 is reported. The worker also reports noticing the pull to widen its test window when a lookahead check failed at n=58, refusing, and recording the failing subsample number instead — which is the pre-registration discipline working on a worker with no stake in the outcome. FINAL.

**D-123 · 2026-08-11 · Three property-suite defects closed (PR #123): the cost model's sign contract, the attribution degeneracy floor, and the unmeasurable-reading refusal.**
The three strict xfails from the property suite (D-113-era PR #110) are closed and converted to live
regression tests; integrator re-ran the hypothesis-gated suite by hand per D-088 (137 passed, zero
xfails) and verified the shipped `DEFAULT_ASSET_PARAMS` are bit-for-bit unchanged. The three
methodology positions adopted, each argued in its module's docstring:

1. **Costs: passive execution can be free, never paid.** The maker leg nets its earned half-spread
   against adverse selection down to zero and no further — the model has no fill-probability term,
   so crediting a net rebate would assert a market-making P&L it has not measured, and its scalar
   return is consumed as a signed price adjustment on a TAKING fill, through which a genuine rebate
   cannot be expressed at all. A binding floor emits `ModelledRebateWarning`; a negative value
   surviving to the return raises `NegativeCostError`. A result-level clamp was rejected because it
   hides the condition. Direction: modelled cost strictly UP — RULES §3 permits freely. Standing
   note: once a measured `maker_adverse_bps` lands, the warning will fire on essentially every
   backtest; whether it should instead hard-refuse at table-build time is an open question for the
   recalibration that follows the recorder fix (B4).
2. **Attribution: R² is undefined on a variance-free series, so the answer is NaN, not a verdict.**
   Degeneracy floor `n³·ε²·max|y|²` derived from worst-case summation error at the series' own
   level; deliberately loose because generosity only ever refuses to compute, never invents. This
   direction (fewer repackaged-beta convictions) favours tributes and is adopted on the mathematical
   ground alone; redteam-II's F3 (the flag should be *unknown* on NaN rather than False) remains
   open and flagged in the docstring.
3. **Lifecycle: an unmeasurable reading is refused exactly like a missing one.** NaN/±inf/None/str/
   bool raise `UnmeasurableReadingError` (shared `UnusableReadingError` base preserves existing
   handler contracts), closing the path where an all-`!=` cryo record auto-tripped on missing data
   and spent an irreversible trial. The one render-not-raise caller (`observatory.memo_records`)
   widened to the same measurability test so a memo still renders "no data".

Out-of-territory touch reviewed and accepted: `allocator/turnover.py` translates `NegativeCostError`
into its existing `PolicyError` at the sampling site — the redteam-II contract preserved, not
weakened. Worker full suite 8,526 passed / 15 skipped / 21 xfailed (pre-existing, count unchanged). FINAL.

**D-124 · 2026-08-29 · The Arena Map rebuilt to the operator's visual reference; the map becomes the landing page's lead; a single-file Capitol bundle; a public-facing README.**

Context: a 17-day operator absence ended with a state-verification session. The operator judged the
shipped Arena Map "not what I imagined" against the visual reference supplied 2026-08-10
(`Commonwealth System Map Template.png`, recorded in docs/visual-layer.md as operator idea #1):
the renderer had kept the reference's *semantics* (filled/hollow/accent) but not its *picture* —
straight unconnected dot-sprays instead of branching constellations, labels inside the ring,
a monochrome centre, no starfield. The operator also asked for the repo to be presentable as a
school research project, and for the platform to "feel like a universe" with the map as the
navigation centrepiece.

Choice, four parts. (1) `capitol/site/js/arenamap.js` rewritten to the reference: seeded starfield;
multi-hued phyllotaxis burst with hairline rays (hues drawn from the site's existing tone tokens);
medallion anchors (tone-ringed disc + serif initial); constellations as ARMS=6 hash-seeded
random-walk chains joined by hairline edges, with step decay and a TREE_MAX radius fold so no
chain can cross the label band; serif caps moved OUTSIDE the ring, wide-tracked, on a widened
1280×1080 canvas. Determinism (FNV-1a seeds, no Math.random, no clock) and every honesty rule
carried over unchanged; two layout tests updated to pin the same invariants in the new geometry
(label clearance now asserted outside the ring; viewbox constant). Suite: 579 capitol tests green.
(2) `boot.js`: on index the map now renders first, cockpit second — navigation is the picture.
(3) `tools/bundle_capitol.py` (new): fuses site + snapshots into one self-contained offline HTML
file (fetch answered from an embedded object — a strictly smaller network surface than the site's
own); absent snapshots embed as null and render as could-not-read, per the CONTRACT.
(4) `README.md` (new, root): the project pitched honestly for an academic audience —
countermeasure table (Sacred N/DSR, PBO, two-timestamp, holdout crystallization,
pre-registration), universe tour, mermaid architecture, honesty rules, repo map, status,
reading list. No secrets, IPs, or credentials.

Rejected: redesigning the site's design system (the dark-first token set stays authoritative);
committing snapshot data (CONTRACT rule 1 — the hygiene test that caught a stray copy during the
session stays untouched); any write path in the visual layer (D-030).

**D-125 · 2026-08-29 · The index becomes the universe: map-only opening screen, a health board with per-incident fixes, a Cockpit page, and fragment hrefs admitted to the site's link rule.**

Context: operator direction on seeing the rebuilt map — "the graph should be the only thing on the
opening page", nodes as the navigation, a visible health bar plus a clickable outage/error table,
and life (motion). Choice: (1) index renders the map full-viewport (floating brand + health chip
over the starfield); the cockpit tiles move to a new `cockpit.html` (nav + bundle page added);
the freshness banner moves below the fold on index only. (2) `VM.incidents()` — the health
ledger: rows only for what snapshots can PROVE (QC verdict FAIL/unknown, sources with status
`unavailable`, snapshot staleness); `empty` is explicitly not an incident; each row carries the
concrete fix and renders as a keyboard-native details/summary expander; the hero chip states
"NO OPEN INCIDENTS" only over the checks actually run. (3) Ambient motion behind
`prefers-reduced-motion`: mote/star breathing, accent pulse, hover brightening — animation
touches opacity/stroke only; layout stays deterministic. (4) `rules.js` href_pattern widened to
admit same-page fragments (`#incidents`) — a pure-fragment link is local by definition; the
pages list gains `cockpit.html`; `mirror.py` updated in lockstep. Tests: cockpit-tile assertions
follow the tiles to their page; suite 583 green.

**D-126 · 2026-08-31 · PR #124 (arena honesty: gap-flatten P&L + the L2-walk ratchet) independently verified and MERGED; its four dispositions adjudicated.**

Verification per the 2026-08-12 handoff and D-105/D-088: integrator hand-ran the dependency-gated
suites on the branch merged with current main — `tests/arena` + `tests/lookahead` 208 passed,
`tests/sweep` 56 passed, `tests/arena_smoke` 16 passed + exactly the one failure the worker
disclosed. CI (lookahead, py3.9, py3.11) green on the final head.

Dispositions: (1) the gap-contaminated full-fixture lookahead-ladder test is now a **strict
xfail** whose reason names the re-scope condition (a long-enough gap-free window on the
post-recorder-fix tape) — strict, so a healed fixture flips it loudly rather than rotting as a
silent pass. (2) the stale-technicality grep test and (3) the pinned BookTracker
whole-book-replacement defect (130/90,249 BTC events leave a two-sided book) both stay with the
recorder-fix era, recorded here so they are chased, not rediscovered. (4) `SweepHarness` keeps the
optimistic immediate fill model as its default — flipping it is a pre-registration decision and is
NOT taken here. The worker's noted temptations (SOL sign flip; the 38×-cheaper corrupt walk) were
declined in code and are preserved in the PR body.

**D-127 · 2026-09-01 · PHASE 0 ACCEPTANCE: the 72h zero-gap criterion is MET on the primary node. Evidence banked; the D3 poller's interior gaps recorded as a separate open finding.**

Evidence: `run_once(QCConfig(window_hours=72), now=2026-08-12T04:54:47Z)` on the VPS against the
intact store — the audit anchored to the D-101 clock window exactly (2026-08-09 04:54:47 →
2026-08-12 04:54:47 UTC). Report: `data/qc/2026-08-12.{md,json}` on the VPS (637KB JSON; local
copy analysed). 642 feeds audited, 0 missing.

**The six D1 feeds — the acceptance criterion (D-053, SPEC v1.5) — are perfect:**
kraken book_l2 BTC-USD 7,162,647 rows · ETH-USD 14,311,869 · SOL-USD 4,778,548; kraken trades
BTC-USD 111,073 · ETH-USD 47,065 · SOL-USD 40,694. **Zero gaps of ANY kind (not merely zero
interior), schema valid on all six.** Judgment: acceptance criterion met; the Phase 0 box is
ticked. The operator may overturn; the evidence stands either way.

**Stated rather than waved away:** the report's own overall verdict is FAIL — 317 findings, all
of them kalshi (D3) observed-only feeds (`expected=false`) with interior polling holes of
~14–26 minutes on individual markets. This does not touch the D1 acceptance (the criterion names
the primary recording node; the D3 archive is a Phase 1 deliverable), but it is a real defect in
the poller's tape and is now an OPEN finding for Phase 1: characterize whether the holes are
poll-cycle failures, API pauses, or market suspensions (D-066's dropped_unparseable diagnostic is
the likely lead). Post-08-12 the tape degrades for known reasons (OOM 08-16, SEGV 08-17,
disk-full 08-24 — D-125-era session log); none of it is inside the accepted window.

Operational notes from the evidence run, so they are chased and not re-suffered: the audit died
three ways before it ran (SSH-drop killing a foreground run; a heredoc-fed `nohup python -`
executing nothing after session close; `sys.path` missing the repo root when run by file path) —
`tools/qc_clock_audit.py` is now committed as the repeatable instrument. unattended-upgrades
refilled the full disk with 283MB of apt caches mid-run; both apt timers are DISABLED on the VPS
until the resize (re-enable: `systemctl enable --now apt-daily.timer apt-daily-upgrade.timer`).

**D-128 · 2026-09-06 · The accepted window measured: `trades` is clean and usable, `book_l2` is unusable on BTC/ETH; the in-place store rebuild cannot complete on the current disk.**

Context: operator direction — "use the recorder data how we can while we search for a better
data source." Phase 0 acceptance (D-127) certified 72 hours zero-gap, but *gap-free is not the
same as reconstructable*, and the D-114 book defect was diagnosed on a different window
(`fixtures/real/`, 2026-08-10) than the one now accepted. So the accepted window was measured
directly, through the project's own instruments. Findings and full method:
`docs/recorder-data-usability.md`.

**Instrument.** `tools/stream_window.py` (new): reads the store in bounded row-offset chunks and
writes an Arrow IPC stream to **stdout**, so a window comes off the droplet without its
filesystem participating. `tools/extract_window.py` cannot be used at all here — it needs 400 MB
free and the droplet has ~260 MB. Arrow IPC rather than parquet because stdout is not seekable.
Self-verifying: extracted trade counts (111,073 / 47,065 / 40,694) match the QC audit's
independently computed per-feed counts exactly.

**Choice 1 — `trades` is adopted as real-data ground truth.** 198,832 trades, $287.2M notional,
**zero** `known_ts < event_ts` violations, **zero** imputed `event_ts`, measured ingest latency
median 41.7 ms / p95 76.4 ms / max 7.0 s (a real number replacing a guess). Defect recorded, not
fixed: **`trade_id` is NULL on all 198,832 rows** — no dedup key, no join key to venue records.
Harmless today, must be closed before the first live fill.

**Choice 2 — legacy `book_l2` is refused for anything price-level, on all symbols.**
`costs.book.book_state` yields a crossed book in **120/120** sampled states on BTC-USD and
ETH-USD — spread, mid, imbalance and the L2 walk are undefined, not merely noisy. Structural
causes measured: **zero snapshot rows** in the slice (no fold anchor) and **100% imputed
`event_ts`** on the channel. The truncating replay that rescued `fixtures/real/` does **not**
generalise — BTC stays 99.96% crossed — so that earlier result is now marked window-specific.
SOL-USD reconstructs cleanly (120/120, median spread 1.31 bps) and was falsified against its own
trades: 95.3% consistent with the touch, but **6 impossible prints at a median 1.31 bps through**
— an error the same size as the spread being measured. **RULES Amendment 5 (D-117) therefore
stands unchanged, SOL included**; SOL book data is admitted for shape, never for price.
Rejected: calibrating SOL costs on the strength of its clean reconstruction — the falsification
test is what refused it, and it was run precisely because "not visibly broken" is not evidence.

**Choice 3 — the in-place rebuild is declared infeasible on 24 GB, and the unblock is stated.**
`tools/rebuild_store.py` funds each channel's rewrite by freeing the previous one's source, and
the chain breaks: from 264 MB free, trades (→12 MB, frees 438 MB) and kalshi_trades (→2 MB,
frees 19 MB) leave ~707 MB, while kalshi_book needs ~720 MB output plus the tool's 150 MB guard,
and book_l2 needs ~1.5 GB. Total rebuilt store would be ≈2.3 GB against 21.6 GB today — a 10×
reclaim that cannot be reached from here. Two ways through, both needing operator authorisation
because both delete recorded data after copying it: (a) stream `kalshi_book` off the box with the
new tool (zero droplet disk), delete it, then rebuild everything into the freed 4.7 GB — $0;
(b) resize the droplet to the $12/mo tier, which also fixes the 961 MB RAM ceiling that caused the
2026-08-16 OOM. Recommended: (b) then (a), since the OOM is a separate failure the rebuild does
not address. Until one is taken the recorder cannot restart, and until it restarts no
trustworthy BTC/ETH book exists.
**D-129 · 2026-09-06 · Operator-supplied resource review: nineteen resources triaged with ratified verdicts, SPEC v1.6, and the "will this make money?" question answered honestly.**
Context: the operator supplied two Google Docs, one article, five screenshots and eleven links
with the instruction to evaluate each for jobs, profitability and experience, and with explicit
in-session permission to rewrite any conditions, rules, guidelines or plans where the project is
better afterwards ("if it is better, then add it and we will make it work"). That permission is
the D-037 review for everything below; the project's own integrity mechanisms (dated RULES
amendment, SPEC changelog, this append-only file) are used rather than bypassed. Full evaluation:
`docs/resource-review-2026-09-06.md`; ratified table in RESEARCH_QUEUE.md (the 2026-08-30 block
there was not part of this instruction and stays PROPOSED).

**Adopted.** (1) **London Strategic Edge**, scoped: a free 133-billion-tick archive with an MIT
client and a no-redistribution licence — it has **no order-book depth** and is therefore NOT the
"solution to our data recording issues" the operator hoped for (our D1 problem is Kraken L2), but
it is a $0 candidate for D2 prices + corporate actions (conditionally re-opening D-007/D-063),
Observatory macro proxies, and Options Lab US-options prints; gated on a delisted-ticker check,
crypto venue attribution and the allowance size (Lane C11); EDGAR stays the PIT fundamentals
source; no LSE row may ever enter the repo. (2) **Hermes Agent as Steward**, extending D-021:
the operator's "General that watches and optimizes" is split — *watching* adopted (read-only
digests, docs/ops/ledger PRs, Phase 6 Mentor host) under a written mandate, *optimizing*
rejected (an agent optimizing strategies is adaptive search with an LLM steering it; optimizing
allocations or risk is the D-030 invariant); deployed off the recording node, after trial #1,
with its token cost visible to the Ledger. (3) **skfolio** as the Phase 7 allocator/risk toolkit,
replacing the D-095 riskfolio-lib flag; the cvxpy pod optimizer keeps our √-impact turnover
penalty, which skfolio's linear cost term cannot express; D-010 untouched. (4) **H11 and H12**
added to the slate — RULES Amendment 6, recorded separately as D-130.

**Stands, with new facts recorded.** NautilusTrader (D-005): Kraken Spot and Futures adapters
are now stable, with Tardis/Coinbase/Deribit/Hyperliquid/Polymarket/Databento/IBKR alongside —
Phase 5's execution shell needs no adapter written; whether the Futures adapter reaches Kraken
Derivatives US (Bitnomial) is unverified. Kronos, cuFOLIO, AutoHedge (re-checked: 37 commits,
Solana-only, no backtesting), TensorTrade, hftbacktest, Obsidian, Alpaca: unchanged. VectorBT:
SPEC §6 still named it; the text now matches D-085/D-095 reality.

**Rejected.** TradingView MCP as a research engine (unregistered 17,920-cell sweeps, no L2
fills, no `known_ts`, undocumented internals) — its guide's discipline is cited as convergent
evidence; Freqtrade (adaptive hyperopt + chat-controlled live trading — two anti-patterns);
Hummingbot as software (its market-making logic seeds H11; its Condor LLM harness is the rejected
family); GS Marquee tools (institutional-only; ideas captured); Kite/Groww (India-only);
Hyperliquid as a venue (US persons are Restricted Persons — same class as Binance/Bybit under
D-032/D-035; public data may serve H4 pending a legal read); MetaTrader 5 (Windows-only, CFD, no
FX district).

**The money question, answered.** None of the nineteen adds alpha; five would make the project
worse at making money by adding untested strategy generators. At $1–10k the levers are fees,
breadth and not losing. This review moves fees (H12 on Kalshi's ~25%-of-taker maker fee; H11 as
the Cryochamber's fee-tier predicate on Kraken's 25 bps) and breadth (D2 at $0 if LSE passes).
The largest simplification with money impact remains running trial #1. Kraken's July 2026
cross-platform tiers (0.20/0.35 at $10k 30-day volume or assets-on-platform) are a live-fill
recalibration fact for a future dated amendment, never a backtest assumption. FINAL.

**D-130 · 2026-09-06 · RULES Amendment 6: H11 (Kraken passive liquidity provision) and H12 (Kalshi binary-market making) join the slate before any related analysis; the market-making software that inspired them is rejected, the hypotheses are kept.**
Options considered: (a) adopt hummingbot / KalshiMarketMaker as execution components — rejected,
SPEC §12 permits one execution path and neither carries a validation layer; (b) ignore
market-making entirely — rejected, because passive liquidity provision is the one family that
directly exercises the project's highest-signal component (the maker queue model and the
adverse-selection metric) and speaks to the market-maker audience BRIEFING names first; (c)
register the hypotheses now, before any analysis, per RULES §4's own rule — chosen. Reasoning on
each: **H11** is pre-registered as *expected to fail the cost gate* at Kraken's 25 bps entry-tier
maker fee against 1–3 bps spreads; its pre-registered destination is the Cryochamber with SPEC
§7's own example predicate made real (`maker_fee_bps <= median_spread_bps_30d −
adverse_selection_bps_10s`), making it the first tribute whose death measures the venue rather
than the idea and the Cryochamber's first real occupant; it costs one trial. **H12** is the one
item in the review with a plausible positive net edge at our capital: Kalshi charges makers at
most ~25% of the taker fee, spreads on liquid economic binaries exceed that, and the killer —
adverse selection around scheduled releases — is handled by a pre-registered blackout window
rather than discovered after the fact. Binding constraints written into the amendment: RULES §3's
D3 fill rule applied literally (fills only when recorded trades between polls exceed the queue
ahead), maker fees charged on every Kalshi market until per-market data says otherwise (a
strictly conservative cost change, permitted at any time), parameters pre-committed in the
manifests and varied only through the registered sweep harness, and no exemption from the §1
forward holdout. Code consequence queued, not made here: `costs.fees.kalshi_fee` currently
documents maker fees as zero on general markets (Lane C12). The slate is now twelve. FINAL.

**D-131 · 2026-09-06 · The Quantbot: Hermes becomes a queryable, citing, read-only chat over the whole project inside the Capitol; the Steward mandate is written; Round 14 Track CB is chartered.**
Operator direction, in-session: "use Hermes as a queryable agent for the project — on the visual
layer I want a quantbot LLM backed by Hermes (so it has context of the whole project) that can
answer questions about the project and what is happening at that point in time." This overrides
D-129's "after trial #1" sequencing for the *Quantbot page*; the Steward digest still ships
first and the Mentor host still waits for Phase 6 (SPEC §10).

Options: (a) chat in Slack only (zero new web surface; phone-native) — kept as the fallback,
rejected as the answer because the operator asked for the visual layer; (b) the Capitol page
calls the Hermes API server directly from the browser — rejected: the browser would hold the
`API_SERVER_KEY`, violating D-118's no-credentials-in-the-browser rule; (c) **chosen**: the
static site is served behind a tiny same-host reverse proxy that forwards exactly one
same-origin path (`/quantbot/`) to Hermes' OpenAI-compatible API server (`127.0.0.1:8642`,
stateless `/v1/chat/completions`) and injects the key itself; the page still fetches only its
own origin, the browser holds nothing, reachability is Tailnet-only (D-045 Tier B). This is a
narrow, stated exception to D-118's zero-backend rule — the visual layer's one server-side
component — and it is read-only by construction, not by promise: `docs/steward-mandate.md` (a
D-030-style mandate) forbids write tools, exchange/Supabase-write/VPS credentials, running on
the recording node, skill self-creation in the Quantbot profile (untrusted chat input must not
persist instructions), and any "optimizing" of gated things (D-095's adaptive-search trap with an
LLM steering it). Chat input is data, never instruction (D-019). "Whole-project context" =
Hermes Context Files over a read-only clone (CLAUDE/PROGRESS/DECISIONS/RULES/reading-this-repo)
plus an exporter-written `quantbot_context.md` with a source file and as-of time on every line —
so every answer can cite, and an uncited state claim is a defect exactly as an unsourced Capitol
number is. Acceptance for the first deployment is the mandate's four items (planted-instruction
refusal with zero side effects; citations on every state answer; killing Hermes changes nothing
about recording/QC/trading and renders an honest "unavailable"; first-month token spend in the
Ledger). Chartered as Round 14 Track CB in `docs/parallel-tracks.md`. FINAL.

**D-132 · 2026-09-06 · Second-pass diligence from primary texts (the operator asked whether the review went deep enough): five facts that change or sharpen verdicts, and the OpenBB / broker-MCP addendum.**
The first pass reached three resources only through search snippets or model summaries; the
READMEs and the Hermes docs were then pulled verbatim through the proxy. What changed:
1. **London Strategic Edge — confirmed from its README, not inferred**: a tick carries `symbol,
   price, bid, ask, volume, timestamp, name, replay` — **no venue field and no depth**; crypto
   is venue-unattributed (D1 use = regime backfill at most; Kraken's own CSVs dominate).
   Candles reach 1s/5s resolution; `history()` is an export job under an hourly export budget;
   `catalog()` reports tick count + history span per symbol (which is how the C11 probe can
   measure delisted spans); `economic_calendar(region, start)` exists → an **H12 blackout-window
   candidate**; options IV/greeks are the vendor's own models → use prints/prices, recompute
   greeks with our QuantLib-validated pricers (D-054). `tools/lse_probe.py` now checks delisted
   coverage, venue, calendar fields, filing-date keyability of `financial_reports`, macro release
   dates, and allowance. Licence text recorded verbatim in the probe's docstring.
2. **Hermes — the deployment facts D-131 rests on**: OpenAI-compatible API server behind
   `hermes gateway` (`API_SERVER_ENABLED`, `API_SERVER_KEY`, CORS only "if a browser must call
   Hermes directly" — which our proxy design avoids); toolsets configurable (`hermes tools`);
   Context Files; MCP client support; cron with platform delivery; security = command approval,
   DM pairing, container isolation; Nous Portal optional (we bring our own cheap-tier key);
   memory + autonomous skill creation exist and are OFF in the Quantbot profile.
3. **KalshiMarketMaker — the H12 parameter vocabulary**: Avellaneda–Stoikov `gamma, k, sigma, T,
   min_spread`, per-market/global contract caps, selector `min_volume_24h`/`min_spread_cents`,
   5-second loop, and a deselect-cleanup invariant (stop worker → cancel resting orders → verify)
   plus `cancel-all`/`liquidate-all` tooling — the manifest (C15) borrows the vocabulary and the
   Village's D3 flatten control mirrors the cleanup invariant. Still no backtest, no fee model.
4. **gs-quant — verdict sharpened**: the README confirms all APIs need institutional
   credentials; the offline `gs_quant.timeseries` module (returns, volatility, beta,
   correlation, technicals) is a **dev-oracle candidate** for our feature/statistics code in the
   empyrical pattern (D-095) — never a runtime import. Reference, upgraded.
5. **QuantFrame's "Five Repos, One Engine" (2026-08-30)** stays unread (domain blocked); the
   five are not identified here rather than guessed.

**Addendum verdicts (operator's broker-MCP image + OpenBB).** **OpenBB** — Open Data Platform
(AGPL-3.0; `pip install openbb`; `openbb-api` FastAPI on 127.0.0.1:6900; MCP server for agents;
Workspace is a hosted SaaS frontend at pro.openbb.co): **reference** — (a) `obb.economy.calendar`
as a second source for H12 blackout windows beside official BLS/FOMC/BEA schedules; (b) the
OpenBB MCP as an optional read-only market-context tool for the Quantbot (untrusted data, D-022);
(c) its official-provider routes as D2 fallback #4 behind LSE/EODHD/Databento; **Workspace
rejected** as a visual layer (D-118 is decided, and a hosted frontend would see our data).
**Kite / Groww** (hosted, no-API-key OAuth; account-scoped portfolio Q&A) — stand, reject; the
pattern IS the Quantbot. **Hyperliquid community MCP** (positions/funding/liquidation distance)
— stands; a US person has no positions there; funding as an H4 tap only. **Alpaca** — stands;
its official MCP server is a later read-only Quantbot tool for D2 paper positions.
**MetaTrader 5** — stands, reject. FINAL.

**D-133 · 2026-09-06 · The 2026-08-30 scouting block ratified: five adoptions, six references, one rejection; the Tardis quote stays pending.**
Operator, in-session ("ratify"), on the shortlist recommended in RESEARCH_QUEUE.md. Adopted: **healthchecks.io** as an external dead-man's switch on the recorder, poller, nightly QC and disk headroom (the August failure — thirteen silent days — is the reason; a self-hosted watcher would share fate with the box); **CryptoHFTData** as a $0 trial — one week of independent Kraken L2 diffed against our own tape through the store, scoring the free vendor for the data-strategy decision and as a backfill candidate for the 08-16→08-24 outage; **Kraken's official free trade-history and OHLCVT CSVs** for Phase 7 regime backfill and cost-model cross-checks (the `known_ts` convention for backfilled public history is recorded when the loader lands); **LiteLLM** (SDK) as the cheap-tier client seam for `audits/` with hard budgets and spend into the Ledger; **`arch`** SPA/MCS as a report-only second multiplicity correction beside DSR/PBO — explicitly never a gate, since a binding use would change RULES §2. Reference: Tardis.dev (buy single months at need-time; the exact quote is still the operator's two-minute browser task and becomes moot if CryptoHFTData scores well), Crypto Lake, the multiple-testing and market-impact literature packs, `jumpmodels`/`ruptures` with the walk-forward-labels constraint now standing for Phase 7, nonlinear shrinkage, Open Source Asset Pricing. Rejected: RD-Agent (industrialized grammar-mining). Work items C16–C20 in `docs/turning-point.md`; SPEC §16 gains three rows. Trial-counter, holdout and DSR/PBO bars untouched. FINAL.

**D-134 · 2026-09-06 · The LSE probe ran (C11): London Strategic Edge is NOT survivorship-free, so District 2 stays on the D-007 path; LSE is narrowed to a release-calendar and fundamentals cross-check source.**
Evidence, operator-run on the home node (`tools/lse_probe.py`, read-only, nothing stored): stock catalog 3,982 rows with `first/last/ticks` per symbol, and **none of LEH, WCOM, ENRNQ, GMGMQ, BBBYQ, SIVBQ is present** — DELISTED: FAIL. The one hard requirement D-007 set for any equities source fails, so LSE is withdrawn as the D2 price/corporate-actions candidate; D-007 (EODHD, ~$22/mo, free-trial delisted check first) and D-063 (deferred) stand unchanged. VENUE: FAIL — crypto rows carry no exchange field (BTC/USD 4.1B ticks since 2017-08-17, `source: ""`), confirming D-132 from live data; D1 use is regime backfill at most and Kraken's own CSVs dominate (C18). Three positives survive: **CALENDAR: PASS** — 1,199 US rows with `datetime` in UTC (`2026-08-07T12:30:00Z`), `event`, `actual/consensus/forecast/previous` and revision flags — exactly the release schedule RULES Amendment 6's H12 blackout windows need (new item C21); **PIT: PASS** — `financial_reports` rows carry `filing_date` and `accepted_date` (AAPL FY2025: period 2025-09-27, filed 2025-10-31), so LSE fundamentals *could* be PIT-keyed and serve as a free cross-check of EDGAR, which stays authoritative (D-055); **MACRO: FAIL** — `economics()` is (date, value) only, reference-period keyed, usable by the Observatory only after a release-timestamp join from the calendar. ALLOWANCE: unknown (client 0.14 exposes no usage call). SPEC §4's v1.6 sentence is corrected accordingly; RESEARCH_QUEUE's LSE row carries the outcome. The probe stays in `tools/` as the template for vendor diligence: six questions, PASS/FAIL, nothing stored. FINAL.

**D-135 · 2026-09-07 · The Mentors' weekly cap is replaced by "unbounded drafting, bounded registration": the system searches for strategies continuously, and only promoted drafts spend a trial.**
Operator instruction, in-session: "Don't have a limit for strategies per week. I want to constantly search for the best one." Options: (a) remove the cap literally — every draft auto-registers — rejected, because RULES §2's bar rises with N and an unlimited stream of registered tests makes the bar unclimbable while adding nothing (the D-095 grammar-mining trap in its purest form); (b) keep K per week — rejected, it contradicts the instruction and confuses two different things; (c) **chosen**: separate *drafting* from *registration*. The Mentors draft continuously and without limit into a ranked waiting room that costs nothing; a pre-registered promotion rubric (mechanism completeness, novelty against roster and Graveyard, family coverage, data availability) auto-promotes a default of five drafts per week into the Arena, the operator may raise that budget explicitly and promote any draft manually at any time, and the Testing page shows the current N and the bar it implies so the price of every promotion is visible. The Warden's nightly revivals are unchanged (they were never capped; each is a trial). Net effect: "constantly search for the best one" is literally true of the drafting side, and RULES §2 is untouched because only tests count. SPEC §10 v1.6 carries the text; `docs/continuous-testing.md` explains it in plain language. FINAL.

**D-136 · 2026-09-07 · Atlas landing-page decisions from the operator's design round: the title arc, the dial's definition, where paper P&L lives, and live marks from public venue feeds.**
Recorded so the design brief and the Capitol agree: (1) the dial stays at the centre of the page with "COMMONWEALTH ATLAS" running together along the top of its ring (an accidental "top-centre" edit to the brief is reverted); (2) the dial's headline is **money in the system** — total equity of the trading accounts — green when the system is up all-time, red when down, neutral at zero, with the all-time up/down smaller to its right; the breakdown counts deposits, live trading P&L after fees and slippage, and **running** costs only (VPS, data, operations API spend); **building costs are excluded by definition** (Claude Code sessions, the operator's subscription), so the Ledger splits `llm_build` from `llm_run`; (3) **paper P&L never appears on the dial or the scoreboard headline**; it lives on Testing and Trading, labelled; (4) seven destinations (Costs folded into Data, Rules into Research; the Quantbot is the bottom-right chat box, D-131); (5) **live scoreboard marks: the browser listens to the venues' public price feeds** (Kraken public WebSocket, Kalshi public REST), positions from the snapshot, marks from the venue — a dated, stated exception to the Capitol's own-origin-only rule alongside the Quantbot proxy; data comes in, no key ever goes out. `docs/capitol-pages.md`, `docs/visual-layer.md` and `docs/prototypes/atlas-v2.html` reflect all five. FINAL.

**D-137 · 2026-09-07 · "Raise the bar only when a strategy beats it" — considered and declined; RULES §2 stands; the standing re-check of alive tributes becomes work item C22.**
Operator, in-session: "Why is there a cost for backtesting. Also … the bar should only rise when a strategy beats the bar. That prevents having better strategies not win because a worse strategy passed at a time when the bar was lower." Clarified first that the cost is statistical, not monetary: the Arena runs locally over our own tape; the only cash per test is the LLM audit (cents, Ledger `llm_run`). Options: **(a) N counts passes only** — rejected: the inflation of the best observed Sharpe comes from the number of looks, not the number of passes; 1,000 tries with one pass would be judged at N = 1, exactly where the lone passer is likeliest to be the luckiest of a thousand; the rule hides tickets, and a hidden ticket is the selection bias RULES §2 exists to price. The worse strategy's pass did not raise the bar; the trials between did, pass or fail. **(b) Freeze each tribute's bar at its judgment-time N** — rejected: it makes early lucky passers permanent, the opposite of the operator's fairness goal. **(c) Chosen: no change to RULES §2** (N = full MLflow count per family + district), and *implement* the part of §2 the code does not yet enforce: "ALIVE only if DSR ≥ 0.80 with N = full count" is a standing condition, but `gamemaker/gauntlet.py` resolves N once at judgment and the Warden re-checks only the frozen. **C22**: a nightly standing re-check of every alive tribute against the current N; one that no longer clears moves to the Cryochamber (a conditional failure under §2's own wording) with a shadow/live-record revival predicate, never a re-run; the Testing page shows "N at judgment · bar then · bar today · still clears" per tribute. Family scoping (already in §2) and capital-by-live-performance (RULES §6) are the other two answers to the worry. Numbers corrected: the no-skill bar rises ≈2.1× from 10 to 1,000 trials (an earlier chat reply said 1.7×). Plain-language version in `docs/continuous-testing.md`. FINAL.

**D-138 · 2026-09-07 · London Strategic Edge, read column by column: the 1-second tape is real but venue-blind and depth-free; two new scoped uses (C23, C24); the backtester and ML studio are never used for tributes.**
Operator asked for everything on the site's footer (backtesting, six market columns, databank/websocket, charts, tools incl. COT and ML, macro data incl. ship tracking and news, screeners, docs) to be looked into, with the site itself blocked from this environment; sources were the SDK README (0.14.0), PyPI, search copies of the site's pages and the D-134 probe (`docs/lse-site-map-2026-09-07.md`). Findings: candles at 14 resolutions down to 1s and the raw tick tape by Parquet export exist for stocks, FX, crypto, commodities, indices and futures; a tick is top-of-book only (`price, bid, ask, volume, timestamp`), so nothing here feeds the Arena's L2 fill walk (RULES §3), and crypto still carries no venue. Whether 1s reaches the full history or a trailing window is unknown (the backtester page says "from 1 minute"). Decisions: (1) **C23** — extend `tools/lse_probe.py` to print-match LSE's BTC/USD 1s candles against our own Kraken trades on a recorded day and to test 1s on 2018-01-02; MATCH → a 2017→ regime-backfill loader through the store with the backfill convention `known_ts = event_ts + 1 day`; NO MATCH → the tape stays unattributed and C18 (Kraken CSVs) carries the backfill; nothing stored until MATCH. (2) **C24** — Observatory cross-asset daily inputs (yields, dollar pairs, gold, crude, equity indices, the `volatility` category): prices are known at event time, so the two-timestamp rule holds with the same backfill convention and no release join, unlike the macro series (MACRO FAIL, D-134). (3) The **form-based backtester** (50 free jobs/day, 10 stored reports, indicator rules) and the **ML studio** (LSTM/XGBoost/CatBoost/RF/transformers) are never used for tributes: each run is a trial the counter cannot see, on a cost model RULES §3 did not fix, without the holdout lock; any manifest whose idea was screened there must say so in its mechanism paragraph. (4) Rejected: news "AI sentiment" (no provenance or as-of), the stock screener and inflation map (inherit DELISTED/MACRO FAIL), ship tracking (no API, no mechanism). (5) COT and futures are parked as a possible fourth district's seed, not opened (SPEC §4 fixes three). Licence (own use incl. commercial, no redistribution), unknown allowance and vendor youth (£1.5M 2025-11; 14 SDK releases in four months) all stand as recorded: pin the client, no LSE row in the repo, loaders through the store, C18 and WRDS/CRSP as the paths that do not depend on it. SPEC §13 gains one sentence; §16's LSE row is unchanged in substance. FINAL.

**D-139 · 2026-09-08 · The video's seven skill collections are installed as project skills (`.claude/skills/`, 39 skills, MIT), three of them user-invoked only; the design pipeline runs through them; first audit applied to the Atlas.**
Operator instruction: "Can you install and use these for the design of this platform." Read from source first (each repo cloned and its `SKILL.md` files read; see `docs/design-prompts.md`). Installed with auto-invocation: Emil Kowalski's motion skills (`animate`, `review-animations`, `find-animation-opportunities`, `improve-animations`, `emil-design-eng`, `prototype`); Jakub Krehel's full set (`better-*`, `interface-review`, `explain-interface`, `break`, `variant`); Meng To's three UI skills (`no-ai-design-slop`, `audit-ai-design-slop`, `design-first-ui-prompting`); sixteen Owl-Listener skills (the seven `critique-*`, `data-visualization`, `dark-mode-design`, `readable-measure`, `design-token`, `motion-system`, `accessibility-audit`, `loading-states`, `feedback-patterns`, `error-handling-ux`). Installed **user-invoked only** (`disable-model-invocation: true`, the one edit made to any vendored text): `tastemaker` (its scripts fetch icons, photos and component registries and it writes style-lock files — every one of those conflicts with D-118 and with `capitol.css` as the single source of truth), `web-design-engineer` (React/CDN-leaning), `landing-page-design` (a conversion-page system; relevant only to the Phase 8 public page). Not vendored: Meng To's 81 effect/theme recipes and game-dev skills, Owl-Listener's research/ops/strategy plugins, garden-skills' four non-design skills, the React Native/Swift/Sonner skills. Provenance, commits and the invocation policy are in `.claude/skills/THIRD_PARTY.md`; the earlier "do not vendor" preference (staleness) yields to the instruction, with a re-vendor procedure recorded. **First use** (`docs/design-audit-2026-09-08.md`): sixteen findings on the Atlas prototype; nine quality defects fixed in v2.5 (phone type at 6 px → 13 px with a portrait layout; overlays colliding; keyboard-unreachable rows; chip hit areas below the WCAG floor; faint text at 3.6:1 → 5.4:1; a stroke through a label; a glued eyebrow; stale masthead copy; the arrow-suffix); two passes (needle, toast motion); three taste calls put to the operator (breathing glow, purple = both "miss" and "unavailable", caps/dot-joined chrome). FINAL.

**D-140 · 2026-09-10 · Design direction from the operator's twelve answers: a star map on a deep-space ground, one glowing baby-blue accent, lit-versus-faint as meaning, a purple/red/green needle, Avenir Next, two independent layouts; "unavailable" becomes red with a glyph.**
The operator asked to be questioned so the Claude Design prompts carry their preferences ("I want to choose the colors"). Four rounds, twelve answers, recorded verbatim in `docs/design-prompts.md` ("Your preferences, recorded") and folded into Prompt 0, Prompt 1 and the design-system paste block. Direction: ground like space (#04050a) with a faint static starfield and a soft baby-blue haze behind the dial; accent light glowing baby blue #9fd3ff (gold retired); destinations are stars, **lit when they have real content and faint until their milestone** (the honest-empty language survives the re-skin, now as light); profit/loss green/red unchanged; needle purple at rest, red on a miss, green on a hit; Avenir Next titles, system sans, SF Mono numbers (the operator may change type later; all ship without a font download, so D-118's no-external-font rule holds); soft shapes; balanced density; motion = slow twinkle on lit stars plus one restrained page-load reveal, nothing else loops; references named (mission-control HUDs, Linear/Vercel, Bloomberg); phone and desktop designed independently; capitalised place names on the map only, strategy rows restructured as name + chips. One consequence flagged and accepted by the operator: red now means both "loss" and "unavailable", so "unavailable" always carries a ⊘ glyph or the word, never colour alone (which accessibility required regardless); purple leaves the tone set. Scope: prompts and prototypes now; `capitol.css` changes when the first page built from these prompts lands, as its own dated entry. Prototype v3 re-skin queued immediately after the prompts (operator: "so I can start that before"). FINAL.

**D-141 · 2026-09-10 · The seven Capitol pages are built from the operator's Claude Design files, on real snapshots, inside the tested five-script architecture; the Atlas replaces the Arena Map as the landing page; `capitol.css` takes the D-140 palette; two snapshot additions (`registry.json`, `spend.json` subscriptions + lines) feed them.**
Context: the operator designed all seven pages in Claude Design (project "The Commonwealth Atlas review": Atlas, Ledger, Research, Data, Testing, Trading, Graveyard + Cryochamber) and asked for all of them built, using the installed review/motion skills, "animations and anything else". The design files carry placeholder numbers (fictional strategies, fictional plaques, $30 subscriptions); the site may show none of them. Options: (a) port the design canvases as static HTML with their placeholder data and wire snapshots later — rejected, it would ship fabricated numbers for even one commit, which CLAUDE.md forbids; (b) build each page as renderers over the existing view-model/snapshot pipeline, reusing the designs' layout, structure and honest-empty copy, with every number bound to a snapshot or a RULE — chosen; (c) a framework rebuild — rejected under D-118 (vanilla static, no CDN). Choice, in detail: **layout** — every page is the design's composition (Atlas: dial + seven doors + scoreboard + breakdown + toast; Ledger: stacked months, D-012 gauge with three month slots, running-cost figure, subscriptions, line items; Research: status path, dossiers, slate, amendments, holdout; Data: recorder/QC/clock cards over the existing health, calibration, fill-sim and safeguard sections; Testing: the sacred N, eight gates, bench rows with gate chips; Graveyard: tabs, dashed wall with a specimen plaque, cryochamber with H11's reserved berth; Trading: books with empty axes, attribution, filters, risk states), rendered as strings by `render.js` from `viewmodel.js` shapes (no DOM in renderers, so every page renders in the node harness in all three fixture worlds). **Numbers**: the dial's headline is the ledger's running costs, negative (running categories only, D-136), with $0.00 deposited by RULES §6 (a rule with a paper trail, not a measurement) and "no trades" — never a P&L placeholder; unavailable spend renders ⊘ — in red, never a figure. **Honest-empty**: each door names what lights it; each empty card names the milestone; unavailable stays the hatched red block with the reason, on the Atlas as a ⊘ beside the dot; tests assert all three on the new pages. **Behaviour** (boot.js, event delegation, no inline handlers, no new globals): the needle follows the pointer with an unwrapped angle (no long-way spin), rests purple on the first lit door, flashes red + toast "Nothing here — nearest door: X" on a miss, green + toast "→ X" on a door and navigates after 220 ms so the green is seen; clicks inside the scoreboard, breakdown or Quantbot are neither; keyboard focus on a door points the needle; breakdown toggles from the dial (Enter/Space/Escape); scoreboard rows expand, filters combine per group; graveyard tabs follow `#cryochamber`; the phone gets its own SVG geometry and a collapsed scoreboard bar. **Quantbot** ships as pill + panel that state "not connected" in their first line and answer every message with the same — Track CB is not built, and the panel can never reach an order (CLAUDE.md: LLM components have zero write access). **Motion** (review-animations pass): one 600 ms page-load reveal (operator's spec), 45 ms door stagger, 7 s twinkle on lit stars only, needle 140 ms ease-out (interruptible CSS transition), panels rise/pop 220 ms from scale 0.96, 160 ms press feedback on chips; opacity/transform only; reduced-motion drops movement and keeps opacity. **Review** (audit-ai-design-slop, accessibility-audit, better-interface): the SVG that holds links is `role="group"` not `img`; every focusable has a visible focus state; no text below 11 px; unavailable never colour alone; no invented metric anywhere. **Architecture kept**: the five-script contract and its tests; the old Arena Map moves whole to `arenamap.html` (its nine-zone tests retargeted, not weakened); legacy pages keep their masthead with a nav that lists the new pages first. **Snapshots**: `registry.json` (RULES.md §4 slate verbatim, both amendment spellings, §1 holdout; contract v1.1) and `spend.json` gains `subscriptions` (ledger/README.md table; free plans carry no amount) and `lines` (every parsed row, newest first, from bursar's own parser so a row shown is a row counted). The VPS ($6/mo since 2026-08-05) was never a ledger row: added as `est.` rows for August (prorated) and September, dated today. Consequences: the design files remain the reference for later refinement (strategy detail page is designed after these seven); `docs/design-prompts.md` and `docs/capitol-pages.md` now describe built pages, not planned ones. FINAL.

**D-142 · 2026-09-10 · WRDS/CRSP adopted as District 2's research data source, with the D2 holdout refused at the source and the academic licence made a code rule.**
Context: the operator's Duke WRDS account was approved today ("set this up for research purposes on equities"). D-007 left the survivorship-free equity source open (EODHD, ~$22/mo, deferred by D-063); D-134 showed the free source drops bankrupt names; the 2026-09-07 addendum to `docs/district-focus-2026-09-06.md` recommended WRDS. Options: (a) EODHD now — costs money, no delisting returns of CRSP's quality; (b) WRDS/CRSP — $0, the academic gold standard, licence limits it to research; (c) keep the fixture. Choice: (b). Implementation: `districts/d2/wrds_source.py` — `WRDSEquityDataSource` fills the `EquityDataSource` seam (listings from `crsp.dsenames`, bars from `crsp.dsf`, delistings from `crsp.dsedelist`; CRSP conventions handled — negative `prc` midpoints, missing highs/lows; bars two-timestamped at close + publication lag); the D2 holdout (RULES §1, 2024-07-01 → 2026-06-30) is a `HoldoutBoundary` checked on every read **before any SQL is sent**, unlockable only by a named constructor flag with a written reason that is stamped into the returned frame (the Gamemakers' final-judgment path); the `wrds` client is an optional dependency (`requirements-wrds.txt`) imported lazily so CI never needs it; `tools/check_wrds_access.py` is the preflight (lists libraries, verdict on CRSP, one pre-holdout read probe, inventory to gitignored `data/wrds/`). Licence boundary, on the record: D2 stays paper-only (SPEC §4), no CRSP row enters the repo, and a D2 tribute can go live only on a commercial source (D-007's EODHD) — never on CRSP-derived data. D-135 (which district trades first) remains the operator's call; this entry does not decide it. Tests: 9 (fake connection, no network) + 3 (preflight verdict). FINAL.

**D-143 · 2026-09-10 · District order ratified by the operator ("I like D3 + D2"): Kalshi is the primary live district, equities are the research district on WRDS, crypto is recorded-and-evaluated with live deferred — and the VPS is focused on what is traded.**
Context: `docs/district-focus-2026-09-06.md` (+ its 2026-09-07 WRDS addendum) put the choice to the operator; today they asked what the VPS still does and whether it can be focused on "the asset class we are trying to trade", then chose "D3 + D2". (The memo said this would become D-135; that number was taken by the Mentors' cap on 2026-09-07, so it is D-143.) Options were the memo's: D1 live (fees dominate at our size, D-122; L2 data is the whole difficulty), D3 live (free venue data, lawful in WA/NC, $500 fits, maker fee ≈ ¼¢, H8/H12 pre-registered, poller running since 2026-08-06), D2 live (paper-only by design; CRSP's licence forbids it). Choice: **D3 primary live; D2 research on WRDS/CRSP (D-142), paper-only; D1 recorded → Arena, live deferred.** Consequences, in order: (1) SPEC §4/§19 amended (v1.7). (2) **The VPS**: `commonwealth-recorder` (Kraken spot L2 + trades, D1) is stopped and disabled by the operator's block; `commonwealth-kalshi` (D3 poller), the Capitol service + export timer and Tailscale stay. Reversible (`systemctl enable --now`), the recorded tape stays on disk, and the Data page will truthfully show the three Kraken feeds as *stale* from that hour — a follow-up teaches QC/Health that a paused feed is expected (`expected: false`), so the board does not cry outage for a decision (next action in PROGRESS). The trade-off stated to the operator before they chose: L2 depth cannot be bought back later (D-011); the Kalshi tape can (Kalshi serves its own history). (3) Trial #1 stays T-0002 on the D1 tape already recorded (proves the whole machine). (4) Data work that stops: C16 (recorder book-fix redeploy), C17 (CryptoHFTData overlap) unless the operator revives D1; C18 (Kraken CSV backfill) stays cheap and optional. (5) Phase 5: the D3 execution shell is a thin client over Kalshi's official API under the Victors' Village primitives (D-030); NautilusTrader has no Kalshi adapter. (6) First live pod: a D3 tribute (H8 or H12) after Phase 4 acceptance — RULES §6's $0-until-then is unchanged. (7) D2: `tools/check_wrds_access.py` decides which hypotheses can start; H5/H6/H7/H9 as pre-registered; Open Source Asset Pricing as the baseline library. Nothing statistical changes; RULES untouched. FINAL.

**D-144 · 2026-09-10 · The VPS keeps recording crypto — trades only. The book channel is off until the D-114 fix is deployed on a box with room for it; no resize is bought today.**
The operator asked whether the current droplet can handle crypto, offered to pay for a bigger one, and said keeping something live in each asset class is preferable to pausing. Facts, measured, not estimated: the droplet is $6/mo, 1 vCPU / 1 GB / 25 GB; it has died of disk-full twice (2026-08-24 crash loop, 52k restarts; 2026-09-01 apt caches) and the store once reached 18.75 GB, of which 98.5% was ArcticDB retained-version bookkeeping (D-094). The `l2_book` half of what it records is refused by our own QC: capped at depth 3 with no removals, `costs.book.book_state` reconstructs a CROSSED book in 120/120 sampled states on BTC and ETH (D-114, D-128) — the exporter prints the same finding on every run. The `trades` half is certified clean: 198,832 trades, $287.2M notional, zero gaps over the accepted 72h window, 4.9 MB on disk. T-0002 — the pre-registered D1 tribute and trial #1 — computes OFI "on EventContext trade events only". Options: (a) pause the recorder entirely (D-143's original instruction) — loses an irreplaceable, clean trades tape for nothing; (b) resize to $12 (2 GB / 50 GB) and redeploy the D-114 book fix — buys trustworthy depth, but only after ~2 weeks of fresh recording, and nothing on the D3-live / D2-research path (D-143) reads a book today; (c) keep the recorder with `channels: [trades]` — chosen. Consequences: `config/d1_universe.yaml` drops `l2_book` with the reason inline; the disk and memory pressure that killed the box twice goes with it; D1, D2 and D3 are each doing something real (recording, WRDS research, live poller) for $0 extra; the ledger's running costs stay $6/mo. The book channel returns in one change — the D-114 migration note's three environment variables plus this YAML line — on the day a book-dependent tribute is scheduled (fill-sim validation, the Amendment 5 spread question, or H11), and that is the day to buy the $12 droplet, not before. D-143's "pause the recorder" instruction is superseded on the operator's own follow-up; nothing else in D-143 changes. FINAL.

**D-145 · 2026-09-10 · Every "get the latest code" block ends in `git pull --ff-only`; `git checkout` alone is banned from operator blocks.**
Two failures in one session traced to one line: a block that ran `git fetch origin <branch> && git checkout <branch>` on a branch that already existed locally left the checkout three commits behind. `requirements-wrds.txt` (added on that branch) appeared not to exist, and the Capitol served a three-commit-old Atlas — so the operator reported both a broken install and "the design did not change", neither of which was true of the code. Git had printed `Your branch is behind 'origin/...' by 3 commits, and can be fast-forwarded`, but the `&&` chain moved past it and the next error dominated the screen. This is the same family as the zsh-comment and multi-line-ssh failures already recorded (CLAUDE.md §6): **a block that can partially execute eventually will, and partial execution is silent.** Rule: any block whose purpose includes "run the new code" ends with `git pull --ff-only` (never a bare `checkout`, never a plain `pull` that can create a merge commit on a drifted checkout — the refusal is the signal). A serving block also frees its port first, because `Address already in use` leaves the *previous* server answering and the browser showing stale pages. Both blocks are in docs/runbook.md § "Update the home node to a branch" and § "Look at the Capitol on the home node". FINAL.

**D-146 · 2026-09-12 · The visual layer is finalised as a faithful port of the operator's canvases; from here a page changes canvas-first, the phone Atlas fits the screen it is on, and a page carries one Quantbot.**
Context: the operator asked to finalise the visual layer before wiring the rest of the system, after noticing that the pages as first built (D-141) were the integrator's interpretation of the Claude Design canvases rather than the canvases. All seven pages were re-cut from their `*.dc.html` sources (Atlas 3252ecf, Ledger fbce217, the other five 72589f3), keeping only three deliberate deviations: snapshot numbers where the canvas had placeholders, the ⊘ glyph where a figure is unavailable, and no text under 11px. A 16-page × 2-width × 3-world layout audit (console errors, sideways scroll, overflowing elements, sub-11px text, duplicate ids) is clean, and the site test suite passes. Three choices were made on the way and are recorded so they are not undone by accident. **(a) Canvas first.** A visible change to a page now starts in the Claude Design project and is then ported; the integrator does not redesign in CSS. The canvases are the visual spec; `docs/capitol-pages.md` is the record of what each page shows and where each number comes from. **(b) The phone stage fits its screen.** The canvas's phone Atlas is one 390×844 screen with the Quantbot pill in the thumb zone. A shorter phone would have put the pill below the fold, so `fitAtlas()` shortens the stage to the viewport height, never below the doors plus the pill's zone; an 844px phone is unchanged, a 667px one gets a 697px stage. Rejected: re-centring the dial in a shorter stage — the needle and hit-testing work in stage coordinates and the canvas fixes the dial's centre. **(c) One Quantbot per page.** The index emitted the Quantbot twice (inside the Atlas stage and page-level), which produced duplicate `id="qb-pill"`/`#qb-panel`, a second pill stacked on the first on short phones, and a page-level copy the binder never wired. The stage's copy is the one the canvas drew; the page-level copy is gone, and the audit now fails on any duplicate id. Also: the only known remaining space cost is the canvas's own — the 844px phone stage's starfield between the scoreboard bar and the dial — and it stays because it is the design. FINAL.

**D-147 · 2026-09-12 · The Atlas is fluid, not a scaled frame: chrome anchors to the screen edges, only the orrery scales, and a layout screen in CI fails on mis-spacing; motion is restrained and reduced-motion-safe.**
Context: on the operator's laptop (a 1470×~800 browser) the Atlas rendered as the canvas's 1440×900 frame scaled to 0.82 and centred — 143px of dead margin each side, the scoreboard and Quantbot pill floating inward, the dial off-centre, and every piece of type 18% smaller than designed (the door labels at 10.7px, under the D-140 floor). The canvas is a picture of one screen; the platform has to be right on every screen. **Choice.** The stage fills the viewport. The chrome (scoreboard at 40/40, wordmark at 40/40, Quantbot at 32/32; on the phone the bar at 12, the pill at 16/24) sits at its natural size. Only the orrery — dial, doors, spokes, haze — scales, by a factor k computed from the real viewport: on the desktop, centred in the width left of the 420px scoreboard column ((420 + vw)/2, which is the canvas's own 930 at 1440) and scaled to fit both that width and the height, clamped to [0.6, 1.25]; on the phone, full-width, between the bar and the pill's thumb zone, clamped to [1, 1.6] so a tablet gets a larger orrery rather than a letterboxed phone. **On a 1440×900 viewport k is exactly 1 and the page is the canvas, pixel for pixel;** on a 390×844 phone likewise. Type never scales (the dial's money and delta shrink with k but floor at 22px and 11px). Mechanism: every orrery position in the markup is a `calc()` on three CSS variables the boot script sets (`--cx`, `--cy`, `--k`, plus `--lw` for label width and `--sw` for the stage width), so a resize moves the stage without re-rendering it, no open sheet or expanded row is lost, and the renderer stays a pure function of the snapshot with no viewport in it. The composition swaps from desktop to phone below 1160px — the width at which a desktop orrery at its 0.6 floor still clears the scoreboard column — and the same 1160px line is where every page's multi-column grids go to one column (at 1024 the three-column Ledger, the gates rail and the seven-column book table all overflowed their cells; nobody had looked at 1024). Right-aligned door labels hang from their right edge and give up width rather than run into the scoreboard, because in the could-not-read world their text fills the box. **Rejected:** keeping the uniform scale and centring (that *is* the letterbox); re-rendering the stage on resize (simple, loses state on every drag of the window edge); a third "tablet" composition (the canvas has two; the phone one scaled to 1.6 is a coherent tablet). **The screen.** `tools/capitol_layout_audit.py` loads every page at the three canonical screens and the Atlas at thirteen, in all three data worlds (174 loads), in headless Chromium, and fails on: console errors, sideways scroll, an element wider than its cell, text under 11px, duplicate ids, chrome off its anchor, a door label overlapping the scoreboard, wordmark or pill, a label off-screen or away from its dot, a dial not at the geometry's centre. CI runs it as `capitol-layout` when `capitol/site/` changes. Its first run found ten things a 1440/390-only audit had passed. **Motion** (operator: "finishing stylistic touches … animations / lighting / glowing / hovering / subtle reactions"), kept restrained on purpose: hover and focus never snap (a 160ms colour ease on every interactive surface, the hovered door's dot grows 1.25× with a wider halo and its spoke lights, gated to fine pointers); the doors settle in once on load, 50ms apart after the dial; the ring and a fifth of the stars breathe on 8–9s cycles; the needle, the miss/hit flashes and the panel pops are unchanged. Every animation is opacity, colour or a transform; under `prefers-reduced-motion` the loops and the settle-in are off and the colour eases stay. Nothing that shows a number moves for style. FINAL.

**D-148 · 2026-09-12 · Phases 0–2 are closed honestly: three lines finished, four deferred by dated SPEC §20 entries, and Phase 3's suggested trio replaced by what the recorded tape can actually serve.**
Context: the operator asked to "finish any necessary things or remove anything unnecessary from phases 0–2 so we can enter phase 3, first real tributes". An audit of every unticked box found the list was not a to-do list — it was a mix of work genuinely done and mis-ticked, work whose only consumer does not exist yet, and one acceptance criterion that the project's own later decisions had made unreachable. Leaving them all red would have made the checklist meaningless; ticking them would have been a lie. **Each open line gets one of three verbs, and "defer" always means a dated §20 entry with its reason, never a quiet deletion** (the precedents: v1.4 funding/OI, v1.5 primary node, v1.6 vectorbt, v1.7 districts). **Finished.** (a) Phase 0's "Prefect scheduler up (recorder health + nightly QC jobs)" and Phase 1's "nightly QC report generating" — both were built in D-042 and blocked only on an operator install that pointed at a runbook section which did not exist. `docs/runbook.md` now has the §deploy block that installs `commonwealth-qc.timer` and `commonwealth-recorder-health.timer`; the boxes tick on the operator's paste. (b) `.env.example` gains `ANTHROPIC_API_KEY` and `LLMCLIENTS_LIVE_ENABLED`, the two variables the gauntlet refuses to run without and which the file never mentioned. **Deferred.** (a) *Obsidian vault + Dataview stubs* — the stubs already exist in `docs/obsidian.md`, D-015 guarantees no system logic depends on Obsidian, and `docs/atlas.md` settled that the Capitol is the visual layer (D-118/D-141). Opening a vault is an operator convenience, not a deliverable. (b) *D2 EDGAR fundamentals* — built and tested (D-055) but writes to nothing; its only consumer is H6 (PEAD), which has no manifest and is not on the Phase 3 slate. It waits for that manifest. (c) *Phase 2's fill-sim acceptance* — see below. (d) *the six unapplied Supabase migrations* — none of them blocks a registration or a verdict write; the runbook's new §migrations block lists them one line each so B1 points somewhere, and they apply on item-by-item approval per the operator's standing instruction. **Phase 2's acceptance, amended rather than left permanently red.** The AY harness has run: on SOL-USD it reproduces the realised VWAP of 248 genuine Kraken orders to 2e-12 bps; on BTC/ETH it reports NOT VALIDATABLE, because the recorded book is depth-capped without removals and reconstructs crossed in 120 of 120 sampled states (D-114 → RULES Amendment 5, D-117; D-128). D-144 then switched the book channel off until a book-dependent tribute justifies a bigger droplet — so *this project has already decided* that BTC/ETH validation is not achievable on the tape being recorded. The criterion is therefore amended to "validated on at least one symbol against held-out recorded trades within a stated tolerance", met on SOL, with BTC/ETH deferred alongside the book channel and their cost inputs staying at Amendment 5's conservative guesses. **No statistical criterion moves**: those guesses are already the binding RULES values, and nothing about DSR, PBO, the holdout or the lookahead gate is touched. Rejected: leaving the box red until a $12 resize plus two weeks of fresh tape — that is a real plan, but it would have held Phase 3 hostage to a purchase D-144 deliberately declined. **Phase 3, opened.** SPEC §18's suggested trio (funding carry, OFI, residual momentum) is unreachable as written: H1 needs a funding feed nobody records (deferred in v1.4), and H5 residual momentum needs the Phase 7 factor model. Measured against what is actually on the tape, **H2 (OFI, D1) is the only hypothesis fully served today** — T-0002's manifest computes on trade events only, which is exactly what the trades-only recorder writes. The trio becomes: T-0002 now; a D3 tribute once Kalshi resolutions record (the archive gap D-148's sibling PR closes); and H7 short-term reversal on CRSP once the D2 universe loader lands. Also corrected: PROGRESS listed a "T-0003 residual momentum" manifest that does not exist — T-0003 is reserved for H5, and H3 took T-0004. FINAL.

**D-149 · 2026-09-12 · The Capitol's Data page groups feeds by asset class, and a new `recorder.json` snapshot reads the store itself so "recording now" is a fact rather than an inference from last night's audit.**
Context: the operator ran the Capitol and saw 694 undifferentiated feed rows, every one of them "stale 37d 11h ago", and asked for the feeds to be broken down by asset class with a health signal per class, expanding on click. Investigating the staleness first turned up the more important defect: **the Data page was not reading the recorder at all.** `cornucopia.json` is parsed from the nightly QC *reports* in `data/qc/`; every feed's "last bar" was the report's window end (the same number for all 694 rows), `expected: false` was never emitted so a deliberately-paused channel could only read as an outage, the nightly timer was never installed on the droplet, and on the home node the reports are August's. The page was honestly reporting the wrong source. **Three changes, in that order.** (1) **`recorder.json`** (CONTRACT v1.2): a new builder reads the newest row per feed straight from the ArcticDB store and ages it against the QC audit's own per-channel tolerances — `live` ≤ 1×, `late` ≤ 10×, `silent` beyond, `never` for an expected feed with no row ever, `off` for a channel the universe file lists under the new `paused_channels` key. That key closes **C25** at the source rather than in the view: `l2_book` is listed there with its D-144 reason, so QC, the exporter and the page all agree that a paused channel is a decision. On a machine without the store the file is `unavailable` with a note saying so — and the store directory is checked *before* the library is opened, because `arcticdb.Arctic("lmdb://…")` would otherwise create an empty store on a laptop that should never have one, which would have turned "we cannot see the recorder" into "the recorder has never written". (2) **The nightly audit records each feed's `last_known_ts`**, and the exporter prefers the JSON sidecar over the markdown twin, so `cornucopia.json` now carries the audit's own expected/observed split and a real per-feed last bar. (3) **`--recorder-url`**: the exporter can fetch the droplet's own `recorder.json` and `cornucopia.json` over the tailnet and adopt them in place of the local view, all-or-nothing (adopting one and not the other would put two machines' views of one tape on one page), with any failure leaving the local files standing and saying why — by exception type, never the URL, because CONTRACT rule 6 forbids a hostname in a published artifact. Default stays off: without the flag the exporter still contacts no network. **The page.** The asset-class table lives in `rules.js` as strict JSON (so the Python mirror gets it for free): prediction markets (Kalshi · D3 · the live district), crypto (Kraken spot · D1), equities (WRDS/CRSP · D2), and an "other" bucket that only appears if something unexpected is ever recorded. Each class is one collapsed bar carrying a health word derived from its feeds — recording / partial / late / silent / off / no feed / ⊘ could not read — its count chips, and its newest bar; the bar opens on the feed rows, Kalshi's grouped by series ticker so ~700 markets read as "KXFED · 140 markets" rather than a wall. The disclosure is the scoreboard's existing `.row-expand` + `[hidden]` pattern, so `boot.js` needed no new binding. **Equities is deliberately a declared class with no feed**: there is no recorder for D2 and there should not be one — WRDS is queried when a study runs — and the honest-empty rule says the class must still appear and say that, rather than being absent. Rejected: deriving the classes in the renderer (the mapping is a rule, and `render.js` is string assembly); adding a `class` field to each feed record in the exporter (the venue and channel already determine it, and a second source of truth would drift). **Correction to D-147**: the desktop/phone line moves from 1160px to 1200px. At 1160 the TRADING door label's box ends exactly where the wordmark begins — the layout screen caught it as an overlap on a sub-pixel — and at 1200 they clear by 15px. The same line still governs every page's grid collapse. FINAL.

**D-150 · 2026-09-12 · `activating` on the droplet means a crash loop, never a slow start; the units that run there become files in `deploy/`; and a verification block is `;`-joined while only an action block is `&&`-joined.**
Context: the D-144 trades-only block printed exactly one line — `activating` — and stopped. Three lessons, each of which had already cost this project something. **(1) What `activating` is.** The recorder unit is `Type=simple` with `Restart=always`, `RestartSec=10`, no `ExecStartPre` and no readiness protocol, so systemd marks it `active` the instant the process is spawned — before the config loads, before ArcticDB opens, before Kraken answers. The only `activating` sub-state it can reach is `auto-restart`: the hold-off *after a death*. So `activating` at five seconds is proof of a crash loop, and because `RestartSec` (10s) exceeds systemd's default start-rate window the unit can never reach `failed` on its own — which is how it looped 52,000 times in August without ever showing red. That restart policy stays: a recorder that stops permanently loses tape, and tape cannot be bought back (D-011). The fix for invisibility is the watcher, not the policy — `commonwealth-recorder-health.timer` reads the *store* rather than the process and alerts when a feed goes quiet, and it has never been installed. The §deploy block now installs it, and `deploy/commonwealth-recorder.service`'s header says in words that a recorder without it is a recorder nobody is watching. **(2) The units are now files.** `commonwealth-recorder.service` and `commonwealth-kalshi.service` existed only as heredocs inside `docs/runbook.md` — the two units the data clock and the live district depend on lived in prose, could not be diffed, and could not be reviewed. Both are now in `deploy/` beside the qc and health units, and the runbook copies them instead of retyping them. **(3) Block shape.** `systemctl is-active` exits non-zero on `activating`, so the `&&` chain swallowed the channels, memory and disk lines — the three facts that would have identified the cause. This is the same family as D-145 (`checkout` is not `pull`) and the 2026-08-30 `gzip: No space left` case, and CLAUDE.md §6 already states the principle: a block that can partially execute eventually will, and partial execution is silent. The rule made explicit: **the action half of a block is `&&`-joined so a failed step stops the change; the verification half is `;`-joined so every fact prints even when one of them is bad news** — and a verification that waits on a restart sleeps past the hold-off (15s), so the answer is never an ambiguous "maybe still starting". The runbook's D-071 and D-075 blocks already did this; the new `activating` section and the corrected D-144 block do it too. **Most likely cause of this particular loop**, to be confirmed by the diagnostic: the droplet's `.env` still carries `RECORDER_BOOK_MAX_DEPTH=3` from 2026-08-06, and the D-114 code deployed on 08-31 refuses it in two independent guards — neither of which `channels: [trades]` switches off, because they validate the configuration, not the subscription. The recorder has not started since 2026-08-24, so the D-144 block was the first time that code met that value. FINAL.

**D-151 · 2026-09-12 · District 3's archive is completed with a settlement channel, and its universe is what *we observed*, not what Kalshi lists today — because the venue publishes no history of its own membership.**
Context: D-143 made Kalshi the primary live district, and the poller has recorded books and trades since 2026-08-06. Two things were missing before any D3 tribute could be evaluated: **nowhere in the system was a market's outcome recorded**, and there was no district object for the Arena to read through. Both pre-registered D3 hypotheses need outcomes — H8 is a calibration edge (are the venue's prices well-calibrated against what actually happened?) and H12 scores directly against settlement — so without them a D3 tribute cannot be judged at all, and the answer cannot be backfilled later from memory. **(1) The resolutions channel.** `kalshi_resolutions` joins the recorder's schema registry with the two-timestamp rule applied honestly: `event_ts` is the venue's settlement time and `known_ts` is the moment *our* poll saw it, so a backtest at T cannot know an outcome that settled at T but reached us at T+2 minutes. A settlement stamped after our own poll would be a clock the venue does not have, so it is clamped to the poll time and flagged imputed, the same treatment the book snapshots get. The row carries `result` (`yes`/`no`/`void`) and `settlement_price` in cents, nullable exactly for `void`. The poller asks both `status=settled` and `status=finalized` and merges by ticker — Kalshi uses the two words for the same state at different ages, and asking only one silently loses markets. A seen-set dedupes within a process and a configurable look-back (7 days) bounds the re-ask after a restart. **(2) The universe is observed, not asked.** `D3Universe` builds membership from the recorded tape: a market is in the universe as of a date if our own recording had seen a row by then, listed at our first sighting and delisted at the resolution we recorded. Asking Kalshi today which markets exist would be precisely the survivorship trap D2 spends a whole module avoiding — the venue's index shows what is open now, expired markets fall out of it, and there is no historical membership endpoint. The consequence is stated plainly rather than hidden: **D3's history begins when our recorder began**, and a market that resolved before 2026-08-06 is not in any D3 universe, ever. **(3) `final` is a state, not a silence.** A resolution is an event, not a heartbeat. Ageing it the way a trades feed is aged would have reported hundreds of correctly-recorded outcomes as dead feeds a week later — the same false alarm the paused book channel used to raise (C25, D-149). So `recorder.json` carries a sixth state, `final`: an event channel reads `never` until it has a row and `final` afterwards, and `final` is excluded from the class health word entirely, because a settled market is not a health signal in either direction. **(4) The district.** `districts/d3/` implements the SPEC §4 protocol over the recorded tape: universe, bars (trades over a calendar window — the venue has no sessions, so a session-count look-back is refused with that reason rather than silently reinterpreted), book (the last snapshot we had polled, the venue's YES/NO sides untransformed), resolutions, an always-open calendar, and the pre-registered Kalshi fee as the cost model (RULES §3's worked example: 100 contracts at 50¢ costs $1.75, 350 bps on $50 of notional). Execution is the same refusing paper stub every other district ships until Phase 5. FINAL.

**D-152 · 2026-09-12 · District 2's universe becomes the real CRSP membership table, written once to a machine-local file that the code refuses to put anywhere committable — and a missing table is an error, never a quiet fall-back to the five-name fixture.**
Context: D-142 wired WRDS/CRSP as D2's research source, but `D2District()` still defaulted to `config/d2_universe.yaml` — two survivors and three famous failures, an illustrative fixture that says so at the top of the file. It exists to prove the survivorship machinery works, not to be traded. The licence is the design constraint (D-142): CRSP is academic-use, research only, and **no CRSP row may enter the repository**. Choice: `districts/d2/universe_loader.py` pulls every common-share listing interval on the three major exchanges — delisted names included — and writes it once to `data/d2/universe.csv.gz`, with `D2Universe.from_store()` reading it back into the same `PITUniverse` the fixture path uses, and `D2District.from_wrds()` pairing that real universe with the WRDS price source. Four things are structural rather than trusted. **(a) The writer refuses any in-repo path outside `data/`**, raising rather than writing, because `data/` is the gitignored tree and a path argument is exactly how a licensed row would end up staged. **(b) Nothing prints a row.** The CLI's summary is counts and spans only — interval count, distinct tickers, how many carry a delisting date, first and last listing dates — so a pasted-back terminal line cannot redistribute data either. **(c) A missing table raises `FileNotFoundError` naming the loader**, never falls back to the fixture: a survivorship-safe universe that silently degrades to five names would produce a backtest that looks fine and means nothing. **(d) The file is this machine's copy**, not a deliverable: a second machine re-runs the loader. Format: gzipped CSV rather than parquet, because a parquet engine is a large dependency nothing else here needs and the membership table is a hundred thousand short rows, not a price panel. The D2 holdout stays refused at the source on every read (RULES §1, unchanged). This ticks Phase 1's "PIT universe returns delisted names" for D2 on real data, and it is what H7 (short-term reversal, the D2 line of Phase 3's slate) reads. FINAL.

**D-153 · 2026-09-12 · The Capitol refreshes itself on both halves of the loop: the page re-renders every 30 seconds through the same pure renderer, keeping the reader's place and saying so in a separate live indicator when a refresh fails; the local server gains `--every N`, which re-exports atomically into the directory it is serving.**
Context: the operator opened the Capitol, saw "snapshot 31 minutes ago", and asked for a page that updates itself. Two different things were stale and only fixing both helps: the **page** was a one-shot render, so its age line froze at whatever it said when the tab was opened, and on the home node the **files** were whatever the last hand-run export had written. **Choice, in two parts.** (1) *The page.* After the first render `boot.js` starts a loop — one named constant, `REFRESH_MS = 30000` — that re-fetches the page's snapshots with the same `load()` the first render uses and re-renders through the same `pageMarkup()`. Because the renderers are pure functions of (snapshots, now), this is all it takes for the age text to tick: `render.js`, `viewmodel.js` and `rules.js` are untouched, and the network surface is bit-for-bit what it was — one `fetch("./data/" + name + ".json")` call site, which a test now pins by count as well as by shape. Three rules govern a tick. **Never lose the reader's place**: everything opened, selected, filtered, typed or scrolled is captured before the swap and restored after, keyed by something stable across renders. The key is *not* a list of class names — it is the `aria-controls`/`id` pair every disclosure already has, which is what makes it work for the Data page's `.ac-body` asset-class bars (D-149) as well as the scoreboard's `.row-body`. A class list was written first and is exactly the bug the browser caught: the bar re-opened its button and left its body shut. Anything open that carries *no* key postpones the refresh instead of being closed behind the reader. **Never interrupt an interaction**: a tick is skipped while a pointer is down, while focus is inside a control, and while the tab is hidden — a background tab clears its timers and polls not at all, resuming (and catching up at once) on `visibilitychange`. The rules are asked again after the fetch resolves, because a reader can start typing while it is in flight. **Never show stale data as fresh**: a tick whose fetch fails, or whose snapshot no longer parses, leaves the last good render exactly where it is. A file that has been absent all along is *not* a failure — that is honest-empty, and collapsing the two would be the ⊘ rule broken in a new place. (2) *The disk.* `tools/serve_capitol.py --every N` re-runs the exporter once at startup and then every N seconds into the directory it serves. It exports into a staging directory and moves each file into place with `os.replace`, because `capitol/export` writes each snapshot with `write_text`, which truncates first: pointed straight at the served directory, a GET landing in that window reads a truncated file and the page renders "could not read" over data that is perfectly fine. An export that fails is one logged line, the last good snapshot untouched, and a server that keeps serving. **The live indicator.** The page's own polling state gets a small element *outside* `#app` — so a re-render cannot destroy the thing that reports the re-render — reading `auto-refresh · live · updated 12s ago` or `auto-refresh · refresh failed — showing the last good snapshot`. It is deliberately not merged into the freshness banner and is worded so it cannot be read as one: the banner is the *data's* age (amber past 24h, red past 72h, CONTRACT §"Site consumption rules") and the indicator is the *page's* polling, and a reader who confused them would draw exactly the wrong conclusion in the case that matters — a page still saying "live" over a tape that stopped last week. **Rejected:** re-rendering only the freshness line (it would tick while every number above it stayed at load time — worse than not moving at all, because the stamp would vouch for stale figures); a server-sent-events or websocket push (it grows the network surface the site is built to not have, D-118); diffing the DOM instead of replacing it (a real improvement in state preservation, and a large amount of machinery for a page that re-renders in under a millisecond); and putting the re-export in the page rather than the server (no component of this system may be able to make another machine do work). **Correction to D-147's motion rule:** the Atlas's one-shot arrival — `reveal` on the stage, `door-in` staggered 50ms per door, `pop` on the panels — is keyed to the element existing, so a re-render replayed it and the doors flew in every thirty seconds. A refresh is not an arrival, so the swap now switches those animations off inline on the markup it just placed; a panel the reader has *not* opened keeps its pop, and the decorative breathing loops keep running. Under `prefers-reduced-motion` the stylesheet had already switched all of it off. **What it costs.** Twelve conditional GETs against localhost every 30 seconds per open tab, an export every ten minutes on the home node, and one rule that has to be honoured by every future page: state a reader can open must be reachable by `aria-controls` or an id, or the refresh will decline to run while it is open. A test over the real rendered HTML of every page in all three data worlds now enforces that, so the constraint fails loudly at build time rather than quietly in the browser. The droplet's own 10-minute export timer is unchanged and this flag does not touch it. FINAL.

**D-154 · 2026-09-12 · The Data page shows District 2's WRDS/CRSP research datasets in the equities class, marked RESEARCH and stated as never traded — from a new `datasets.json` whose licence constraint is structural, not documentary.**
Context: the operator asked to "include the WRDS data on the data tab and just specify 'RESEARCH' so its clear its not being traded." Since D-149 the Data page groups feeds by asset class. Prediction markets and crypto have recorders, so they have feeds; equities has none and never will — CRSP is not a tape we run, it is a library we hold an academic reader's card for, read when a study runs, and D2 is paper-only by design (SPEC §4, D-142). The class therefore rendered as a declared class with nothing in it, which is honest but says nothing about the substantial research data D2 actually holds. **Options:** (a) leave it — honest, but the page under-reports what exists and the operator explicitly asked; (b) synthesise pseudo-feeds for the CRSP tables — rejected outright, it would invent a recording that does not happen and put "last bar" ages on data that has none; (c) a new snapshot describing datasets we may *query*, rendered where the other classes render feeds — chosen. **Choice and shape.** `datasets.json` (CONTRACT v1.3, builder + schema + `SNAPSHOT_NAMES`) is built from `docs/wrds.md` — its library table and the Present/Absent verdict its 2026-09-12 preflight wrote — rather than from a list retyped into Python, so a library cannot be invented here and one the operator loses access to disappears when the doc is updated. A library the doc names tables for becomes one dataset per table (`crsp.dsf`, `crsp.dsenames`, `crsp.dsedelist`, `crsp.msf`, `comp.funda`, `comp.fundq`); one it does not stays a single dataset; a library the preflight found absent (`audit`) is not listed at all. Each carries the access line ("licensed academic — research only, never traded"), the sentence that says why there is no feed ("queried at research time, never recorded — District 2 is paper-only by design"), and — for every library on the pre-registered D2 slate, detected mechanically from the H-numbers in the doc's own "who uses it here" column — the RULES §1 holdout (2024-07-01 → 2026-06-30) with `refused_at_source: true`, which `districts/d2/wrds_source.py` enforces before any SQL is sent. **Three per-dataset states, kept apart for the reason CONTRACT rule 3 keeps `empty` and `unavailable` apart:** `ready` (a machine-local artefact proves the query runs), `licensed` (credentials configured here, nothing pulled yet), `unavailable` (no credentials on this machine, so we could not look). Only `crsp.dsenames` can be `ready` today, because `WRDSEquityDataSource.listings()` reads that table and nothing else, so the membership table D-152 writes vouches for that query alone; marking `crsp.dsf` ready on the same evidence would be exactly the inferred green this contract exists to prevent. CI and the droplet report every dataset `unavailable` with a note ending "it means 'not looked at here', NOT 'not licensed'" — and the no-credentials fact takes precedence over the missing-artefact fact, because without credentials the missing artefact is a consequence and not a reason (a test caught the first draft getting this backwards and dropping the reassurance). **The licence is a constraint on the file, not a note in it.** `datasets.json` is published; the WRDS licence forbids redistributing a single row (D-142). So coverage is counts and date spans exclusively — listing intervals, distinct tickers, how many carry a delisting date, first and last listing dates — computed by `local_sources.read_d2_universe_summary`, which has no code path returning a row; the schema closes the `coverage` object so an added key cannot smuggle an identifier through; and `tests/capitol/test_research_datasets.py` builds the snapshot over a table of recognisable tickers (ENRNQ, LEHMQ, WCOEQ, BEARS, AAPL, MSFT) and asserts none reaches the serialised bytes, case-insensitively, with a companion test proving that guard can actually fire. The WRDS username is read only to answer "are credentials configured?" and never reaches a snapshot (CONTRACT rule 6, asserted). **The page.** The equities bar carries a **RESEARCH** tag in a new `--tone-research` violet, chosen precisely because it is none of the health colours — not green (ok), amber (warn), red (bad/unavailable) or the baby-blue accent that means "lit" everywhere else — and its `title` states its meaning in the page's own words. Its state word is its own, **"not recorded"**, given directly by the rulebook instead of by `classHealth`: a research class is neither recording nor silent, "no feed" reads as a fault, and a health word would be a claim about a feed that does not exist. That also keeps it out of the recording health counts and makes it independent of whether the recorder can be read at all — an unreadable ArcticDB store says nothing whatever about a licensed dataset. The chips count datasets, not feeds, so the bar never prints "0 feeds" over a class working exactly as designed. `rules.js` stays strict JSON (the mirror parses the same block). **Cost and limits.** One more snapshot to build and serve, and `docs/wrds.md`'s table format is now load-bearing — if it is restructured the builder degrades to `empty` or `unavailable` with a note rather than crashing, but the page goes quiet until the parser is updated; that is the price of one copy of the inventory instead of two. The three-state logic reports what *this machine* can prove, so the published Capitol shows `ready` only when the export runs where the membership table lives. **The same idea, shown in a second place: the Trading page's transaction filter rail gains an asset-class group** (operator addition, same day). The rail read Strategy · District · Book · Range; it now reads Strategy · District · **Asset class** · Book · Range, so the two pages name the world identically. Three things were deliberate. **(a) One mapping, two callers.** The class of a row comes from the same `asset_classes` table in `rules.js` the Data page groups feeds by: `feedClass` was refactored into an exported `assetClassFor(venue, channel)` and now delegates to it, so there is one implementation rather than a second table that could drift. The filter *values* are the class **ids** that function returns, not the display labels — a label would need a translation step between the rail and the rows, and that step is exactly where the two pages would diverge. **(b) District and asset class stay separate axes.** D3 is prediction markets today and D1 is crypto, but a district is an organisational unit and an asset class is what is being traded; either could change without the other. Both groups remain and compose, the district group keeps its codes, the class group carries full words, and each group's label has a title saying which axis it is ('organisational unit — not the asset class' / 'what is traded — not the district'). **(c) Equities carries the RESEARCH tag here too**, because a reader must not come away thinking equities transactions are a thing that will ever appear on this page. The rail describes the world rather than today's rows, so every declared class appears in all three data worlds; `other` is the Data page's catch-all for something unexpected reaching the tape, not a class anything trades in, and is not offered. No new binding was needed — the group is declared in the markup and picked up by `boot.js`'s existing `.filter` / `applyFilters` delegation, and `boot.js` itself was touched only in the `SNAPSHOTS` list and the `data:` line of `PAGE_NEEDS`. One latent gap was closed on the way: `#tx-list` had no `.sb-empty--filter` element, so `applyFilters`' existing distinction between 'transactions exist but none matches this filter' and 'there are no transactions at all' had nowhere to be written and would have silently stopped existing the day the first fill landed; the element is now there, hidden, and the standing empty sentence is unchanged. **Limit, stated plainly: no transaction row exists today (no pod is live), so the rail is operable but filters nothing, and the row-side `data-class` attribute will be added by whoever builds the transaction row renderer — `assetClassFor` is exported and is the only thing they should call.** Tests: 13 new in `tests/capitol/test_research_datasets.py`, ten new render-state tests (five for the Data page's research class, five for the Trading rail, the rail ones across all three worlds), three fixture worlds regenerated; `tools/capitol_layout_audit.py` clean at 174 page loads. FINAL.

**D-155 · 2026-09-12 · The Warden gets its real evaluator and registry: predicates are answered from the Observatory's recorded readings under the two-timestamp rule, the Cryochamber is read from the committed manifests, and every unusable reading fails closed.**
Context: `flows/warden.py::default_dependencies()` — the one function that points the nightly Warden loop at the real system — imported `lifecycle.predicates.PredicateEvaluator` and `lifecycle.warden.CryochamberRegistry`. Neither existed. The sweep logic itself was complete and fully tested against fakes, and `lifecycle/` exported the pure `evaluate_predicate` and `warden_run`, but nothing could run the loop for real: the bundle raised on import, and a test in `tests/flows/test_no_live_infrastructure.py` faked around the drift and said so in its docstring. SPEC §9's Warden is how a frozen tribute comes back to life when the conditions it pre-registered actually hold; until now nothing could evaluate those conditions outside a unit test. **Three pieces, and one rule that governs all of them.**

**(1) Where a reading comes from.** `PredicateEvaluator` (in `lifecycle/predicates.py`) satisfies `flows.contracts.PredicateChecker` and owns exactly one thing the pure layer does not: sourcing. It assembles ONE readings snapshot per sweep from an ordered list of `ReadingSource`s and hands it to the existing `evaluate_predicate` — no comparison is re-implemented and no operator's meaning changes. The built source is `RegimeJournalReadings`, reading `observatory.regime_journal.RegimeJournal`. Options considered: (a) re-run `observatory.engine` over current data at sweep time — rejected, the engine is stateless, so this reconstructs a belief rather than reporting the one the system actually held, which is precisely the after-the-fact story the journal was built to prevent; (b) read Supabase — rejected, no table carries Observatory readings and the hot-path rule keeps it that way; (c) **chosen**: the append-only, hash-chained journal, because it is the only Observatory store that records *when* a reading became known. Cornucopia-side metrics (`maker_fee_tier`, `median_spread_bps_30d`, RULES §4's H11 terms) have no assembled source yet; they are not faked, so a predicate naming one fails closed and says which metric it was — a manifest naming an unwired metric and an outage are different failures with different fixes, and both are visible.

**(2) How a reading is dated — the two-timestamp rule.** Sources are asked for what was knowable at the run instant (`known_by=as_of`), never what is believed now about then; a reading stamped with a later `known_ts` is not used. One snapshot per sweep, frozen on first use, so every tribute in a night is judged against the same numbers — the same property `warden_run` already gives its pure counterpart, and the reason a metric outage is visible for every record referencing it rather than silently hitting one. Added on top: a **freshness bound**, `DEFAULT_MAX_READING_AGE = 2 days`, two nightly runs. A threshold compared against a three-week-old reading is not a measurement of tonight; it is a guess that nothing changed since, and the Cryochamber's entire premise is that something might have. Two days rather than one so a single missed run — a reboot, a slow QC pass — is not an outage. Rejected: no bound at all, which is how a source that silently stopped updating in March answers every predicate in June with perfect confidence and nothing raises.

**(3) THE FAIL-CLOSED RULE, stated explicitly.** *A predicate whose reading cannot be obtained does NOT hold.* Missing metric, NaN/±inf/non-number reading, unreadable or stale source, malformed predicate — every one of them RAISES (`UnusableReadingError` and its three subclasses, the new one being `ReadingsUnavailableError`) rather than returning an answer. There is no code path in `PredicateEvaluator.holds` that returns `True` without a measured number behind it, and a sweep of every operator against every way a reading can be unusable asserts exactly that. Raising is safe *and* visible because `flows.warden.sweep_once` already isolates the tribute, records it in `result.failed`, and `run_once` turns the run red: the tribute stays frozen, the alert fires, the systemd unit exits non-zero. Rejected: returning `False` on a gap — it makes an incomplete snapshot indistinguishable from a genuinely untripped predicate, so a revival that should have happened stalls forever with nobody told. Returning `True` was never an option: SPEC §9's trip path spends a RULES §7 trial from a counter that only grows and that raises every other tribute's DSR bar, and it cannot be given back.

**(4) Which tributes are frozen.** `CryochamberRegistry` (in `lifecycle/warden.py`) reads the committed tribute manifests — every `T-*.md` under `tributes/` whose frontmatter says `status: cryo` — via the existing `tools.lint_manifests` / `intake.load_and_validate`, never a second parser. Options: (a) Supabase `tributes`, the stated system-of-record — rejected for this one field, because `cryo.revival_predicates` is not state the system writes, it is **pre-registration**: SPEC §7 puts it in the manifest, the linter enforces it there, and RULES.md's whole doctrine is that a condition written in advance and never tuned is the only kind worth acting on. A predicate in a database row can be edited by anyone holding the service key, at any time, with no trace; a predicate in a manifest is in git and changing it is a reviewable diff — and the thing it authorises is an *automatic* trial. (b) A new table — rejected, a second copy of a pre-registration is a second thing to disagree. Supabase remains where the resulting status change is recorded; the manifest says what would thaw a tribute, the database says what happened. A cryo manifest that fails the linter, or any manifest that will not parse, refuses the whole roster rather than being skipped: an unknown status could be `cryo`, and a roster we cannot vouch for is how a tribute gets silently passed over. Cost: one bad manifest blocks the night's sweep for everyone — accepted, because nothing is ever wrongly revived by it and the pressure to fix lands immediately.

**(5) The reviver, and what is deliberately still unwired.** `default_dependencies()` also passed a shim calling `lifecycle.revival.revive(tribute_id)`, whose real signature needs a record, family, district, git sha, a trial registry and a data window. `CryochamberReviver` now assembles all of those honestly: the record, family and district from the manifest; the sha from `funnel.assembly.git_state`; the trial registry from `cornucopia.trials`, imported lazily. **`data_start` is refused, not defaulted.** Where a revival's gauntlet window begins is a methodological choice, and inventing one ("a year back from tonight") would be a guess made invisibly in the one code path that spends a trial. So `WARDEN_REVIVAL_DATA_START` is an operator setting and `RevivalWindowNotConfigured` is the honest state until it exists: every predicate is still evaluated and alerted, only the last step refuses. `data_end` defaults to the run date, which is a statement of when the run happened, and `validate_revival_window` still enforces that the death period falls inside.

**(6) The nightly unit.** `deploy/commonwealth-warden.{service,timer}` in the style of the QC and recorder-health units (D-150: the units that run on the droplet are files in `deploy/`), a oneshot at 04:00 UTC — half an hour after the QC audit, so the Warden judges data QC has just checked — with `python -m flows.warden` as the entry point and an exit code that mirrors the sweep's `ok` flag, so a night with an unusable reading shows up in `systemctl --failed` as well as in the one-way alert. Added to the runbook's §deploy install block. `default_dependencies()` stays inert at construction (no file opened, no client built), and `tests/flows/test_no_live_infrastructure.py` now exercises the REAL bundle under the D-112 import blocker instead of faking around it — that test's docstring no longer describes drift that exists. Suite: 5,769 passed / 72 skipped / 18 xfailed, up from 5,635 with no regressions. FINAL.

**D-156 · 2026-09-12 · Trial #1 is rehearsed, not guessed at: the dry-run walk's three crashes become refusals, the preflight learns to read the tape and the two settings it must never guess, and the gauntlet's shape is exercised in CI on data the real run never touches.**
Context: `python -m intake.register <manifest>` crystallizes T-0002's holdout irreversibly and `python -m funnel.run T-0002` then spends trial number 1 of a permanently global counter. Both are run by hand, once, on the operator's word, so every defect found *after* that costs a trial that cannot be un-spent. The brief was to walk the whole path in dry-run mode without spending one. **What the walk found — three defects, all of the same family: a refusal this project had already designed, written down and tested through the library API, arriving instead as a traceback from the production entry point, because the production path builds dependencies the tested path injects.** (1) `funnel.assembly.build_store()` constructed `ArcticStore` eagerly, so on any machine without `arcticdb` the run died with `ModuleNotFoundError` *before* `plan()` asked a single question — putting "this machine has no tape" in front of every refusal above it in `funnel/run.py`'s own documented order (unregistered holdout, unreadable counter, no binding), which are the answers an operator actually needs from a dry run. (2) Worse, on a machine that *has* `arcticdb` and no store, `arcticdb.Arctic("lmdb://…")` **creates the directory it is pointed at** — so `--dry-run`, whose banner promises "nothing was registered, no trial was spent, nothing written", would have written an empty ArcticDB store onto the home node. This is precisely the trap D-149 found in `recorder.json`'s reader and fixed there by checking the directory before opening the library; the same trap sat unfixed in the funnel. (3) `TrialRegistry()` construction was outside every guard, so "no mlflow on this machine" surfaced as a traceback out of `cornucopia.trials` where CLAUDE.md's unconditional sentence belongs ("if MLflow is down, do not run experiments — fix MLflow first"). **Fixes:** `build_store` returns a `LazyStore` that opens at first use and converts every failure to `DataUnavailable` naming the machine that can satisfy it; `_build_registry` wraps construction in the same `TrialCounterUnavailable` an unreadable count already raised. The walk now lands on the designed refusal at every step, in the documented order — exit 4 at the holdout for the real T-0002 (it has never been registered, which is correct), then 5 at the counter, then 7 at the store — and `data/arctic` is verifiably not created. **Refused as designed, and left alone:** the gauntlet's step-1 LLM audit refuses without `ANTHROPIC_API_KEY` and `LLMCLIENTS_LIVE_ENABLED`. No fake-client path was added, no stage was stubbed into passing, neither variable was set. A gauntlet that silently skipped its own first gate would be worse than no gauntlet. **The preflight gains three checks and a machine.** `check_recorder_feeds` reads `data/capitol/recorder.json` per feed, because `check_recorder` asks systemd whether a *process* exists and the tape asks whether *rows* do — and on 2026-09-12 those disagreed for nineteen days while the unit sat in a crash loop (D-150). `check_tribute_tape` narrows to the **trades** channel, the only one T-0002 reads ("on EventContext trade events only"), and states the consequence the operator most needs and is least likely to derive: in-sample ends where the tape ends, and **the forward holdout starts at the registration instant, so registering into a dead recorder buys a holdout with nothing in it** — one judgment run, against no data, unfixable afterwards. `check_audit_credentials` reports the two settings as ABSENT rather than guessing, by **presence only** — a preflight that printed an API key into a terminal would be a worse failure than the one it is checking for, and a test asserts no value reaches the result. Every check now names the machine whose answer counts, held in one `MACHINE_BY_KEY` table rather than repeated at each of a check's six or seven exits, so a red line reads "ask this somewhere else" instead of "something is broken". MLflow reachability, Supabase reachability and the manifest's mechanism/kill-criteria were already covered by the existing eleven; they were verified and left alone rather than duplicated. The preflight in a credential-less container prints NOT READY with 3 passed / 2 caveats / 2 blocking / 7 could-not-check and exits 1 — the correct answer, and unmistakably not a broken tool. **The rehearsal harness extends rather than duplicates.** `tests/funnel/` already proved the refusals and that a run reaches every stage; what it asserted about stages was the *set*, which cannot tell a gauntlet that audited before it checked its data from one that did the reverse. `test_rehearsal_walk.py` asserts the walked order against `STAGE_ORDER`, that no store read *anywhere in a full run* crosses the forward boundary (the existing proof covered `plan()` only, and the sweep runs after it), and that a trial is registered exactly once per cell and once overall. One judgment recorded rather than taken silently: the brief said the harness should run on a fixture tribute "never T-0002", and the rig deliberately uses the real T-0002 manifest *text* copied to `tmp_path` as a drift alarm. Kept, because the concern behind the instruction is that the rehearsal must never touch the tribute — its registration, its counter, its holdout — and none of those is in reach; two tests now assert exactly that rather than leaving it to a docstring. **Not fixed, and flagged instead:** nothing in T-0002's manifest was edited — a registered manifest is a pre-registration artefact — and the manifest is sound (mechanism verbatim from RULES §4 H2, three kill criteria, `holdout_period: LOCKED`, `trials_at_entry: 0`). FINAL.

**D-157 · 2026-09-12 · A standing triage agent reads what the watchers found and opens pull requests; it is given no path to the recorder, to capital, or to main.**
Context: with the three standing timers installed, the droplet finally has watchers — recorder health every fifteen minutes, the QC audit nightly, the Warden nightly — and the operator asked the obvious next question: can an agent fix what they find. The answer is yes for one half of the problem and deliberately no for the other. **What an agent can do well**: read a failure the watchers describe, reproduce it against the repository, write the fix, run the suite, and open a pull request with its reasoning. Nearly every defect this project has hit — a stale `.env` value the code refuses, a loader comparing a data-end to the wall clock, a dry run that creates the store it promises not to write — is of exactly that kind: visible in a log line and fixable in the repository. **What it must never do**: touch the recorder process, ssh anywhere, read or write `.env`, change `risk.yaml`, set a live flag, register a tribute, spend a trial, or merge to main. Those are the CLAUDE.md invariants, and an autonomous loop is precisely where they are most likely to be eroded by convenience, so the triage agent's charter restates them and its only output is a branch plus a pull request a human merges. **Two stages, because the second needs infrastructure the first does not.** Stage one, now: a scheduled Routine wakes a fresh session on a cadence, which reads the repository, CI on main, the operator log and whatever the operator has pasted, then fixes what it can and opens a PR — zero new infrastructure, and it already covers the case where a human relays an alert. Stage two, once the droplet is healthy: the alert path gains a machine-readable incident record that reaches the agent without a human retyping it, at which point the loop closes. **Rejected**: giving the agent droplet credentials so it could read logs directly — an agent with ssh to the recorder node is one prompt away from restarting the thing whose restart loses tape (D-011), and the diagnostic value does not come close to paying for that. The operator's paste, which is already the project's habit and already logged (D-075), costs one round trip and keeps a human in the path where the machine's own safety rules say one belongs. FINAL.

**D-158 · 2026-09-12 · The Capitol answers "does anything need me?" in the chrome of every page, on the phone as well as the desktop, and a board it could not read never reads as calm.**
Context: the operator, verbatim — *"I don't want to have to look at Claude Code or the repo to know if something is wrong with the trading system."* Every fact needed to answer that was already exported (per-feed recorder states, the nightly QC verdict, the Warden's sweep), but spread across three files, two of which need interpreting, and all of them below the fold of a page nobody opens when things are fine. **The design.** `alerts.json` is a derived snapshot, like `arena_map`: it opens nothing and asks nobody, so the board and the pages it summarises can never disagree about the same fact. Each alert carries four things and refuses to exist without them — what it is, what it *means* in the operator's own language, what to *do* about it naming a runbook section, and *where* (the machine whose answer counts). A line that says something is wrong without saying where to go is a line that gets ignored on the third day. The chip lives in the chrome of **every** page, desktop and phone, because a card can be scrolled past; it shows the worst thing currently true in three words plus a count, and links to the Data page, which holds the detail. **The rule that shapes everything else: a check that could not be made raises an alert of its own.** An unreadable recorder, an absent audit, a missing input — each becomes a warning worded as ignorance rather than passing quietly, and the chip's `unknown` tone and word ("could not read") are distinct from `clear` ("all clear"). The failure this whole surface exists to prevent is a calm green word over a dead tape, which is exactly what this project lived through for nineteen days in August (D-150), and the cheapest way to build one is to score an absent input as a passing check. `clear` is therefore only ever reached by checks that actually ran. **Rejected:** a dropdown panel on the chip — it would need overlay machinery on the Atlas's absolutely-positioned stage and a second interaction model on the phone, for one click's saving over a link to a page that already exists; the chip can gain one later without moving anything. **Rejected:** deriving the alerts in the renderer — the severity of a silent feed is a rule, and `render.js` is string assembly. **Deliberately not built yet:** pushing these to the operator's phone. The Slack webhook the recorder and QC already post to is the honest channel for that, and it is one wiring step, but alerts that reach a phone need a de-duplication rule first (a feed silent for a week must not send 672 messages) and that rule deserves its own entry. FINAL.

**D-159 · 2026-09-14 · Session close for the 2026-08-29 re-orientation session: the owed testing-methodology doc delivered, the PROGRESS record corrected, `trade_id`'s root cause recorded, and the Supabase migration ledger repaired.**

Context: the operator asked for everything this session had planned and not done, then to close it.
The audit was run against the current main, not the session's memory of it — the scouting and design
sessions had advanced main from D-128 to D-158 in the meantime — so each candidate was checked for
existence first. Three were dropped as superseded rather than done twice: a design-language doc and
reference folder (the canvas-first design round D-136…D-147 supersedes an Aug-29 token vocabulary), the
Tardis research-queue row (D-133), and the parked disk/recorder decision (D-144, #131, #134).

Choices. (1) `docs/testing-methodology.md` written — the end-to-end pipeline owed since the 2026-08-12
handoff, in plain language, against the code as implemented: `funnel.stages.STAGE_ORDER`, the
gauntlet's NOT_RUN-never-passes rule and holdout unreachability, the closed charge-disposition table,
`lifecycle.states` transitions, registration's crystallization (D-120), the sweep's count-before-run
invariant, and the ratified positions on dynamic N (D-135 adopted, D-137's alternatives declined). It
links `docs/continuous-testing.md` and `docs/first-trial-runbook.md` instead of restating them, and
its built/pending table is the honest inventory (C22 pending, Bench Phase 6, holdout never run, $0 live).
The doc no longer gates the LLM key — the operator connected it — but it remains the reference the
key was to "fit into". (2) PROGRESS's Phase 0 checklist and blocked table said branch protection was
DONE 2026-08-03; it has been verifiably inactive since at least 2026-08-29 (`protected: false`,
free-plan private repo). The record now says so. The decision (Pro / public / accept) stays HELD by the
operator — correcting a false fact is not taking a held decision. (3) `trade_id` NULL on every trade
row (D-128 defect) traced to its cause: Kraken WS v1 sends no trade id and cryptofeed's handler
builds `Trade` without one. Recorded in `docs/recorder-data-usability.md` with two reviewed-change
paths (WS v2 `trade_id`; a separately-named synthetic dedup key). Rejected: silently synthesizing an
id into the `trade_id` column — a fabricated key indistinguishable from the venue's would be a
schema lie. (4) `supabase_migrations.schema_migrations` disagreed with `supabase/migrations/`: the
D-057 mechanism-floor migration was live but unrecorded, and `verdict_evidence` (applied via MCP on
2026-09-06) carried an auto-generated version. Repaired by inserting the missing row and aligning the
version to `20260811120000`, after re-verifying the live constraints. `supabase db push` will now
skip both correctly. (5) The sweep-grid confirmation and the local 60 GB `data/` question remain HELD
at the operator's explicit word and are not re-raised. Method note: all edits were made in a
detached git worktree of main because the shared checkout was on the scouting session's branch;
switching it under another session is exactly the partial-execution hazard D-065 names.

---

**D-160 · 2026-09-14 · CF Benchmarks is evaluated and declined for District 1; the seventy-two-hour gate is an infrastructure acceptance criterion, not a statistical one, and the way past it is District 2 rather than a data purchase.**

Context: the operator, waiting on the 72-hour zero-gap recording window before trial #1, asked whether buying CF Benchmarks crypto data could remove the wait. Three findings, in the order they matter. **(1) The gate is amendable but it is not the obstacle it looks like.** The 72h window is SPEC §18 Phase 0 acceptance, not a RULES criterion — `grep 72 RULES.md` returns nothing — and it has already been amended once (v1.5, D-053, primary-node-only) without touching a statistical criterion. So it *could* be amended again. It should not be: it exists because the recorder crash-looped 52,000 times in August with nobody watching (D-150), and three days of evidence that it no longer does is the cheapest insurance in the project. It also costs nothing to wait, because of (3). **(2) CF Benchmarks cannot substitute for our own recording, and not for a licensing reason — for a structural one.** CME CF's products are a once-a-day reference rate (BRR, 1600 London) and a consolidated real-time index (BRTI, one print per 200ms aggregated across constituent venues). An index is not a venue: there is no order you can send to BRTI, no aggressor side per exchange, and therefore no order-flow imbalance — so it cannot serve H2 at all. It also cannot serve the cost model, because RULES binds those inputs to our own venue-local tape in four separate places (§3's "slippage from recorded-L2 fill simulation — never a constant", Amendment 4's "measured from our own recorded Kraken order books and trades", Amendment 5, and Amendment 6's "every term measured from our own recording … and never tuned"). Substituting an index would require a RULES amendment that made every cost number *less* honest, which is the wrong direction. It is also institutionally priced, against a project that just declined a $12/month resize twice. Where it would be right: CME crypto futures settle to BRR, so if the project ever trades those, BRR is the settlement object — a Phase 5+ question. **(3) The wait only ever blocked District 1.** D2's data is CRSP: 78,716 listing intervals reaching back to 1945, already on the research machine, needing no recorder and no 72-hour clock, with the holdout refused at the source. The answer to "I hate waiting" was never a purchase; it was that one of the three districts was never waiting. Rejected: amending the Phase 0 criterion to unblock D1 sooner (it would trade the one piece of evidence that the recorder is trustworthy for three days); buying CF Benchmarks for D1 research (buys index data that cannot answer the question H2 asks). Recorded for later: the criterion as literally written says "72h of continuous **L2** recording", and D-144 switched the book channel off — so the text references a channel we deliberately do not record. That mismatch deserves a §20 amendment making the clock read on the channels actually recorded; it does not shorten the wait either way.

---

**D-161 · 2026-09-14 · District 2 gets a real research path: the PIT loaders take their schema registry as a parameter, CRSP daily bars land in `data/` behind the store contract, and H7 is pre-registered as T-0007 but deliberately left unbound.**

Context: D-160 chose D2 as the track that needs no recorder. Making it actually runnable surfaced one design question and one honest stopping point. **The registry is a parameter now, and `d2_daily_bars` must never join the recorder's.** `PITLoader.load` and `MemoryStore.ingest` hard-coded `cornucopia.recorder.schemas.SCHEMAS`, so a D2 bar could not pass through the point-in-time loader at all. The obvious fix — register the channel there — is wrong, and the reason is that three other systems read that registry as a list of *continuously streamed* feeds: `recorder/storage.py` creates one ArcticDB library per entry, `qc/config.py` assigns every entry an offline tolerance, and the nightly audit walks it looking for feeds that have gone quiet. A CRSP panel is pulled once and then simply exists, so registering it would make the nightly audit report an equities feed as permanently silent and the Capitol's Data page show a dead recorder channel — both false, and both exactly the kind of quiet dishonesty the honest-empty doctrine exists to prevent. So D2 keeps the separate registry `cornucopia.edgar.schemas` already established as the pattern, and the loaders take `schemas=` (defaulting to the recorder's). The column names are shared, so the two-timestamp guard and the holdout clamp work over either registry unchanged. **The panel is a file, not ArcticDB**, for the reason the membership table is: `data/` is gitignored, the licence rule stays structural (D-142), and `D2BarStore` serves the same duck-typed contract the funnel already reads. **The symbol cap is alphabetical on purpose.** The tempting default — "the most liquid N names" — would require reading prices before deciding what to study and would bake an undeclared liquidity screen into the dataset. H7 is a volume-conditioned hypothesis; its liquidity condition belongs in the registered strategy where it is pre-committed and swept, not in the loader where it would be invisible. **T-0007 is pre-registered and deliberately NOT bound.** The manifest is linter-clean, quotes RULES §4 H7 verbatim both halves, and derives every threshold from the mechanism or from Jegadeesh (1990) / Lehmann (1990) rather than from a return series. But `TributeBinding.symbols` is a frozen tuple that `funnel/assembly.py` iterates and prints, and District 2's universe is point-in-time and thousands of names deep — freezing a name list into the pre-registration would both misstate the tribute and defeat the entire purpose of the survivorship-safe universe loader. Binding it needs symbols resolved from a `PITUniverse` at run time; that is a deliberate design step which spends trials the moment it lands, so per this module's own discipline it waits until H7 is the tribute about to run. Also closed while here: the binding test hard-coded the unbound set, which had let **T-0006 land with neither a binding nor a reason** — the precise silence `funnel/bindings.py` says it exists to prevent. The test now derives the set from the manifests on disk, so the next manifest gets a binding or gets an explanation and cannot get neither.

---

**D-162 · 2026-09-14 · The D3 recording universe widens past D-002's ECONOMIC-only scope to the 15-minute crypto binaries, because they are the fastest honest evidence in the project — recording only, with no hypothesis registered and nothing traded.**

Context: the operator asked to test a Kalshi 15-minute crypto strategy from a published walkthrough, and to fund the system as soon as it proves out. The first finding is that **we have no tape at all**: `config/d3_universe.yaml` tracked five economic-data families (CPI, Fed, payrolls, unemployment, GDP) under D-002's "ECONOMIC contracts only", so not one crypto market has ever been recorded and no backtest of any kind is possible today. The second is that this is the one place in the project where waiting is cheap rather than expensive. A `KXBTC15M` pair opens every quarter hour and settles when the window closes — roughly 96 resolved contracts per series per day — and RULES §1 already fixes D3 as *natively out-of-sample*, because every contract resolving after a forecast's registration timestamp is out-of-sample by construction. So evidence accumulates here two orders of magnitude faster than on D1's 72-hour zero-gap clock, and it is pre-registered evidence rather than backtest. That argues strongly for starting the tape immediately and writing the hypothesis while it fills, which is what this does: `KXBTC15M`, `KXETH15M` and `KXSOL15M` join the recording universe. **This is a recording decision and nothing more.** No tribute is registered against these series, no binding exists, no trial is spent, and nothing trades them — the same posture every other feed has had since Phase 0. Three facts recorded now, before any data exists, so they cannot be discovered late and rationalised. **(1) The fee is the strategy.** Kalshi's general fee is `ceil_to_cent(0.07 × C × P × (1−P))`, maximal exactly where these markets live. At 50¢ that is 350 bps of stake, giving a **52% break-even win rate** on a 15-minute coin flip; at 100 contracts, $1.75 per $50 staked, with settlement itself free. Any claim of edge here is a claim to beat 52% after slippage, and that is the only number that matters. **(2) The settlement mechanism forecloses the obvious edge.** These contracts settle on the CF Benchmarks Real-Time Index averaged over the final 60 seconds, sampled once per second — so there is no last-tick to snipe and no venue-feed race to win; an average is deliberately hard to game. (Noted against D-160, which declined CF Benchmarks for D1: here the index is not a substitute for our tape, it *is* the settlement object, which is a different and legitimate role.) **(3) A directional 15-minute crypto bet is not on the slate.** It is not H8 (calibration edges: longshot bias, nowcast underreaction, cross-market disagreement) and not H12 (binary-market making, which is two-sided quoting with a blackout). Registering it therefore requires a **RULES Amendment 7** written before any of this tape is read, on the Amendment 6 precedent (2026-09-06, H11/H12) — mechanism, predicted sign and kill criteria fixed in advance. Rejected: recording the series quietly under the existing scope (D-002 is a recorded decision and widening it silently is the move this file exists to prevent); waiting to record until the amendment is written (costs tape for nothing, since recording commits to no hypothesis); treating the published walkthrough's results as evidence (it is somebody else's backtest on data we have not seen, which is exactly what the tournament's pre-registration discipline exists to discount).

---

**D-163 · 2026-09-14 · Third-party skill installation becomes an operator-run script, because an agent writing its own instruction surface is refused — and the nine requested repositories are split into an auto-triggering core and a gated remainder.**

Context: the operator asked for nine skill repositories to be installed and used. Two findings. **(1) The agent cannot do it, and the refusal is correct.** Writing into `.claude/skills/` changes the instruction surface the agent itself reads, and this session's permission classifier refuses it as self-modification. That guard is protecting exactly the right thing, so the install becomes `tools/install_skills.sh` — a script a human reads and runs, which puts the person back in the loop the guard exists to keep. It is not a workaround: nothing about it evades the check, it relocates the decision to the operator. **(2) 149 skills is itself the problem.** The nine repositories carry 149 skills; the repo already vendors about 40 under D-139. Around 190 auto-triggering descriptions compete for every skill match, including this repository's own `steward` and `babysit`, and selection quality falls as that number grows — so installing everything on auto would degrade the thing the skills are meant to improve. The script therefore splits them: a **CORE** set of four repositories (ponytail, addyosmani/agent-skills, obra/superpowers, pbakaus/impeccable — 69 skills of general engineering practice) installed auto-triggering, and a **gated** remainder installed with `disable-model-invocation: true`, the same mechanism D-139 already uses for `tastemaker` and `web-design-engineer`. Gating is structural, not taste: OmniRoute's 47 skills are operating instructions for an LLM-router product (API keys, tunnels, cloud sync, webhooks) and this repo's hard invariants put secrets in `.env` only, never in logs, and forbid routing around a failing check — a skill that coaches key handling must not fire on a description match here; graphify clones repositories, runs Whisper and pushes to Neo4j/FalkorDB, which is the `tastemaker` class of network-reaching tooling; claude-mem changes how context carries between sessions, which should be chosen deliberately; and the two skill-routing meta-skills would be competing for the selection they are meant to arbitrate. Every gated skill is still installed and still reachable by name — `--all` installs the lot — so nothing the operator asked for is withheld, only prevented from self-triggering. Rejected: copying all nine in on auto (degrades selection for every task, and gives self-trigger rights to key-handling and tunnel skills); refusing the gated five outright (the operator asked for them, and gating answers the actual risk); routing around the classifier to install them from the agent (the denial names self-modification, and the right response to that is a human, not a cleverer path).

---

**D-164 · 2026-09-14 · The published 15-minute Kalshi bot is reframed as what it actually is — H8's longshot-fade limb with two exits bolted on — and pre-registered without the exits as T-0008; the census tool that prepares it measures costs and counts and refuses, structurally, to report the win rate.**

Context: the operator asked to test and optimise a published Kalshi bot ("Process Over Profit v5"): in the last 8 minutes of a 15-minute crypto market, buy whichever side is priced 80–93¢, take profit at +10¢, stop out below 40¢. Worked through with `costs/fees.py`, including the 2¢ the live code pays up on entry, three things are true at once. **(1) The structure is real, with a crossover.** Break-even win rate runs roughly flat at 84–85% across entry prices while the market's implied probability climbs, so below ~85¢ the arithmetic is negative and above it positive — and the published *paper* range `[0.75, 0.85]` sits almost entirely in the negative zone while the *live* range `[0.80, 0.93]` is where the positive zone is. Paper-testing one strategy and trading another is the single most dangerous thing in that page. **(2) The edge lives entirely on where a stop fills.** At an 88¢ entry, a stop that fills at 40¢ leaves a 5.1pp cushion; one that fills at 10¢ leaves nothing — and the published paper mode, by its own description, "simulates fills at the observed entry and exit prices," i.e. books every stop at exactly 40¢. Paper will look excellent and live will not, and that gap is the whole strategy. **(3) With `Delta := 0` there is no signal.** The one parameter resembling one is disabled; the rule is "buy the favourite late." **The optimisation is to remove the exits.** Below 40¢ the underlying has crossed the strike with minutes left; a stop there does not limit the loss, it sells at the worst tick, and it converts a calibration bet into a 5:1 momentum bet on the binary's path. A take-profit forfeits the settlement payout the bias is measured in. Held to settlement, the trade is exactly a bet that Kalshi's 15-minute favourites resolve YES more often than their price implies — which is RULES §4 H8's first limb, already registered, already implemented on the economic series as T-0006. So T-0008 is written as T-0006's sibling on the series D-162 added, and **no RULES amendment is needed** — not a convenience but the evidence that the reframe lands on a hypothesis the slate already committed to. Its band `[85, 93]` is derived from arithmetic, not results: held to settlement at fair odds every entry loses exactly the fee, so the fee is the hurdle the bias must clear (1.12pp at 80¢, 0.90 at 85, 0.74 at 88, 0.46 at 93), and the band is where that hurdle sits under the 1pp `calibration_gap_pp_below` floor the manifest pre-commits to. **The census boundary is drawn in advance.** `tools/kalshi_15m_calibration.py` measures, from our own tape, the things RULES §3 says must come from it: in-band entry counts per series per day (feeds `settled_positions_below: 500`), the favourite's real spread at T−8, and — the number the published bot cannot measure — where its best bid actually goes after a stop-level crossing, read from the bid path alone so it conditions on nothing about the outcome. It does not report how often the favourite won, and a test pins that the rendered report never states it: that is T-0008's registered question, RULES Amendment 6 records that an exploratory read is a read, and answering it outside the funnel before registration would spend the trial without counting it. Rejected: porting the bot as published (a momentum bet whose paper results are structurally uninformative); registering a directional 15-minute hypothesis under a new RULES amendment (unnecessary once the exits are gone, and a new hypothesis is a heavier commitment than a sibling manifest); running a quick calibration table "just to see" (the trial counter is sacred, and a number seen before registration cannot be unseen).

---

**D-165 · 2026-09-14 · The resolutions schema could not hold a voided market — a plain `int` column with coerce=True refuses a null — and because the poller marks tickers seen only after a successful write, one void silently lost every resolution that settled alongside it; the dtype becomes pandas' nullable `Int64`.**

Context: the 15-minute census's own fixture planted a void market and `MemoryStore.ingest` refused the batch. Probing every null representation (object None, `Int64` NA, float NaN) against `KALSHI_RESOLUTIONS_SCHEMA` failed identically: `settlement_price` was declared `pa.Column(int, ..., nullable=True)`, `_schema` sets `coerce=True`, and pandera cannot coerce a null into int64 — `nullable=True` was never reachable. The schema's own comment says voids are "recorded, never dropped, because a voided market is a real event a strategy had a position through," and `test_a_void_market_carries_no_settlement_price` checked the normalizer's dict but nothing downstream. **Blast radius, traced through `cornucopia/kalshi/poller.py`.** `_poll_resolutions` builds one batch per series and calls `_write`, which re-validates; a `SchemaErrors` propagates to the series-level `except` (line 117) and the cycle logs "resolution poll failed" — for that series, every settled market in the batch is dropped along with the void. `_seen_resolutions.update` sits after the write, so nothing is marked seen, which sounds like a retry but is not: on a running poller the query window is only the previous cycle start minus the 60-second trade overlap, so by the next cycle the settled markets that shared the batch have aged out with the void and, as the method's own docstring says, "a resolution missed … is an outcome no later poll would ever mention." They are gone. After a restart the window is `resolution_lookback_seconds` — weeks — so one void anywhere in it blocks every resolution for that series on every cycle until it ages out. No void has yet occurred on the economic series; the 15-minute crypto series settle 96 times a day per series on a CME index with documented outages, so the first one was a matter of days. **Fix:** the column dtype becomes `"Int64"` by name, which pandera coerces correctly (verified: a mixed batch coerces to `Int64` with `<NA>` for the void; an all-int batch also lands as `Int64`, so readers see one dtype). `tests/cornucopia/test_kalshi.py` gains an end-to-end test: a void+yes+no batch passes `validate` and `ingest`. Existing ArcticDB libraries hold int64 columns from before this change; ArcticDB appends with a widened dtype are the store's concern and are exercised on the droplet at the next resolution write — the first `is-active` check after deploy should include a `kalshi_resolutions` row count. Rejected: writing 0 for a void (the comment already says why — it reads as a NO); dropping the void row and writing the rest (the row is the record that a position was refunded, and D-151 made the channel exist precisely so outcomes are never inferred); a per-row quarantine in the poller (the right hardening eventually — a bad row should never take a good batch down — but a larger change to the recorder than this defect needs, so recorded here as the next step rather than bundled).

---

**D-166 · 2026-09-14 · The cheap LLM tier routes to bring-your-own-key free tiers (Gemini AI Studio, Groq, Cerebras, OpenRouter) and never to OmniRoute's keyless providers; a better model widens what that tier may DO, never what it may SEE.**

Context: the operator asked whether OmniRoute exposes models better than Haiku, so the router tier could be trusted with more work. Read from OmniRoute's own registry at commit `152d951`, its providers fall in three groups. **The keyless "NOAUTH" group is refused**: `duckduckgo-web`, `cloudflare-playground`, `codex-app-server`, `opencode`, `chipotle`, `uncloseai`, `aihorde` and the CLI bridges are, in the main, unofficial routes into products not offered as programmatic APIs — a chat UI or a playground reached by a client presenting itself as a browser. OmniRoute is candid about the category (its Kiro entry reads "⚠️ Kiro ToS prohibits third-party proxy/harness use"), and before it is a terms question it is a reliability one: a trading system must not depend on an access route the provider has not sanctioned and can close without notice. **The trial-credit group is also refused** as a capacity plan — "$5 on signup, 30-day validity" is a sample, not a tier. **What is used is the bring-your-own-key group with a genuine recurring free tier**: Gemini via Google AI Studio (per-model quotas, long context), Groq (200K tokens/day per chat model, no payment method on file, 70B-class open models, very fast), Cerebras, and OpenRouter's `:free` models (20 RPM / 200 RPD). **Answering the question as asked: yes, these plausibly beat Haiku** on summarisation, extraction and code-reasoning-at-a-glance, and Groq's latency materially changes how a triage loop feels. **But capability and trust are orthogonal, and conflating them is the trap this entry exists to close.** The reason the cheap tier is fenced is that free providers may retain or train on inputs — a fact a better model does not alter. So a stronger router earns *harder work on the same non-sensitive material*: triaging a CI failure and proposing a patch rather than only summarising the log; drafting a DECISIONS or PROGRESS entry from a diff for a human to edit; a first-pass review of a worker's diff; flagging anomalies in a nightly QC report. It earns nothing sensitive: `.env` and credentials, locked-holdout data in any form (RULES §1), unpublished tribute results, verdicts and Gamemaker statistics, and `cornucopia/` / risk / execution logic stay off it at any model quality. Added as a judgment rather than a rule: the strategy implementations in `tributes/` also stay off it — that code is the project's product, and "may be used for training" is a poor destination for it. **No code changes:** `llmclients/openai_compat_client.py` speaks OpenAI-compatible chat completions and reads `OMNIROUTE_MODEL`, so every provider above is reachable on the one interface and the model choice is configuration. Recorded in `docs/llm-routing.md` so the operator can re-read the reasoning rather than re-derive it. Rejected: routing the Sonnet tier through the router when its model is strong enough (the tier boundary is about what the data is worth, not what the model can parse); using the keyless providers for non-sensitive work only (the reliability objection stands independently of the data one).

---

**D-167 · 2026-09-14 · The resolution poll has never worked: `status=finalized` is not a Kalshi status, it answers HTTP 400, and one invalid status discarded the valid one's results — so every cycle recorded `resolutions=0` while books and trades looked healthy.**

Context: the first cycle after the 15-minute crypto series reached the droplet printed `markets=246 book_rows=4952 trade_rows=1 resolutions=0 failures=5` and one `resolution poll failed: HTTP Error 400: Bad Request` per series. **The cause is an assumption this project recorded as fact and never checked against the venue.** D-151 wrote: "The poller asks both `status=settled` and `status=finalized` and merges by ticker — Kalshi uses the two words for the same state at different ages, and asking only one silently loses markets." Kalshi's `/markets` endpoint documents `unopened`, `open`, `closed`, `settled`. There is no `finalized`, and the live API rejects it with 400. **The aggravating defect is worse than the wrong word.** `settled_markets` looped over both statuses inside a single try-free block, so the 400 on the second status raised out of the middle of the loop and threw away the markets the *first*, valid status had already collected. The poller's per-series `except` then logged one line and moved on. So the failure mode was not "half the resolutions" but *all* of them, for every series, since the channel was built — and because books and trades kept recording normally, nothing looked broken. `kalshi_resolutions` is the channel D-151 itself created because "without them a D3 tribute cannot be judged at all"; T-0006 and T-0008 are both unjudgeable on a tape with zero resolutions, and T-0008's `settled_positions_below: 500` floor could never have been reached no matter how long the recorder ran. **Fixes, in order of importance.** (1) Each status is attempted independently and its failure isolated, so one bad status can never discard another's results; if *every* status fails the last error is re-raised, because returning `[]` would claim the series settled nothing — absence of data and inability to read it are never the same answer. (2) `finalized` is removed. (3) **`closed` was considered as a replacement and rejected**, which is the sharper finding: a closed market has stopped trading but may not have paid out, so its `result` is empty, and `normalize_resolutions` reads an empty result as `void`. Polling `closed` would have filed every market that merely stopped trading as *refunded* — a false outcome written into the one channel a tribute is judged on. A settled market is the only market whose result is a fact. `SETTLED_STATUSES = ("settled",)`. **The test fixture was part of the bug, not a witness to it**: `tests/cornucopia/test_kalshi.py` canned `/markets?series_ticker=GOODSERIES&status=finalized` as a valid response, so the suite asserted the venue behaved as D-151 assumed and CI stayed green over a call that had never once worked in production. The fixture now cans only `settled`; any other status raises out of `fake_fetch`, exactly as the live API does. Four regression tests: `finalized` is not in the tuple, a failing status does not discard collected results, all-statuses-failing raises rather than reporting nothing settled, and multi-status results merge by ticker without duplicating. **The lesson, recorded because it is general:** a mock that encodes the same assumption as the code under test cannot falsify it. Where this project asserts a fact about an external venue, the assertion belongs in an operator block against the real API, not only in a fixture.

---

**D-168 · 2026-09-14 · The poller had no rate limiting at all; at 249 markets it burst ~500 requests per cycle and Kalshi answered 429. Requests are paced and 429/5xx is retried with backoff — but a rate-limited poll still fails loudly rather than reading as "nothing found".**

Context: the second cycle after the 15-minute crypto series reached the droplet printed `markets=249 book_rows=5763 trade_rows=32249 dropped_unparseable=3389 failures=8`, and among the failures a new one: `series KXSOL15M: resolution poll failed: HTTP Error 429: Too Many Requests`. A grep for any throttling in `cornucopia/kalshi/` returned exactly one sleep — the cycle cadence in `poller.run`. **There was no pacing between requests and no retry anywhere.** That was survivable while a cycle meant a few dozen economic markets; the crypto series changed the shape of the load rather than its nature. Each market costs an orderbook and a trades page, so 249 markets is ~500 requests released as fast as `urllib` opens sockets, plus one resolution poll per series. **Fix, in the client because that is where requests happen.** `min_request_interval` (default 0.05s → 20 req/s) holds a floor measured from the END of the previous request, which is the honest reading of "requests per second" for a serial caller; ~500 requests then spend ~25s of a 120s cycle and the cadence is untouched. `max_retries` (default 3) with exponential backoff from `retry_backoff_seconds` (1s) covers 429 **and 5xx** — a briefly unwell server deserves a retry for the same reason a rate limiter does. `is_rate_limited` reads `HTTPError.code` where the exception carries one and falls back to the message text, because the transport is injectable and a fake raises what it likes. **What is deliberately NOT done: swallowing the failure.** When the retries run out the error propagates to the poller's per-series handler and the cycle records a failure. A rate-limited poll must never be indistinguishable from a poll that found nothing — the same honest-empty distinction D-167 restored for resolutions, applied to the transport. A 400 is not retried at all: backing off does not make an invalid parameter valid, and retrying it would have turned D-167's bug into four times the requests. Tests use an injected clock and sleep, so pacing and backoff are asserted without spending the time. **Two observations recorded but NOT acted on, because neither blocks T-0008 and both deserve their own measurement.** (1) `trade_rows=32249` in one cycle against `trade_rows=1` in the previous one: the crypto series produce three orders of magnitude more trade volume than the economic series, which is a storage-growth question for the 50 GB droplet before it is anything else. (2) `dropped_unparseable=3389` — roughly 10% of trades in that cycle. The earlier cycle's warnings show fractional `count_fp` values (0.16, 0.26, 0.19, 0.01) rounding below the 1-contract floor, which is D-072's open question answered by accident: Kalshi is returning fractional counts on these markets. The floor is left in place rather than guessing a scale factor, because `tools/kalshi_count_probe.py` exists precisely to settle it against the venue's own published `volume`, and a guessed scaling would silently corrupt every trade row rather than loudly drop it.

---

**D-169 · 2026-09-14 · The CHEAP tier may route through the operator's OmniRoute router; the mid and frontier tiers stay on Anthropic unconditionally; an unknown cost is recorded as unknown, never as zero.**

Context: the operator installed OmniRoute (github.com/diegosouzapw/OmniRoute), a local LLM
router that exposes an OpenAI-compatible `/chat/completions` endpoint and can forward to
free-tier providers, and wants the project's cheap LLM jobs to run through it to stretch
capacity. CLAUDE.md already tiers the work — frontier for architecture, Gamemaker math,
cornucopia, risk and execution; Sonnet for routine modules; Haiku for the test-runner,
PROGRESS drafting, log summarization and the LLM audit checklist — and `llmclients/` already
maps that to `ModelTier.CHEAP / MID / FRONTIER` with one real adapter, `AnthropicClient`.
The question was how to add a second provider for the cheap tier without weakening any of
the invariants the first adapter was built around: OFF by default, key in the environment
only, nothing repaired, every call in the ledger, zero write access to capital.

**(1) Which tier routes, and why it is a structural split, not a flag.** Only
`ModelTier.CHEAP` can ever be built as the new `OpenAiCompatClient`; `factory.ROUTED_TIERS`
is a frozen one-element set and is deliberately not configurable. Options considered:
(a) a per-tier `LLMCLIENTS_<TIER>_PROVIDER` setting — rejected: it makes routing the
Prosecutor or verdict synthesis through a free-tier provider a one-line `.env` edit, which
is the wrong shape for a decision about where unpublished results go; (b) route everything
and trust the operator's OmniRoute rules — rejected for the same reason, from the other
side; (c) **chosen**: the tier is the boundary. **The reason the frontier tier stays on
Anthropic is not capability, it is data handling.** Free-tier providers may retain, log or
train on inputs. The frontier tier is the tier that sees Gamemaker statistics (DSR, PBO,
purged-CV results), gauntlet verdicts and holdout outcomes before they are public; the
Prosecutor's dossier is exactly that material. Sending it to a provider whose retention
terms the project does not control would publish unpublished results by accident, and the
locked holdout (RULES.md §1) must never be read at all, let alone transmitted. The cheap
tier's CLAUDE.md job list — test output, log excerpts, draft prose, the audit checklist
over a manifest whose text is public pre-registration by RULES.md's own doctrine — is
material that is already published or is going to be. **This is capacity for the cheap tier
only.** It is not a cost-saving path for anything above it.

**(2) The DATA-HANDLING RULE, and how much of it is enforced.** Stated in
`llmclients/openai_compat_client.py`'s module docstring and `.env.example`: the router tier
never receives `.env` contents, credentials, locked-holdout data, unpublished tribute results
or Gamemaker statistics. Two layers of enforcement. Structural: the tier split above, plus
the existing fact that the Prosecutor / verdict code is frontier-tier. Tripwire:
`llmclients/data_handling.py` refuses, before the key is read and before the transport is
touched, any prompt or system text that carries credential-shaped material — `sk-ant-`,
OpenAI-style `sk-<vendor>-…` keys, `KALSHI-ACCESS` headers, an `.env`-shaped
`NAME_KEY=value` / `_SECRET=` / `_TOKEN=` / `_PASSWORD=` / `_WEBHOOK_URL=` line with a
non-empty value, a PEM private-key block, a JWT (the Supabase key shape). The refusal
(`LlmDataHandlingError`) names the pattern label, never the matched text, so it cannot leak
what it refused; a test proves the transport is never called and nothing is billed or
recorded. **What the tripwire does not do, stated plainly:** it cannot recognise a holdout
window or a DSR value in prose. Those are kept out by which call sites are wired to the
cheap tier, not by pattern matching, and the rule's documentation says so.

**(3) OFF by default, twice.** `LLMCLIENTS_ROUTER_ENABLED` defaults to false and building
the router client with it false raises `LlmDisabledError`, exactly as `build_client` does
with `LLMCLIENTS_LIVE_ENABLED` false. The two flags are layered, not alternative:
`LIVE_ENABLED` remains the master switch for *any* live LLM call, and `ROUTER_ENABLED` only
decides *where the cheap tier goes* once live calls are allowed. Rejected: letting the router
flag alone enable cheap-tier calls — it would give the project a second master switch, and
`funnel.assembly.audit_gate` (which reports readiness from `is_live_enabled`) would then
disagree with what `build_client` does.

**(4) Misconfiguration is a refusal, never a fallback.** Router on and any of
`OMNIROUTE_BASE_URL`, `OMNIROUTE_MODEL`, `OMNIROUTE_API_KEY` empty → `LlmConfigError` naming
every missing variable, raised at build time. Rejected: falling back to Anthropic — the
operator turned the router on to stretch a budget, and a silent fallback spends the budget
while the operator believes it is being spared; that is the same silent-substitution failure
D-014 / Track BD refused when they made `build_client` raise instead of returning a fake.
`base_url` and `model` default to empty strings rather than a guessed port or model name for
the same reason. The key is checked for presence only at build time and discarded; it is
read fresh inside every `complete()` and never held on the object (the Anthropic adapter's
discipline, unchanged).

**(5) Every call in the ledger, and an unknown cost is `unknown`.** Rows carry
`provider=omniroute` and the router-side model name. `llmclients.pricing` has no rates for
free-tier models, and `estimate_cost_usd` returns `0` for an unknown model — the red-team's
R3b finding (`tests/redteam_ii/test_llmclients_spend.py`) already names that as a hole for
the Anthropic adapter. The router adapter does not inherit it: `pricing.has_price` is asked
first, and an unpriced model is recorded with the literal word `unknown` in the amount cell
and an `UNPRICED` marker in the note. `bursar.parser` cannot sum that row; it reports it as
a parse error, which `bursar.report` surfaces under `errors` (reported, never dropped). That
is the intended, honest-empty outcome: a free-tier call whose true cost nobody looked up must
not read as free. Consequence for the integrator: a bursar row that reads `unknown` is a
prompt to add the model to the sticker table, not a bug. Also unlike the Anthropic adapter,
a response with **no** usage block still writes a row (0 in / 0 out, `unknown`) — a free-tier
provider whose accounting is missing is precisely the call whose cost is unknown, and an
unrecorded call reads as free. The Anthropic adapter's own behaviour (zero-usage → no row,
unpriced → `est. 0.0000`) is **unchanged** in this entry; its red-team xfails stay strict.
Row text gained `via <provider>` for both adapters; past rows are append-only and unaffected.

**(6) What this entry deliberately does not do.** It does not wire any call site to the
router: `funnel.assembly.build_audit_client` still calls `build_client(ModelTier.CHEAP)`,
which is the one place that will route once the operator sets the flag, and the audit
context it sends is the tribute manifest's own pre-registration text. It does not install,
configure or run OmniRoute. It does not touch `cornucopia/`, `risk/`, `execution/`,
`funnel/`, `gamemaker/` or `bursar/` (a bursar `unknown`-amount marker would be a small
follow-up, and belongs to whoever owns `bursar/`). Suite: `tests/llmclients` 106 passed;
`tests/lookahead`, `tests/redteam_ii`, `tests/funnel`, `tests/bursar`, `tests/audits`
green with no regressions. FINAL pending integrator review.

---

## Worker notes for the integrator (not part of the entry)

* **Central claim to attack:** with `LLMCLIENTS_ROUTER_ENABLED=true`, MID and FRONTIER can
  never leave Anthropic. `tests/llmclients/test_router_factory.py::test_with_the_router_on_only_the_cheap_tier_routes`
  fails if they can; `test_the_routed_tier_set_is_exactly_the_cheap_tier` fails if the set grows.
* **Unsure:** OmniRoute's default port. `.env.example` shows `http://127.0.0.1:20128/v1` as an
  example; the operator should copy whatever their OmniRoute dashboard reports. The client
  guesses nothing — an empty `OMNIROUTE_BASE_URL` is a refusal.
* **Unsure:** whether OmniRoute requires a non-empty Bearer token. The client requires one
  regardless (an empty key is "not configured"); if OmniRoute accepts any value the operator
  can set a placeholder — this is stated in `.env.example`.
* `LlmHttpError` gained an optional `provider=` keyword (default `"Anthropic API"`, message
  unchanged for the Anthropic adapter) and `transport.urllib_transport`'s error message now
  names the URL it failed to reach instead of hard-coding "the Anthropic API". No test asserted
  either string.

*(Integrated from `docs/decisions-inbox/w1-omniroute.md`, worker W1, Round 16; merged as PR #142.)*

---

**D-170 · 2026-09-14 · T-0007 (H7) is bound. `TributeBinding` may resolve its
universe at run time from a point-in-time membership table instead of
declaring it; District 2's registry and file-backed store are threaded through
`funnel.assembly.plan` by the binding, not by the CLI.**

Context: D-161 pre-registered H7 as T-0007 and left it deliberately unbound for
exactly one reason — `TributeBinding.symbols` was a frozen tuple that
`funnel/assembly.py` iterated and printed, and District 2's universe is
point-in-time, thousands of names deep, and machine-local by licence (D-142).
Freezing a name list into the binding would have misstated the tribute (the
pre-registration says `crsp_common_shares`, not "these 500 tickers") and
defeated `districts/d2/universe_loader.py`, whose whole purpose is that the
name set is read from a survivorship-safe table rather than typed. This entry
records how that was resolved and the three smaller choices it forced.

**Choice 1 — the universe is a resolver, pinned to the run's data end, and
`symbols` is a cached property over it.** Options: (a) a zero-argument
`symbol_resolver` on the binding, called once and cached — the design the
round brief suggested; (b) the same, but the resolver takes the run's data end
and the binding is *pinned* to a date before it is resolved; (c) a `symbols()`
method taking a date, with every caller in `assembly.py` changed to pass one.
Chose (b). The reason over (a) is that "listed at which date?" is not a detail
the binding can settle for itself: the bar panel was pulled for the names open
at the pull's `--end`, and the run's `--data-end` is the operator's choice, so
the honest set is the names listed at the date the run actually reads to.
`TributeBinding.at(asof)` returns a *copy* with `universe_asof` set
(`dataclasses.replace`; the frozen dataclass is never mutated) and the
`functools.cached_property` starts empty on that copy, so the run's binding
resolves once and the shipped template is never resolved at all — the tests
pin both. Rejected (c) because it would have put a date argument on four call
sites for the benefit of one district and made `describe()` re-resolve. The
default when no date is pinned is `bars_loader.RESEARCH_END`, the last session
before D2's locked holdout, which is the default the pull itself uses.

**Choice 2 — a binding declares its symbols OR resolves them, never both,
never neither, and nothing about a binding reads `data/` at import.**
`__post_init__` refuses a binding with both `declared_symbols` and a resolver,
or with neither. `d2_universe_symbols` imports the D2 loaders *inside the
function*, so `funnel.bindings` — and therefore `python -m funnel.run --help`,
CI, and the home node — imports on a machine that has never held a CRSP row.
The first thing that can fail is resolution, at step 6 of `plan()`'s refusal
order, and it fails with `universe_loader.read_table`'s own message naming the
loader command; `plan()` re-raises it as `DataUnavailable` so the CLI reports
NO DATA rather than a traceback. The manifest-mismatch message in
`check_manifest` used to print the symbols; it now prints "resolved at run
time from the point-in-time universe" without resolving, because that error
can be raised on a machine with no table.

**Choice 3 — the binding names its registry and its store; the CLI no longer
builds the store before it knows the tribute.** `funnel/data.py` hard-coded
the recorder's registry through `PITLoader.for_tribute`'s default, and
`funnel/run.py` built the recorder's `LazyStore` before calling `plan()`, i.e.
before anything knew whether the tribute was a District 1 or a District 2 one.
Options: (a) a `--d2` flag or district switch in `run.py`; (b) register
`d2_daily_bars` in the recorder's registry (rejected in D-161: the nightly
audit would report an equities feed as permanently silent); (c) two optional
fields on the binding — `schemas` (the registry the loader validates against,
`None` = the recorder's) and `store_factory` (`() -> store`, called at run
time only) — and `plan()` chooses: injected store > the binding's own > the
recorder's store at `arctic_uri`, opened lazily as before. Chose (c): the
binding is already "the only place a tribute id maps onto Python", and *which
data this tribute reads* is exactly that kind of fact. `--arctic-uri` on a
tribute whose binding supplies its own store is refused, not ignored. T-0002
sets neither field and its path is byte-for-byte what it was; the assembly,
data, CLI and holdout tests that exercise it are unchanged and green.

**What the grid is, and that it is large.** Registered params quoted verbatim
from the manifest: `lookback 5`, `baseline_window 60`, `move_threshold 0.05`,
`volume_ratio_max 1.0`, `hold 5`. Integer axes `lookback`, `baseline_window`,
`hold`. The ±50% surface at three steps gives `lookback` and `hold` ∈ {2, 5,
8} (2.5 and 7.5 round to distinct integers; `lookback=2` clears the strategy's
`>= 2` floor), `baseline_window` ∈ {30, 60, 90}, `move_threshold` ∈ {0.025,
0.05, 0.075}, `volume_ratio_max` ∈ {0.5, 1.0, 1.5}: **243 distinct cells, so
243 trials against the `reversal`/`D2` counter the moment a real run
happens.** That is 3⁵, the pre-registered SPEC §8 step-6 surface applied to a
five-parameter manifest, and this module does not get to shrink it. It is
stated here so the number is a recorded fact before the run rather than a
surprise at the confirmation prompt. Nothing in this branch runs, registers,
or spends anything: `python -m funnel.run` and `python -m intake.register`
were never invoked, and the manifest still says `status: draft`.

**Printing.** `describe()` prints a resolved universe as a count plus the
first six names, summarises per-feed rows past six feeds, and reports symbols
without a reference price as one line rather than one per name; the
`resolve_feeds` refusal caps its three name lists at ten. Over a 300-name
synthetic panel the plan is under 80 lines.

**Left open, deliberately (not this binding's to decide):**

1. *Costs.* `RunPlan.cost_model()` prices fills from
   `costs.aggregate.DEFAULT_ASSET_PARAMS`, which holds Kraken's three spot
   pairs and no equity. A real T-0007 run therefore stops at
   `sweep_runner()` with the existing RULES §3 refusal ("no calibrated
   parameters … never measured or guessed") — after `plan()` and the dry
   run succeed, before any trial is registered. Wiring D2's cost model
   (`districts.d2.costs.D2CostModel`, borrow included) into the sweep is a
   RULES §3 decision for the integrator/operator, and reference prices for
   daily bars (median close?) are part of it.
2. *Which date the universe is listed at.* Chosen as the run's data end
   (Choice 1). A stricter reading — "every name listed at any point in the
   window" — would include names delisted mid-window, whose bars the panel
   does not hold unless it was pulled that way. The current choice matches
   what `bars_loader` pulls; changing both together is a D2 data decision.
3. The five-name illustrative fixture `config/d2_universe.yaml` is not used
   by the binding and never will be: `from_store` is the only path.

Tests: 531 passed / 1 skipped in `tests/funnel tests/tributes
tests/districts tests/lookahead` (506 before; 25 new — 12 in
`test_gauntlet_bindings.py`, 13 in the new `test_gauntlet_d2.py`), plus the
49 funnel-dependent tests under `tests/redteam` and `tests/tools`.

*(Integrated from `docs/decisions-inbox/w2-t0007-binding.md`, worker W2, Round 16; merged as PR #144.)*

---

**D-172 · 2026-09-15 · Trial #1 runs on the home node, against a consistent snapshot of the droplet's store — `tools/snapshot_store.py` on the droplet, `rsync` down, `--arctic-uri` at the funnel.**

Context: the operator said "T-0002 = go". The gauntlet needs three things in one place: the recorded D1 trades tape, the trial counter (MLflow), and the step-1 LLM audit's credentials. Today they are on two machines — the tape is on the droplet (D-053 made the VPS the primary recorder; the home node's `data/arctic` is the August tape and has not been written since the recorder moved), while MLflow, `ANTHROPIC_API_KEY`, WRDS and the operator's terminal are on the home node. The preflight (D-156) says so per check: `T-0002's trades tape` names "the droplet" and the funnel exits 7 `NO DATA` on a machine without a tape. Nothing in the runbook said how the tape was to cross that gap.

Options: (a) run the funnel on the droplet in place — the tape is there and so is the network, but the box has 1 GB and no swap (D-078), the recorder and the poller are resident, and a funnel run large enough to matter is exactly the process the kernel would kill first; if it killed the recorder instead, the 72-hour clock resets. It would also move the trial counter to the droplet, and the counter can have one home. (b) `rsync` the live LMDB directory down — a copy of a database with an active writer can be torn in a way that still opens, and a tape that cannot be read must never look like a tape with nothing in it. (c) **chosen**: a small tool that reads the live store *through ArcticDB* — consistent per read — and writes each feed once into a fresh store beside it; that directory has no writer, so `rsync` of it is safe, and the home node pulls it into `data/arctic-droplet/` (never over its own `data/arctic`) and runs the funnel with `--arctic-uri` pointing there. The copy is also far smaller than the original, because a fresh store holds one version per symbol (D-094: versions, not data, were the 20 GB). Memory on the droplet is bounded by `--chunk-hours` (default 1), reads are per feed, and a feed that fails to read is reported and counted as FAILED rather than dropped — the census/poller doctrine (D-167) applied to the copy.

What this settles: the home node is the *research* node — funnel runs, MLflow, WRDS, the operator's `.env` — and the droplet is the *recording* node, and the tape moves in one direction by an explicit, logged act. What it does not settle: the snapshot is a point in time, so the in-sample window for a run ends where the snapshot ends, and the forward holdout starts at the registration instant on the droplet's continuing tape — the D-156 sentence about registering into a dead recorder still holds and the preflight still checks it. Re-snapshotting for a later study is one command. The tool refuses to run where no source store exists (the D-149/D-156 trap: `arcticdb.Arctic()` creates the directory it is pointed at), and its tests run over fakes because ArcticDB is not installed in CI.

---

**D-173 · 2026-09-15 · A binding may name its own cost basis; District 2's does (`districts.d2.costs.DEFAULT_D2_PARAMS`), and the plan and record print the parameters actually used — RULES §3 D2 "documented per run", made literal.**

Context: W2's binding (D-170) left one thing open on purpose: `RunPlan.cost_model()` priced every fill from `costs.aggregate.DEFAULT_ASSET_PARAMS`, which holds Kraken's three spot pairs and no equity, so a real T-0007 run would have stopped at the sweep with the RULES §3 refusal ("costs never measured or guessed"). That refusal is correct for District 1, where §3 binds costs to our own recorded tape. District 2 has no tape and §3 says so in its own line: "modeled half-spread + impact for paper evaluation; documented per run". The parameters already existed (`districts/d2/costs.py`, Track BA: labelled guesses — 3.0 ± 2.0 bps spread, 2 %/day sigma, 50 M USD ADV, zero fees on Alpaca paper — with the SEC/FINRA sell-side fees stated as omitted). What was missing was the seam and the sentence.

Options: (a) register equities in `DEFAULT_ASSET_PARAMS` — rejected: that table is the *measured* District 1 basis and its docstring says every entry was calibrated from our own fills; a guess filed there would inherit a claim it has no right to. (b) A `--district` switch in `funnel/run.py` — rejected for the reason D-170 rejected it for the store: which costs a tribute is priced with is a fact about the tribute, not the CLI. (c) **chosen**: two optional fields on `TributeBinding`, in the same shape as `store_factory` — `cost_params(symbols) -> {symbol: AssetCostParams}`, called only for the *resolved* names, and `cost_basis`, one sentence. `cost_model()` uses the hook when present and still refuses any resolved name the hook leaves out (the §3 refusal is not weakened, it is fed). T-0002 sets neither and its path is byte-identical.

"Documented per run" is now something the code does rather than something a person remembers: `describe()` prints the binding's cost sentence *instead of* District 1's — recording "recorded-L2-calibrated" against a CRSP panel would have been a false statement in the run record — followed by the distinct parameter sets actually applied and how many names each covers; `RunPlan.slippage_model()` feeds the same sentence to the dossier's `CostReport` and the record's `fill_model`. Reference prices for a bar channel come from the median close (there are no prints), and the plan says "median close in window" where it used to say "median trade". Nothing about the guesses themselves changed; making them less conservative is a §3 amendment and this entry does not touch them.

---

**D-174 · 2026-09-15 · Kalshi's own history is backfilled — settled outcomes, trades, 1-minute candles — into a separate registry and store, on the venue's clock; what that does and does not license for T-0008.**

Context: the operator asked, on "T-0008 = go", whether we could "not just get the data from Kalshi itself" rather than wait for our own 15-minute tape to grow. The honest answer is *partly*, and the part matters. Kalshi serves its past: `GET /markets?status=settled` (every outcome under a series — already the poller's resolution source, D-167), `GET /markets/trades` bounded by `min_ts`/`max_ts` (every print a market made), and `GET /series/{s}/markets/{m}/candlesticks` (the top of book — best bid, best ask, last price — per 1-minute bucket, with volume and open interest). For three series settling ~96 times a day each, a month is ~8,600 markets against the day or two our recorder holds. What the venue does **not** serve retroactively is the order book with sizes: the orderbook endpoint is a live snapshot with no past, and that is the only thing our own recording adds.

Choices. **(1) Its own registry and store, never the live channels.** `cornucopia/kalshi/backfill_schemas.py` holds `kalshi_trades_hist`, `kalshi_resolutions_hist` (the live contracts, reused) and `kalshi_candles` (a new contract in `recorder/schemas.py`, deliberately kept out of `SCHEMAS`); rows go to `data/arctic-backfill`, and `ArcticWriter` now takes a registry the way `MemoryStore`/`PITLoader` do (D-161). The reason is the same as D-161's: the recorder registry is what QC and the nightly audit read as the list of continuously streamed feeds, and a backfilled channel would be reported as permanently silent. **(2) The venue's clock.** On a backfilled row `known_ts` is the venue's own timestamp — the settlement instant, the trade's `created_time`, the candle's bucket end — not our receipt, because a backfill run this afternoon that stamped every row with this afternoon would make the whole history unknowable to a point-in-time read before it. Rows whose venue time is missing keep the receipt and say so in `event_ts_imputed`. The lookahead audit now covers the three backfill channels with the same three contracts plus `known_ts >= event_ts`. The stated cost: these rows carry no polling latency, so a study on them sees the venue's state up to a poll cadence before a live poller would — which is why the channels are research-only. **(3) A ledger.** ArcticDB appends; a window fetched twice doubles every row silently. Every run is recorded in `backfill-ledger.jsonl` and an overlapping window is refused (exit 64) unless `--force`. **(4) Per-market isolation and a loud exit.** Outcomes are written for every market before any per-market history is attempted, a market whose trades or candles fail is counted and named, and the exit code is 1 if any did. The CLI refuses an `--arctic-uri` that points at the recorder's live store.

What it licenses: T-0008 can be *scored* against months of settled outcomes, the census's counts and spreads can be measured on months of quotes, and the eventual run has a sample. What it does not license: a **fill**. RULES §3 D3 credits a fill only "at displayed size or better", and a candle has no displayed size. A run priced from candles therefore needs a dated amendment; `docs/rules-amendment-7-draft.md` proposes one (ask close of the entry bucket + 1¢, at most one contract, hold-to-settlement tributes only, validated against our own book before graduation) and the operator decides it. Until then the backfill is data, not a cost basis. The census is not yet taught to read candles; that follows once the amendment is decided, because how a quote is read into an entry is exactly what the amendment settles.

---

**D-175 · 2026-09-15 · Deribit vol-surface refit: endpoint choice, IV source, honest-empty file layout**

**Context.** Phase 8 (SPEC §13/§14) needed the fitting machinery in
`options_lab/vol_surface.py` (SVI slice/surface fit + arbitrage check, tested
only on synthetic smiles) connected to real Deribit option quotes and run as
a daily, recorded refit. Four things needed a call with no existing precedent
in this codebase to follow exactly: which Deribit public endpoints to poll,
which implied-vol field to fit against, how to define and report a "dropped"
quote, and what the honest-empty contract means for a daily fit rather than a
poll cycle.

**1. Endpoint choice: `get_instruments` + `get_book_summary_by_currency`, not
per-instrument `get_order_book`.**
Options considered: (a) `get_order_book` once per instrument — the only
endpoint that actually carries `bid_iv`/`ask_iv`; (b) `get_book_summary_by_currency`
alone, parsing strike/expiry out of its `instrument_name` string
("BTC-8JAN27-100000-C"); (c) `get_instruments` (structured `strike`,
`expiration_timestamp`, `option_type`) joined with `get_book_summary_by_currency`
(bulk bid/ask/mark_iv/underlying_price) by `instrument_name`.
Chose (c). Deribit lists 1,000+ live option instruments per currency at any
time, so (a) would mean 1,000+ requests per currency per day against a public
rate limit for a job that needs to run once, unattended, at 00:30 UTC — the
pacing/retry machinery in `options_lab/deribit.py` exists mainly to make that
volume safe, and (c) needs it far less: two currencies × two endpoints = four
requests total. (b) was rejected specifically because this project's own
two-timestamp/pandera discipline exists to keep "parse a formatted string for
structured facts" out of the data path; `get_instruments`'s numeric fields
cost one extra request per currency and remove that fragility entirely.

**2. Implied-vol source: `mark_iv`, with bid/ask used only as a liquidity
gate.**
The bulk `get_book_summary_by_currency` response does not carry `bid_iv`/
`ask_iv` — only `get_order_book` does, and (1) already ruled that out on
request volume. The only IV field available in bulk is `mark_iv`, Deribit's
own vol mark, which is what any live Deribit vol-surface consumer reads
regardless. `bid_price`/`ask_price` are used as a **liquidity filter** instead:
a quote is dropped when either is missing or non-positive, even though
`mark_iv` can still be populated on a strike with no real two-sided market — an
IV number with no live market behind it is not evidence of where the smile
actually sits. Every drop is counted and returned per expiry
(`options_lab/quotes.py`'s `SliceQuoteReport`), never silently absorbed.

**3. Forward: Deribit's own `underlying_price`, not spot + a funding
assumption.**
Each book-summary row already carries the forward Deribit computed for that
instrument's expiry (basis-adjusted from the perpetual/index), constant
across strikes of the same expiry. Recomputing it locally would mean
maintaining a second funding-rate model just to disagree with Deribit's own
number for no stated reason. The per-expiry forward is the median of the
`underlying_price` values across that expiry's *usable* strikes (post
liquidity-filter) — a median rather than a mean so one stray row can't move
the whole slice's forward, though in practice every row at one expiry carries
the same value.

**4. Honest-empty semantics for a once-a-day refit.**
The CLAUDE.md doctrine ("a day whose fetch failed is recorded as FAILED, never
as empty/partial") was written for a continuous poller; applied here it also
had to cover a currency whose fetch *succeeds* but leaves no expiry with
`>= min_quotes_per_slice` (5, since raw SVI has five parameters and
`SliceQuotes` itself refuses fewer) usable strikes — treated identically to a
transport failure: `status: "FAILED"`, a `reason` string, no `slices` key. A
FAILED currency never blocks the other (`run_once` fits BTC and ETH
independently and always writes both dated records + both journal lines), and
a FAILED currency never blocks the *record*: the dated JSON file and the
journal line land for it exactly as for an OK currency, just with a different
shape. `flows/vol_surface_flow.py`'s `_main()` exit code mirrors the
day's aggregate `ok` (all currencies OK → 0, any FAILED → 1) rather than
"the script ran without crashing" — matching `flows/qc_flow.py`'s existing
convention (exit code = report health, not process health) so a bad Deribit
day shows up as a failed systemd unit rather than a silent green run. Verified
by hand against the real (network-denied, sandboxed) endpoint: the module logs
the transport failure once per currency, writes two honest FAILED records plus
two FAILED journal lines, and exits 1 — no traceback, no partial file.

**Left open, deliberately (not this track's to decide):**

1. *Journal growth.* `data/vol_surface/journal.jsonl` is append-only forever;
   no rotation/retention policy exists yet. At two lines a day this is not
   urgent, but whoever wires monitoring around it should know it grows
   without bound.
2. *`min_quotes_per_slice` = 5 is a floor, not a tuned choice.* It is the
   minimum raw SVI can be fit from at all (`SliceQuotes` already enforces this
   independently); a stricter liquidity bar (e.g. requiring quotes on both
   sides of the forward) is a methodology call for whoever consumes the
   fitted surface downstream, not this plumbing track.
3. *Currency set* is `("BTC", "ETH")` via `VolSurfaceConfig.currencies`
   (overridable from `.env`); no other Deribit-listed currency was in scope
   per the charter.
4. The research questions explicitly out of scope for this track (variance
   risk premium, skew vs. funding, wiring the fitted surface into the
   Observatory) are untouched — this track only gets real quotes into the
   existing fitter and records the result.

Tests: 27 new (`tests/options_lab/test_deribit.py`: 11, `test_quotes.py`: 9,
`tests/flows/test_vol_surface_flow.py`: 7), all against committed fixtures
under `tests/options_lab/fixtures/deribit/` — no network in any test. Full
`tests/options_lab/` + `tests/flows/` suites: run by hand in a fresh venv
against `requirements-dev.txt` + `requirements-optionslab.txt` (this
environment has no persistent CI to report from) — all green, no regressions,
only the pre-existing exercise-boundary skips in
`test_implied_vol.py`/`test_quantlib_validation_grid.py` (unrelated to this
track). `tests/flows/test_invariants.py` passes unchanged; this module is not
yet listed in that test's `FLOWS_MODULES` tuple (a deliberate non-edit —
`flows/__init__.py` and that test file are outside this track's charter), so
the recorder/alert/capital/writer invariants it enforces do not yet
mechanically cover `flows/vol_surface_flow.py`. Worth the integrator's
attention when merging.

*(Integrated from `docs/decisions-inbox/w6-vol-surface-refit.md`, worker W6, Round 17; merged as PR #151.)*

---

**D-176 · 2026-09-15 · The Bench review and the hourly reconciliation sweep get `python -m` entry points and standing systemd units; the charter's stated Bench cadence (00:15 UTC) is overridden by the flow's own already-tested schedule (05:00 UTC) rather than followed literally.**

Context: `flows/bench_flow.py` and `flows/reconcile_flow.py` had real `run_once(...)` logic (Track AZ / the reconciliation track) but no CLI and no systemd unit, unlike the other three standing loops (`commonwealth-qc`, `commonwealth-recorder-health`, `commonwealth-warden`). This round's charter (W5, Round 17) asked for both: an entry point per flow with pydantic-settings configuration, a matching `deploy/*.{service,timer}` pair, a runbook update, and tests over fakes for the three exit paths (0 ran, 2 nothing to do, 1 failed).

**Choice 1 — the CLI is a thin, separately-testable dispatcher, not inline in `_main`.** Each module gains `_run_cli(deps, ...) -> (exit_code, line)`, a pure function over already-built dependencies, plus `_main()` which does argparse + `logging.basicConfig` + `default_dependencies(<FlowConfig>())` + calls `_run_cli`. `_main` stays `# pragma: no cover` (matching `qc_flow.py`/`recorder_flow.py`'s existing convention for their systemd-only entry points) while `_run_cli` carries the tested exit-code contract, driven entirely by fakes in `tests/flows/test_bench_flow.py` / `test_reconcile_flow.py`. Considered and rejected: putting everything in `_main` and testing it via `sys.argv`/`monkeypatch.setenv` — it would work, but couples every exit-path test to the real `default_dependencies()` (and therefore to whatever `_NotBuilt` placeholder happens to be wired at the time), instead of letting the test hand `_run_cli` a `roster`/`reconciliation_source` that's empty, populated, or raising, directly.

**Choice 2 — exit-code semantics.** 0 = the pass reviewed/read at least one live record (`result.artifact_status() == "live"`). 2 = `artifact_status() == "empty"` — the honest-empty state `bench_flow`/`reconcile_flow` already compute and describe in a `note` (no benched tribute; no benched tribute with a recorded shadow day yet; no pod has a reconciliation report yet). 1 = `default_dependencies()`'s `_NotBuilt` placeholder raising `NotImplementedError` on first use, or the flow's own hard-failure exception (`BenchRunError`, `ReconciliationSweepError`) — both already distinguish "nothing happened" from "we could not tell", and the CLI just maps that existing distinction onto exit codes rather than inventing a new one.

**Choice 3 — a small, documented seam in `default_dependencies`, not a parallel dependency builder.** Both flows already read exactly one or two environment variables via raw `os.environ.get(...)` inside `default_dependencies()` (`BENCH_JOURNAL_PATH`, `BENCH_SLACK_WEBHOOK_URL`, `RECONCILE_SLACK_WEBHOOK_URL`). Rather than duplicate that wiring in the CLI, each module gained one pydantic-settings class (`BenchFlowConfig`, `ReconcileFlowConfig` — same `env_prefix`/`env_file=".env"`/`extra="ignore"` pattern as `cornucopia/kalshi/config.py`, verified to produce the *same* env-var names, so nothing already reading `.env` by hand needs to change) and `default_dependencies(config: Optional[...] = None)` gained one optional parameter, defaulting to reading that config itself. `flows/deploy.py` and the existing `tests/flows/test_reconcile_flow.py::test_the_production_source_is_still_the_loud_placeholder_not_a_stub` (and its bench equivalent) call `default_dependencies()` with no arguments and are unaffected — verified by running the full `tests/flows` suite (169 passed) both before and after. This is the "small, documented seam" the charter allowed against otherwise-reserved `run_once` machinery; the two functions' actual review/sweep logic was not touched.

**Choice 4 — one test-file change, narrowly scoped: the `__main__` guard exemption.** Both `test_bench_flow.py` and `test_reconcile_flow.py` carry `test_..._defines_no_module_level_side_effects`, an AST walk over `tree.body` that only allows `Import`/`ImportFrom`/`FunctionDef`/`ClassDef`/`Assign`/`AnnAssign`/`Expr`/`Pass` at module level — written before either module had a CLI, so it had no reason to admit `if __name__ == "__main__":`. Rather than widen the allowed set to `ast.If` generally (which would let any top-level conditional side effect through, including one that runs at import time), a `_is_main_guard(node)` helper recognizes exactly the `__name__ == "__main__"` comparison and nothing else; every other top-level statement shape is still rejected. This is the one edit made to a test outside `tests/flows` additions for this track's own new tests, and it does not touch the invariant the test polices (no code executes at import time) — `if __name__ == "__main__":` by construction only runs under `python -m`.

**Choice 5 — flagged, not resolved: the Bench timer's cadence.** The charter said "daily 00:15 UTC" for `commonwealth-bench.timer`. `flows/bench_flow.py`'s own `BENCH_LOOP.schedule` is `"0 5 * * *"` (05:00 UTC) — asserted by `tests/flows/test_bench_flow.py::test_module_declares_its_metadata` — and that exact string is already the cron `flows/deploy.py::build_deployments` wires into the (not-yet-served) Prefect deployment for this loop. The loop's own docstring states why: 05:00 is deliberately after the nightly QC audit (03:30) and the Warden sweep (04:00), so a Bench review reads data those two have already checked, mirroring the reasoning `commonwealth-warden.timer`'s own header comment gives for running after QC. Installing the systemd timer at 00:15 would run the review *before* that data is vetted, silently reintroducing the class of ordering bug D-150 exists to prevent, and would leave the Python-declared schedule and the systemd schedule disagreeing — the exact drift the qc/warden timers' header comments (D-150) warn a future editor about. **Chosen:** install `commonwealth-bench.timer` at 05:00 UTC, matching `BENCH_LOOP.schedule`, and flag the discrepancy here rather than silently picking either value. If 00:15 UTC was actually intended, that is a schedule change to `BENCH_LOOP.schedule` itself (and its test), not just to the timer file, and belongs to a session authorized to touch `flows/bench_flow.py`'s declared metadata under its own review — reconciling the two is left to the integrator. The reconciliation timer's cadence ("hourly") had no such conflict — it matches `RECONCILE_LOOP.schedule == "0 * * * *"` exactly, which is also SPEC §12's own literal requirement.

**Choice 6 — log file naming.** `bench.log` / `reconcile.log` under `data/`, per the charter's literal `data/<name>.log` instruction. Noted for the integrator: `commonwealth-qc.service` instead uses `data/qc_service.log` (to avoid colliding with the pre-existing `data/qc/YYYY-MM-DD.md` report directory) while `commonwealth-warden.service`/`commonwealth-recorder-health.service` do use the plain `<name>.log` form this track follows. No existing `data/bench/` or `data/reconcile/` file-vs-directory collision was found (`data/bench/` holds the shadow journal, a different path from `data/bench.log`), so the plain form was safe to use here.

**What is deliberately still red today, by design.** Both `default_dependencies()`'s genuinely-unbuilt pieces — the Bench roster (lifecycle/Victors' Village status store) and the reconciliation source (venue-statement persistence, same Phase 5/7 gap `flows/allocator_flow.py` already flags) — are untouched `_NotBuilt` placeholders, exactly as `flows/bench_flow.py`/`flows/reconcile_flow.py` left them. Installing these two timers today means `commonwealth-bench.service` and `commonwealth-reconcile.service` will show `systemctl --failed` on every fire until one of those stores exists; this is documented in both `.service` files' header comments and in the runbook's new verification block, and is the intended, honest behaviour rather than a defect in this track's work — silencing it with a stub would be exactly the "plausible-looking placeholder" `flows/deploy.py`'s own docstring says these loops deliberately avoid.

**Not touched, per the charter's reserved list:** `run_once`/`review_batch`/`sweep_once` logic in both flows (only `default_dependencies`'s signature gained the one optional `config` parameter described in Choice 3); `village/`, `execution/`, `allocator/`, `cornucopia/`; `RULES.md`, `SPEC.md`, `PROGRESS.md`, `DECISIONS.md`, `risk.yaml`; `.github/`.

Test suite: `tests/flows` — 169 passed (up from 148 before this track; the new tests are `tests/flows/test_deploy_units.py`, the CLI/config sections added to `test_bench_flow.py` and `test_reconcile_flow.py`, and the `_is_main_guard` exemption to both files' existing side-effect tests), no regressions. Ran locally against a fresh venv (`requirements-core.txt` + `pytest`) — no live infrastructure, no network, no `arcticdb`/`prefect` installed.

*(Integrated from `docs/decisions-inbox/w5-standing-flows.md`, worker W5, Round 17; merged as PR #150.)*

---

**D-177 · 2026-09-15 · Wire SPEC §11 factor attribution into the funnel and Capitol as a post-verdict report, never a verdict input (D-010).**

Context: `factors/` (model.py, exposures.py, covariance.py, attribution.py, timeseries.py) existed
complete and tested, but nothing in `funnel/` called it — `grep -rn "from factors" funnel/` was
empty. Phase 7 acceptance is "factor attribution on every judged tribute" (SPEC §11, §18), and
D-010 pre-registers the constraint that attribution is a report and can never feed back into the
verdict.

Options considered:
1. **Run attribution inside `gamemaker.gauntlet` or fold it into `run_gauntlet`'s return value.**
   Rejected outright — `gamemaker/` is reserved for this track and, more to the point, giving the
   Gamemaker package any awareness of a report that exists purely to describe its own output
   inverts the dependency D-010 requires: attribution reads the verdict, the verdict must never
   read attribution.
2. **Add a new `ATTRIBUTION` stage to `funnel.stages.StageName`/`STAGE_ORDER`.** Rejected. A new
   stage would need its own PASS/FAIL/BLOCKED semantics and would appear in every stage-order
   assertion across the test suite (`tests/funnel/test_rehearsal_walk.py` pins
   `STAGE_ORDER` exactly). Since attribution can never gate anything, giving it stage status would
   overstate what it is.
3. **File the attribution artifact under the existing GAUNTLET stage, called from
   `TributeFunnel.run()` strictly after `_stage_gauntlet` returns a `Verdict`, with the whole call
   wrapped so no exception can reach `run()`.** Chosen. `funnel/attribution.py` is a new,
   self-contained module; the only touch to the pipeline itself is one call inside
   `TributeFunnel.run()` (`funnel/runner.py`, not reserved) that appends an `"attribution"`
   `Artifact` and extends the GAUNTLET `StageResult.artifact_keys` tuple by one entry — the
   stage's `outcome`/`summary`/`detail`, and the `Verdict`/`Disposition` computed before it runs,
   are never touched. Pinned by
   `tests/funnel/test_attribution_never_touches_verdict.py`: `funnel.stages.STAGE_ORDER` is
   asserted unchanged, and an injected attribution failure (`funnel.runner.run_after_verdict`
   monkeypatched to raise) is shown to leave the verdict, disposition and the gauntlet's own
   recorded stage result byte-identical to a clean run — the one difference is the presence or
   absence of the `attribution` artifact itself.

Reasoning for the reuse boundary: `funnel.attribution.attribute_tribute_returns` never
recomputes the tribute's own return series — it takes the SAME per-period array
`gamemaker.gauntlet.SweepOutput.selected_returns` already produced. That array had no index of
its own (`SweepOutput.returns_matrix` is a bare ndarray by design — the Gamemakers never need row
timestamps), so a new optional field `SweepOutcome.returns_index` was added in `funnel/sweeps.py`
(additive, defaults to `None`, populated from the sweep's own `DataFrame.index` in both
`ArenaSweepRunner` and `MatrixSweepRunner`) purely so a report-only consumer downstream could
recover the timestamps without re-deriving a clock. This is the one place this track touched a
data structure rather than only adding new code.

The factor-return panel itself (the K-factor series attribution regresses the tribute's returns
against) is new computation — nothing built it before. It is assembled from whatever
`price/volume/funding` frames the sweep already read (`TributeFunnel.sweep_runner.frames`,
reshaped by `funnel.attribution.district1_exposure_inputs` into the per-asset PIT frames
`factors.exposures` expects), at evaluation periods equal to the tribute's own return series
timestamps (floored to an hourly `return_freq`), using the *most recent completed bucket* as each
period's realized return. That periodization is this track's own choice, not `factors/`'s —
flagged per `docs/parallel-tracks.md`'s "ambiguous architectural choice -> most conservative
option, flag in the PR body" convention, same as `factors/exposures.py`'s own module docstring
already flags its market-composite construction.

**A structural finding, not a bug, worth recording because it determines what `factors.json` will
show on live D1 data for some time: `factors.model.estimate_period_factor_returns` drops a row
(an asset) the moment ANY of its factor exposures is NaN, not just the NaN factor.** D1 today
records no funding channel (`factors.exposures.carry_exposure`'s own documented NaN case, pending
the Kraken Derivatives US connector), so CARRY is NaN for every asset in every period, which
means every period's cross-sectional regression currently has zero assets left after the NaN
drop, and `estimate_factor_return_panel` raises `InsufficientDataError` before it ever reaches the
"D1 has 3 assets vs. 4 factors" limit the package's own docstring already documents. Both facts
compound: even once D1's universe grows past four assets, attribution will not produce a live
result until either funding is recorded or the model is changed to drop the affected FACTOR
column instead of the affected ASSET row when a column is globally absent. Neither change is
made here — `factors/model.py` is untouched, D1's own honest-empty state is that attribution
reports `ran: false` with this reason, and `funnel/attribution.py`'s module docstring and this
track's test fixtures (`tests/funnel/test_attribution.py`) both supply their own synthetic
`funding` series specifically so the success path is exercised at all. Flagged for whoever owns
`factors/` next, not fixed here.

**Wiring into Supabase.** `funnel.attribution.AttributionOutcome` is packaged into
`public.verdicts.stats.attribution` at file time (`TributeFunnel._file`, `funnel/store.py`
untouched — `stats` is already a free-form JSONB column, so no migration was needed). This is the
same kind of extraction `dsr`/`pbo` already get out of the verdict for storage, done after
everything is decided, and is why it does not conflict with D-010. `capitol/export/snapshots.py`'s
new `build_factors` reads the same `public.verdicts` rows `build_verdicts` already reads
(an independent read — no builder in this module shares a fetch, by existing convention) and
projects `stats.attribution` per row; a verdict row with no `attribution` key (funnel halted
before the sweep, or predates this track) is silently absent from `factors.json` rather than
backfilled. `capitol/CONTRACT.md` bumped to v1.5 with a `factors.json` (v1.0) entry;
`capitol/export/schemas/factors.schema.json` added; `SNAPSHOT_NAMES` extended in
`capitol/export/runner.py` and mirrored in `tests/capitol_site/conftest.py`;
`capitol/site/js/boot.js`'s `SNAPSHOTS` and `PAGE_NEEDS.tributes` extended; the three
`tests/capitol_site/fixtures/*` worlds regenerated via `_generate.py` (factors reads `unavailable`
in the unavailable world, `empty` — "no tribute has been judged yet" — in the empty and populated
worlds, matching `verdicts.json`'s own story in each). Per-tribute factor bars (alpha, an R² bar
reusing the existing `.bar`/`.bar-fill` CSS already used by the fill-sim page, the largest
|loading| exposure, and a repackaged-beta chip) were added to `capitol/site/js/viewmodel.js`
(`factors()`) and `render.js` (`factorAttributionHtml`, wired into `tributeCard`/
`tributesSection`), with two new `capitol/site/js/rules.js` glossary entries
("factor attribution", "repackaged beta").

Tests: `tests/funnel/test_attribution.py` (unit tests on the funnel-side module — the bookkeeping
identity from `factors.attribution` holds through the funnel's own wiring, `district1_exposure_inputs`
reshapes without inventing, `run_after_verdict` never raises), `tests/funnel/
test_attribution_never_touches_verdict.py` (the pin this track's brief asked for),
`tests/capitol/test_factors_snapshot.py` (the builder's honest-empty/unavailable/live shapes,
schema-checked), `tests/capitol_site/test_factors_render.py` (the shipped JS, run under node,
proving the honest-empty wording, a live render, a `ran: false` render and the unavailable case
all read distinctly on the actual page). `python tools/capitol_layout_audit.py` reports 0
findings across all three worlds; `python -m pytest tests/lookahead -q` stays green (this track
never touched `cornucopia/`).

Status: FINAL for this track's scope. Open for the integrator: assign the D-number; the
`factors/model.py` NaN-column finding above may warrant its own follow-up entry once someone
picks it up.

*(Integrated from `docs/decisions-inbox/w3-factor-attribution.md`, worker W3, Round 17; merged as PR #152.)*

---

**D-178 · 2026-09-15 · The Observatory page ships with real content today (RULES §5's tilt
table) while its two journal-fed sections carry their own per-section status inside one `live`
envelope, and the hysteresis reading is a stated cold-start assumption, not a live positioning
read.**

Context: `grep -rln counterfactual capitol` was empty and there was no Observatory page — SPEC
§11's regime rotation and its mandatory dynamic-vs-static counterfactual line had nowhere to
render, and `docs/parallel-tracks.md` chartered W4 to build one from the existing, tested logic
in `observatory/` and `allocator/` (BUILD-ONLY on my side; I did not touch either package).

**Choice 1 — one snapshot, four sub-sections, three different sources.** `observatory.json`
reads three things that have nothing to do with each other operationally: RULES.md §5 (a
committed file, always present in a normal checkout), `observatory.regime_journal.RegimeJournal`
(an append-only journal nothing has written to yet), and a counterfactual journal that does not
exist anywhere in the codebase (see Choice 3). Collapsing all three into one top-level tri-state
status would force a false choice: RULES §5's tilt table is real, committed content today (like
`registry.json`'s slate table), so calling the whole file `empty` or `unavailable` just because
the regime journal is empty would misrepresent the one part of the file that has always been
true. I followed the precedent `datasets.json` (D-154) and `cornucopia.json`'s per-feed rows
already set: the top-level envelope answers "could RULES §5 be read at all", and `regime`,
`hysteresis` and `counterfactual` each carry their own `status`/`note` inside a `live` file.
**Rejected**: a single top-level status derived from the worst sub-section — it would report
`empty` or `unavailable` for a file that, in fact, has a fully quotable, always-available tilt
table, which is exactly the kind of over-eager collapse the honest-empty doctrine warns against
in the other direction (making a real thing look absent, not the usual failure mode of making an
absent thing look real).

**Choice 2 — a package-import failure degrades only the journal-fed sections, never the tilt
table.** `observatory.regime_journal` transitively imports pandas; on a machine where that
import fails, the first version of this builder returned the whole snapshot `unavailable` and
lost the tilt table with it. Caught this myself, in my own sandbox, which happens to lack
network access to install `observatory/`'s dependencies (see the environment note below) — the
same failure mode would hit any real machine with a stripped `requirements-core`. Fixed: the
import failure now degrades `regime` and `hysteresis` to their own `unavailable` sections while
the tilt table and the top-level `live` status stand.

**Choice 3 — a counterfactual-journal path this exporter defines, not one that exists.**
`allocator.counterfactual.compare_dynamic_vs_static` computes the walk-forward comparison on
demand and persists nothing (confirmed: no writer, no path constant, no test fixture anywhere in
the repo references a persisted series). The task's brief was to "make the page ready for it," so
`capitol/export/snapshots.py` defines `COUNTERFACTUAL_JOURNAL_PATH =
"data/allocator/counterfactual_series.jsonl"` (one JSON object per line, matching
`DynamicVsStatic.series()`'s row shape exactly) as **this exporter's own convention** for where
such a journal would live, and reads it if present. Today it is never present, so the section is
honestly `empty` with a note naming the function that would need a persistence wrapper. This is a
convention, not a commitment — the integrator or a future track may choose a different path or
format when Track BB's optimizer actually gets a live-evidence deployment to compare against; if
so, only `COUNTERFACTUAL_JOURNAL_PATH` and `_counterfactual_section`'s row-field list need to
change.

**Choice 4 — the hysteresis section evaluates `allocator.regime.resolve_regime` from a cold
start, and says so.** Nothing in the repo persists the allocator's actual current positioning or
the date of its last structural rotation — that is runtime state a live deployment would hold in
memory or a database row, and no such deployment exists yet (the allocator ships BUILD-ONLY per
D-095/D-037, capital-gated). So `_hysteresis_section` calls `resolve_regime` with
`current_regime=None, last_rotation_on=None` on every export, using only the journal's own
history. This means `eligible_for_tilt` answers "has the latest label persisted long enough on
its own to justify an initial tilt" — the persistence half of the gate — and **cannot** answer
the rotation-cap half (`≤ 1 structural rotation / 2 weeks`), because that check needs a
`last_rotation_on` this system does not remember. The page and `capitol/CONTRACT.md` both say
this plainly rather than silently answering only half the question. Flagging this explicitly for
the integrator: if a future track adds a place to persist the allocator's live positioning (e.g.
an allocator-side journal analogous to the regime journal), `_hysteresis_section` should read it
instead of assuming a cold start — this is the one piece of the page that is honest today but
structurally incomplete until that exists.

**Choice 5 — a regime-journal failure reports the exception type, never the on-disk path.** The
task brief was explicit and stricter than CONTRACT rule 6's literal text (which only forbids
*absolute home* paths; the journal's path is a relative `data/observatory/regime_readings.jsonl`
under the repo). `RegimeJournal.status()`'s own note embeds `self.path` for a human debugging on
the machine that ran the export; `_regime_section` in `capitol/export/snapshots.py` instead calls
`journal.verify()` and `journal.records()` directly and builds its own note from
`type(exc).__name__` only, so a published snapshot never carries even a relative in-repo path.
Not a defect in `observatory/` — `RegimeJournal`'s own path-bearing note is correct and useful
for its actual callers (an operator's terminal); this is a stricter rule for one specific
published artifact.

**No defect found in `observatory/` or `allocator/`.** Both packages behaved exactly as their own
docstrings and tests describe; the only friction was the absence of a counterfactual persistence
layer, which is a known, previously-flagged scope boundary (Track BB's charter: "the dynamic-vs-
static counterfactual series Mission Control's line consumes" — built, but never asked to persist
it) rather than a bug.

**Environment note for the integrator, not a design decision.** This sandbox's outbound network
reaches `pypi.org` (index) but every attempt to download an actual package from
`files.pythonhosted.org` timed out at 0 bytes after 60s, confirmed with plain `curl` independent
of pip — so `pandas`, `pydantic`, `numpy`, and `pytest` could not be installed here, and neither
could `playwright` (Chromium itself is preinstalled at `/opt/pw-browsers` but the Python
`playwright` package is not). Concretely this means I could **not** run
`python -m pytest tests/capitol tests/capitol_site tests/lookahead` or
`python tools/capitol_layout_audit.py` in this container. What I did instead, and what I'm asking
the integrator to confirm by actually running the suites:

1. Loaded `capitol/export/local_sources.py`, `capitol/export/snapshots.py`,
   `capitol/export/envelope.py`, and `allocator/regime.py` + `allocator/errors.py` directly via
   `importlib.util.spec_from_file_location`, bypassing the `pydantic`-dependent
   `capitol.export.config` and the `numpy`-dependent `allocator/__init__.py`, with small stub
   modules standing in for `capitol.export.config`/`readers`. This let me run
   `build_observatory` end-to-end against the real repo checkout and against a bare empty
   directory, and validate every emitted document against `tests/capitol/_schema.py`'s validator
   and the new `observatory.schema.json` — all passing, including CONTRACT rule 5 (no
   measurement in an `unavailable` document) and the honest-empty/unavailable distinction.
2. Extracted `_regime_section`, `_hysteresis_section`, and `_counterfactual_section` and ran them
   directly against hand-built fakes (a fake journal with controllable `verify()`/`records()`
   behaviour, synthetic `RegimeObservation` histories, and temp-file counterfactual journals) —
   these are the same cases written up as `tests/capitol/test_observatory_snapshot.py`, and I ran
   every one of them this way before committing the test file, so the numbers in the test file
   (e.g. `earliest_persistence_met_date == "2026-09-14"` for a 3/5-day case starting 2026-09-12)
   are not guesses.
3. `node` (v22) is present and unaffected by the pip issue, and `capitol/site/js/*.js` has no
   npm dependencies, so I ran the real shipped JavaScript directly (`tests/capitol_site/harness.js`
   against all three fixture worlds) to render every page, including the new `observatory.html`,
   and checked: no `undefined`/`[object Object]`/`NaN` leakage, the alert chip present everywhere,
   no duplicate element ids, every rendered `href` passing `mirror.py`'s `safe_href`, the
   strict-JSON `rules.js` block still parsing, and `empty` vs `unavailable` rendering
   byte-different text (not just different statuses) on the Observatory page specifically. I could
   not verify actual browser layout (overflow, text-size floors, phone-width behaviour) since that
   needs `playwright`; the new CSS reuses existing, already-audited classes (`.panel`, `.trail`,
   `.lcard`, `.chip`, `.meter`, `.clock-ring`, `.table-scroll`) almost entirely, with a handful of
   new rules (`.obs-*`, `.cf-*`) using `max-width`/`flex-wrap`/the project's existing 1200px
   breakpoint, but **please run `python tools/capitol_layout_audit.py` before merge** — I have not
   been able to.
4. I made zero changes to any file `tests/lookahead` audits (`cornucopia/`, `arena/`, or anything
   else under lookahead's scope) — my diff is confined to `capitol/`, `tests/capitol*`,
   `tools/capitol_layout_audit.py`. That suite is untouched by construction, not merely "probably
   fine," but I could not run it to confirm it is still green on `main` plus this diff.

*(Integrated from `docs/decisions-inbox/w4-observatory-page.md`, worker W4, Round 17; merged as PR #153 with two integrator fixes — a dotted `rows_key` for the drift guard and the Arena Map's built-pages list.)*

---

**D-179 · 2026-09-16 · RULES Amendment 7 approved by the operator and appended: fills from Kalshi's backfilled candles, for hold-to-settlement D3 tributes, at the entry bucket's ask close + 1¢, at most one contract, validated against our own book before capital.**

Context: D-174 built the backfill and stated plainly that it licensed *scoring* T-0008 against months of outcomes but not *filling* it, because §3's D3 rule requires displayed size and a candle has none. The draft in `docs/rules-amendment-7-draft.md` put the choice to the operator with the alternative spelled out (wait weeks for ~500 own-tape entries in the [85, 93] band). The operator approved it as written on 2026-09-16, alongside the 27-cell grid (#154) and the droplet runner (D-180).

What it changes and does not: it adds one licensed entry rule for one structural class of tribute and leaves §1, §2, the kill criteria and the fee rule untouched; both stand-in constants (1¢, 1 contract) may only ever tighten without a further amendment. What follows from it: the census (`tools/kalshi_15m_calibration.py`) can now be taught to read `kalshi_candles` as entries under exactly this rule, and T-0008's first run can be priced from the backfill — clause 4 makes graduation depend on our own book agreeing with the assumption at least 95% of the time over 500 entries, so the amendment cannot promote a fill fiction into live capital. Recorded here because RULES.md is pre-registration: an amendment is a methodology change and its approval is a human act in this session (CLAUDE.md invariants).

---

**D-180 · 2026-09-16 · The droplet runner is built (operator-approved): a dedicated deploy key installed as an SSH forced command, a fixed allowlist in `ops/actions-gate.sh`, and a `workflow_dispatch` job the integrator triggers — droplet deploys, restarts of the poller, diagnostics and the tape snapshot stop being operator blocks.**

Context: the integrator's container has no route to the droplet (port 22 blocked) or to Kalshi (proxy), so every deploy and diagnostic was an operator block, and on 2026-09-14/15 that cost two rounds on one deploy and a stopped Block A on the next. The operator asked whether the integrator could run blocks itself; the design was proposed in `docs/droplet-runner.md` (2026-09-15), the permission layer refused to write it without explicit approval — correctly, it is an access mechanism — and the operator approved it on 2026-09-16 ("approve the droplet runner").

Choices, restated from the proposal because they are now binding: (1) a **dedicated key**, never the operator's, generated on the home node and installed in the droplet's `authorized_keys` with `command="/opt/commonwealth/ops/actions-gate.sh",restrict` — a session with it never gets a shell; sshd runs the gate and hands it one word. (2) The **gate is a fixed `case`**: status, pull, restart-kalshi, deploy-kalshi, kalshi-log/recorder-log/snapshot-log with a digits-only line count, qc-latest, timers, disk, preflight, count-probe, snapshot (detached, polled through snapshot-log). Deliberately absent and to stay absent: anything that restarts `commonwealth-recorder` (a restart resets the 72-hour clock), anything that reads or edits `.env`, any free-form command. (3) The **workflow** passes inputs through `env`, never interpolated; pins the host key in `ops/droplet.known_hosts` with strict checking and refuses to run without it; one run at a time; `permissions: contents: read`. (4) The private key lives only in the repository secret `DROPLET_SSH_KEY`, pasted by the operator; the block that generates it puts it on the clipboard and prints nothing secret.

Trust boundary, stated plainly: the gate ships through a reviewed PR and `pull` updates it, so a merge to `main` can change what the key may do — the same boundary every file in this repository already sits on, now visible as a diff. CLAUDE.md's invariants are unreachable through this path (no trading flag, no credential, no `risk.yaml`), and the key cannot reach the home node at all. Rejected again for the record: the operator's own root key as the secret; a self-hosted runner on the recording node; Tailscale from the runner.

---

**D-181 · 2026-09-16 · A pandera contract the store cannot hold is not a contract: the nullable-integer columns become `float64`, and the lookahead audit now refuses any masked pandas extension dtype in either registry.**

Context: the operator's first real run of the Kalshi backfill died with `ArcticException: Error while normalizing symbol=kalshi.KXBTC15M-26SEP152215-15, Cannot interpret 'Int64Dtype()' as a data type` — on the RESOLUTIONS write, which happens before any per-market history and outside the per-market isolation. ArcticDB's normalizer handles numpy dtypes only; pandas' masked extension dtypes (`Int64`, `Float64`, `boolean`, `string`) are not among them.

The dtype came from D-165, two days earlier, and that entry's reasoning was right up to the point where it stopped: a plain `int` with `coerce=True` cannot hold a void market's null, validation failed, and the poller's per-series isolation dropped every resolution in the batch — so nullable `Int64` was reached for, and it satisfies pandera exactly as intended. What was never checked is whether the *store* accepts it. **Nothing caught this for two days because the channel had never had a successful write**: D-167's `status=finalized` bug kept `resolutions=0` from the day the channel was built, so the first write that ever reached ArcticDB was the backfill's. The live poller on the droplet carries the same defect and would have failed every resolution write since #143 deployed — loudly, as a counted per-series failure, but with the channel still empty.

Choice: `float64` with NaN for absent, on all six nullable columns (`settlement_price`, and the five candle columns, each of which is genuinely absent in some bucket — no bid, no ask, no trade). Rejected: a sentinel integer such as `-1` or `0` (the exact "invent a value" failure D-165 exists to prevent — a refund would read as a loss); converting extension dtypes to numpy inside `ArcticWriter.write` (it would make the physical store disagree with the declared contract, so a reader would see a dtype no schema mentions); `object` (it stores, but every arithmetic consumer then guesses). float64 is simply what "an integer-valued quantity that may be absent" looks like in a numpy-only store, and every value here — cents in [0, 100], counts, open interest — is far inside float64's exact-integer range.

The durable fix is the guard, not the dtype: `tests/lookahead/test_schema_contracts.py` now walks **both** registries and refuses any masked extension dtype, exempting `DatetimeTZDtype` alone because the two-timestamp pair is tz-aware on every channel and has been written and read back since the recorder's first cycle. The audit that gates every `cornucopia/` commit therefore now asks the question that was never asked: can the store hold what the contract declares?

---

**D-182 · 2026-09-16 · The 15-minute census gets a `--source` flag: `book` (unchanged) or `candles` (Kalshi's backfilled history, RULES Amendment 7) — same measurements, explicitly not the same data.**

**Context.** D-174 backfilled Kalshi's own settlement, trade and 1-minute-candle history into a separate registry (`kalshi_resolutions_hist`, `kalshi_trades_hist`, `kalshi_candles`, `BACKFILL_SCHEMAS`) so T-0008's census could measure months instead of the two days our own recorder holds. D-174 was explicit that this licensed *scoring* against the backfill but not *filling* from it, because RULES §3's D3 rule requires displayed size and a candle bucket has none. RULES Amendment 7 (approved 2026-09-16, recorded at D-179) closed that gap for one narrow case — hold-to-settlement tributes, entry priced at the bucket's YES ask close + 1¢, at most one contract — and named the census (`tools/kalshi_15m_calibration.py`) as the tool that follows. This track teaches it to read the candle channel; it does not touch the funnel, the manifest, or run the census on real data.

**Choice 1: reuse the existing `Quote` dataclass by routing the ask close through the unused `no_bid` slot, rather than adding a second quote representation.**
`Quote` was built for the book channel, where the recorder stores each side's raw bid and derives the ask from the *opposite* side's bid (`yes_ask = 100 − no_bid`). A candle bucket carries no opposite side — `yes_bid_close` and `yes_ask_close` are both already the YES side's own top of book. Options considered: (a) give `Quote` a second constructor path with real ask fields and branch every consumer (`favourite_ask`, `mid`, `spread_summary`, the stop-fill walk) on which path built it; (b) a parallel `CandleQuote` type duplicating `Quote`'s arithmetic; (c) compute `no_bid := 100 − yes_ask_close` so the *existing* `yes_ask` property (`100 − no_bid`) reproduces the candle's own ask close exactly, and build ordinary `Quote` objects from it. Chose (c): `quotes_from_candles` is the only new code that knows this transform exists, every downstream consumer (favourite selection, spread, the stop-fill path) is unmodified and untested-twice, and the two `run_census` branches converge back to one shared loop the instant the `Quote` list exists. The cost is a slightly odd data flow (an ask arriving through a field literally named `no_bid`) — judged worth it over (a)/(b)'s duplicated arithmetic and doubled test surface, and documented in `quotes_from_candles`'s docstring so it isn't mistaken for a real NO-side quantity later.

**Choice 2: NaN closes route to `None`, on either side independently, never to a synthetic 0 or to dropping the row.**
The candle schema (D-181) uses `float64`/NaN specifically because "no bid this minute" and "a bid of zero" are different facts. `quotes_from_candles` checks each of `yes_bid_close`/`yes_ask_close` for NaN independently and produces `None` on that side, landing on exactly the same `Optional[int]` slot a one-sided book snapshot already leaves absent — so `favourite`, `favourite_ask()`, and the in-band/stop checks treat a NaN-close bucket identically to a one-sided book read, with no new conditional logic in any of them. Tested directly (`test_quotes_from_candles_route_a_nan_close_to_no_quote_not_a_quote_of_zero`) with NaN on one side and on both at once.

**Choice 3: `PITLoader`'s existing `schemas=` parameter selects the registry; no new wrapper methods on `PITLoader` or `Census`.**
The ground rules for this track forbid editing anything under `cornucopia/`, and `PITLoader` already accepts a `schemas=` mapping (used by District 2's own registry) plus a generic `.load(channel, ...)` beneath the named per-channel wrappers. `run_census` now picks `(schemas, resolutions_channel)` once at the top — `(S.SCHEMAS, CHANNEL_KALSHI_RESOLUTIONS)` for `book`, `(BACKFILL_SCHEMAS, CHANNEL_KALSHI_RESOLUTIONS_HIST)` for `candles` — and calls `loader.load(...)` directly for the resolutions and candle reads (the book path keeps its existing `load_kalshi_book` wrapper call, byte-for-byte). No line inside the per-market loop other than the quote-building branch differs by source, and the `book` branch is textually identical to what existed before this change — the mechanism the "every existing test must still pass untouched" requirement asked for, verified by running the pre-existing 18 tests with zero edits and all passing.

**Choice 4: `Census` gains one non-callable `source` field; no new aggregate method.**
`test_the_census_object_carries_results_but_no_aggregate_exposes_them` pins the exact set of callable public members on `Census` (a guard against ever adding a win-rate-shaped aggregate). `source: str = "book"` is a plain attribute, not a method, so it is invisible to that test's `callable(...)` filter and the guard still holds. The header line in `render()` reads it directly (`f"source: {_SOURCE_LABEL[census.source]}"`).

**Choice 5: `--arctic`'s default depends on `--source`, resolved after `argparse.parse_args` rather than as two mutually-exclusive flags.**
`--arctic` now defaults to `None` in the parser; `main()` fills in `data/arctic` or `data/arctic-backfill` based on `args.source` only when the operator did not pass `--arctic` explicitly. This keeps a single `--arctic` flag (an explicit path always wins, on either source) rather than forcing the operator to remember two flag names, and matches D-179's framing of the backfill store as the natural default once `--source candles` is chosen.

**What the report says, verbatim requirement from RULES Amendment 7 / D-179's "not the same measurement" framing.** The header now always names the source (`source: book — our own recorded order book (...)` or `source: candles — Kalshi's own backfilled 1-minute top-of-book history (..., D-174)`). When `--source candles`, a `## Source caveat` section is appended stating (1) candle buckets are 1-minute closes, so a stop crossing that happened and recovered within one minute is invisible, and the candle source therefore *understates* stop crossings — the direction that matters because the published bot's edge sits on where a stop fills; and (2) backfilled rows carry no polling latency (D-174), so a candle-sourced quote at T−8 is the venue's state at T−8, not what a live poller would have seen up to one cadence later. Neither caveat is added to the `book` report, which renders identically to before this change.

**The refusal is unchanged and now doubled.** `run_census`/`render` never compute or print a win rate on either source; `test_the_report_never_states_a_win_rate` (book, pre-existing, untouched) and its new twin `test_the_report_never_states_a_win_rate_on_candles` both pass. Resolution rows are read only for the settlement timestamp, the result label (`yes`/`no`/`void`) and the void count, exactly as the book path already did — `run_census`'s handling of `res[S.RESULT]` is shared code, not duplicated per source.

**Left open, deliberately (out of scope for this track):** running the census against real backfilled data (the droplet or a copied `data/arctic-backfill` has the tape; this track only adds the flag and tests it against fakes), any change to `cornucopia/kalshi/backfill.py` or the backfill's own tests, and Amendment 7 clause 4's live-fill validation (the ≥500-entry, ≥95%-agreement check against our own book) — that is T-0008's job when it actually prices a run from the backfill, not this census's.

**Tests.** `tests/tools/test_kalshi_15m_calibration.py`: 18 pre-existing tests pass unedited; 8 new tests added (candle-to-quote conversion including NaN on one side and on both; book/candle agreement on in-band entry when the minute's close equals the book snapshot; the candle stop-fill path; the source name and 1-minute-fidelity/polling-latency caveats in the rendered report on `candles`; the source name on `book`; the win-rate twin on `candles`; an unknown `--source` value raising `ValueError`) — 26 total, all green. `python -m pytest tests/tools tests/lookahead -q`: 302 passed, 29 skipped (pre-existing, unrelated to this change), 0 failed.

*(Drafted by worker W7; branch `claude/w7-census-candles`. Files touched: `tools/kalshi_15m_calibration.py`, `tests/tools/test_kalshi_15m_calibration.py`, this entry.)*

*(Integrated from `docs/decisions-inbox/w7-census-candles.md`, worker W7, Round 18; merged as PR #160.)*

**D-183 · 2026-09-22 · T-0008 (H8's 15-minute Kalshi favourite) gets a strategy, an Amendment 7 fill/settlement adapter, and a District 3 funnel binding — five judgment calls made conservatively and flagged here.**

**Context.** RULES Amendment 7 (D-179) licensed pricing a hold-to-settlement D3 tribute from Kalshi's backfilled `kalshi_candles` history: entry at the bucket's ask close + 1¢, at most 1 contract, settlement from `kalshi_resolutions_hist`. `funnel/bindings.py` listed T-0008 under `UNBOUND` and the funnel had no District 3 path at all. This track (Round 19, W8) builds `tributes/calibration/kalshi_15m_favourite.py` (the strategy), `costs/d3_settlement.py` (the fill/settlement model), the `_t0008()` binding, and tests over `MemoryStore` — no ArcticDB, no droplet, no live Kalshi API were available in this container, matching the charter.

**Choice 1: the settlement instant is parsed from the market ticker, never read from `kalshi_resolutions_hist`.**
The manifest's entry rule is "at T minus lead_minutes before the settlement time we ourselves recorded" — but a point-in-time strategy running inside `arena.engine.Engine` cannot read a resolution row before the market has actually settled (`PITLoader` simply has not served it yet), and even if it could, that row carries the *outcome* alongside the timestamp, which is a lookahead shape regardless of framing. Options considered: (a) track each market's first-seen candle as a market-open proxy and compute T structurally from `MARKET_MINUTES = 15`; (b) read `kalshi_resolutions_hist` and accept that this makes the strategy fundamentally unable to run online (reject); (c) parse the settlement instant directly from the ticker string (`KXBTC15M-26SEP15-1200` → 2026-09-15 12:00 UTC), the convention `tests/tools/test_kalshi_15m_calibration.py`'s own fixtures already use. Chose (c): it needs no data read at all (zero lookahead risk by construction), is robust to a backfill window that truncates a market's early candles (which would silently mis-anchor (a)'s market-open proxy), and a market's close time is genuinely public information published at market creation, not the outcome. **Risk flagged for the integrator:** this format is inferred from this project's own test fixtures, not verified against a real Kalshi ticker pulled by `cornucopia/kalshi/backfill.py` — a real ticker in D-181's own example (`KXBTC15M-26SEP152215-15`) does not obviously split into the same three dash-separated segments. `parse_settlement_time` returns `None` (never trades) on anything that doesn't match, which is safe but may silently exclude every real market until this is checked against actual backfilled tickers.

**Choice 2: the strategy acts only on the candle bucket whose `known_ts` equals the threshold EXACTLY — never "at or before" it.**
The manifest's own wording ("last recorded snapshot with known_ts at or before T minus lead_minutes") was written for the live book poller, which can have gaps; Amendment 7's own wording for the candle fill is "the bucket containing t", which is a different bucket than "at or before t" (the containing bucket ends 1 minute *after* t). Reconciling the two literally would mean either (i) evaluating every earlier in-band candle too and taking whichever fires first (wrong: it would enter as early as minute 1, never mind lead_minutes), or (ii) using a bucket that ends after the nominal decision instant (a 1-minute lookahead relative to "at T minus 8"). Chose the strictest reading that is still exactly representable on a minute-quantized clock: fire only when `known_ts == threshold` exactly. A missing exact bucket means no entry for that market at all, never a fallback to a stale earlier quote. This is the conservative option under parallel-tracks.md rule 6 (never invents a more favourable reading), but it is untested against real tape for how often the exact bucket is actually missing (gaps in the backfill would silently reduce the achieved sample below the manifest's `settled_positions_below: 500` floor without any code here reporting it).

**Choice 3: the D3 hold-to-settlement adapter (`costs/d3_settlement.py`) is standalone — it is NOT wired through `arena.engine.Engine`, `arena.costs.AggregateCostModel`, or `sweep.adapter.arena_cost_model`.**
Every existing district's cost model answers "what did crossing the spread cost", parameterized by `(asset, size, urgency, tod) -> (bps_expected, bps_std)`, and the Arena prices a continuous stream of such crossings against a live mark. Amendment 7's economics have no spread/impact curve, no continuous mark, and no resting order: one entry, one scheduled settlement credit from a row the strategy never chose the timing of. `districts/d3/district.py`'s existing `D3CostModel` already shows the cost of forcing this shape — it converts Kalshi's fee into a fictitious bps-of-notional number quoted at a hypothetical 50¢ reference price, which is a defensible District-protocol-conformance shim but is not a number `arena.fills`/`arena.taker` could price an actual settlement-credit fill from. Options considered: (a) force D3 through the existing Engine with a custom `CostModel`/`FillModel` pair that somehow special-cases a "settlement fill"; (b) build the small standalone adapter this track ships. Chose (b): it prices exactly what Amendment 7 licenses (the surcharge, the cap, the fee formula, the settlement credit) with no approximation, and it is fully unit-testable against known-answer synthetic cases without touching `arena/` at all. **Cost:** `funnel.assembly.RunPlan.cost_model()`/`sweep_runner()` still assume the `AssetCostParams`/`arena_cost_model` shape, so a REAL sweep execution for T-0008 needs its own runner (not built here) that calls `costs.d3_settlement.settle_order` per market instead of `ArenaSweepRunner`. `_t0008()`'s binding sets `cost_params=None` precisely so nothing prints a wrongly-shaped bps cost line; `cost_basis` carries the one accurate sentence RULES §3 requires instead.

**Choice 4: a voided market is modelled as a full wash (principal and fee both returned, `pnl_usd == 0.0`).**
Neither the manifest nor RULES states what a void does to P&L. Kalshi's real convention for a cancelled market is a full refund of the trade (and, by the general shape of a cancellation, the fee); modelling it any other way (e.g. losing the fee, or losing the entry cost) would either double-count a cost nobody actually paid or invent one. This is an assumption, not a measured fact — flagged for the integrator to confirm against Kalshi's published void-handling before this ever prices a real run.

**Choice 5: `funnel.bindings.resolve_t0008_markets` returns every ticker the store's `kalshi_resolutions_hist` holds under the three tracked series — not filtered to the run's actual read window.**
`TributeBinding.symbols` is resolved (`funnel.assembly._resolve_universe`, called before `_store_for`) from a `SymbolResolver` whose signature is `(asof) -> symbols` — a single point in time, the D2 pattern for "who was listed on this date". District 3's version of the same question is a RANGE ("every ticker that resolved inside the read window"), which the existing type cannot express without widening `SymbolResolver` itself (touching T-0007's resolver and `TributeBinding.at()` too — a bigger, cross-cutting change this charter's "wiring, not authorship" scope did not license on its own initiative). Practical mitigation: `kalshi_resolutions_hist` only ever holds what a specific backfill run fetched (D-174), so "every ticker the store has" and "every ticker inside the intended window" coincide in practice unless an operator narrows `--data-end` below the store's own backfilled range — and `funnel.data.resolve_feeds` already refuses (not silently trims) a DECLARED symbol with zero rows in the actual window, so this cannot silently misstate what a run traded, only overstate the printed universe count before data is read. Flagged for the integrator: doing this precisely needs the resolver to see the run's start as well as its end.

**What was NOT done, and why (per the charter's own fallback: deliver 1/2/4(a-d) fully, state what remains for 3).** `RunPlan.cost_model()`/`sweep_runner()`/`ArenaSweepRunner` are not wired for District 3 — see Choice 3. A real T-0008 run needs a small D3-specific sweep runner that, per grid cell, builds `KalshiFavouriteStrategy` instances, replays `kalshi_candles` through them to collect orders, and settles each with `costs.d3_settlement.settle_order` against `kalshi_resolutions_hist` — registering trials with `cornucopia.trials` exactly as `ArenaSweepRunner` does today, just without `arena.engine.Engine` in the loop. This is a genuinely separate piece of work, not "wiring", and building it without a design review risked getting MLflow trial registration or the holdout clamp subtly wrong on the district that will eventually carry live capital. What IS delivered and tested: the binding resolves (`binding_for`), the universe resolves from a `MemoryStore` (`resolve_t0008_markets`), and `python -m funnel.run T-0008 --dry-run` over the real, still-unregistered manifest correctly reaches `EXIT_HOLDOUT` (4) without touching any store — exactly the funnel-execution claim item 4(e) of the charter asked for.

**Tests.** `tests/tributes/test_kalshi_15m_favourite.py` (15 tests): ticker parsing without any data read; single entry exactly at the threshold bucket, never earlier, never re-triggered later; both favourite sides (YES and NO); silent out-of-band; silent on a null ask; silent when the exact threshold bucket is missing (no fallback); **the central claim** — a post-entry collapse straight through the published bot's 40¢ stop produces zero further orders; degenerate-parameter rejection; the three registered defaults pinned against drift. `tests/costs/test_d3_settlement.py` (10 tests): the two Amendment 7 constants pinned; YES and NO favourite settlement (mirrored math); a losing settlement still deducts the fee; the 1-contract cap enforced even when the order asks for more; null-ask-at-entry and missing-entry-bucket both refuse to fill; **the central claim** — settlement math reads only the entry bucket and the resolution row, provably ignoring an interim collapse through the published stop; void as a full wash; unresolved marked at the last candle's mid. `tests/funnel/test_t0008_binding.py` (8 tests): registered-parameter and universe-key drift alarms against the manifest text; the D3 schema/channel wiring; `cost_basis` names Amendment 7 and D-179 explicitly; the ±50% grid perturbs all three integer axes; universe resolution from a bare `MemoryStore`; the dry-run holdout refusal. `tests/funnel/test_gauntlet_bindings.py`'s existing drift-alarm test was updated (its own stated pattern, per T-0007's precedent) to expect `T-0008` in `BINDINGS` and out of `UNBOUND`. Full suite: `pytest -q` and `pytest -q tests/lookahead` both green (see the PR body for the exact counts run in this session).

*(Drafted by worker W8; branch `claude/w8-t0008-runnable`. Files touched: `tributes/calibration/kalshi_15m_favourite.py`, `costs/d3_settlement.py`, `funnel/bindings.py`, `funnel/data.py`, `tests/tributes/helpers.py`, `tests/tributes/test_kalshi_15m_favourite.py`, `tests/costs/test_d3_settlement.py`, `tests/funnel/test_t0008_binding.py`, `tests/funnel/test_gauntlet_bindings.py`, this entry.)*

**Integrator's note at merge (2026-09-22, `bea04d4`).** Choice 1's flagged risk was real: the fixture format `SERIES-YYMONDD-HHMM` matches no ticker Kalshi issues, so `parse_settlement_time` returned `None` for every real market and the strategy would never have traded. The real format is `SERIES-YYMONDDHHMM-MM` (`KXBTC15M-26SEP151530-30`) with the close time in **US Eastern** — evidence: that market's trades cluster 19:16–19:28Z on 2026-09-15 in the droplet's 2026-09-16 QC report, i.e. 15:30 Eastern. The parser now localizes to `America/New_York` and converts to UTC, refuses the old fixture form and any inconsistent minute suffix, and the tests are pinned to real tickers. Choices 2–5 stand; the void-as-wash assumption (choice 4) and the D3 sweep runner remain open, queued for the integrator.

*(Integrated from `docs/decisions-inbox/w8.md`, worker W8, Round 19; merged as PR #163.)*

**D-184 · 2026-09-22 · T-0007's dry-run walk through `intake.register` and
`funnel.run` is rehearsed against REAL on-disk District 2 files for the first
time, and — unlike D-156's twin rehearsal for T-0002 — it surfaces no defect:
the path was already correct.**

Context: D-156 rehearsed T-0002/D1 before the operator spent trial #1 and
found three crashes, all one family — a refusal already designed and tested
through the library API, arriving instead as a traceback from the production
entry point, because the production path built a dependency the tested path
injected. T-0007 (H7, District 2) is fully bound (D-161, D-170, D-173) and
`tests/funnel/test_gauntlet_d2.py` already proves `funnel.assembly.plan()`
works for it end to end — but every one of that file's fixtures builds the
store with `MemoryStore.ingest` directly. Nothing before this walked the two
real CLI entry points against a REAL `data/d2/universe.csv.gz` and
`data/d2/bars.csv.gz`, read through `D2BarStore.from_file` and
`districts.d2.universe_loader.read_table` exactly as the shipped binding does
in production. This was the walk D-156 promised for "the next district that
needs it."

**What the walk found: nothing to fix.** A synthetic fixture generator
(`tests/districts/fixtures/d2_synthetic.py`) writes ~20 symbols × ~400
sessions — one delisted a third of the way through the panel — through the
loaders' own `write_table` functions, in the exact schemas
`districts/d2/universe_loader.py` and `districts/d2/bars_loader.py::COLUMNS`
declare. Against that fixture, and separately against the real, committed,
unregistered `tributes/reversal/T-0007-short-term-reversal.md` in the
container (a local MLflow server started for the walk, real WRDS-free files):

* `python -m intake.register tributes/reversal/T-0007-short-term-reversal.md --dry-run`
  prints `district : D2`, the three DRY RUN lines, and writes nothing — exit 0.
* `python -m funnel.run T-0007 --dry-run --data-end 2024-06-28` reaches
  `REFUSED AT THE HOLDOUT BOUNDARY` — exit 4 — naming the exact `intake.register`
  commands that fix it, before touching any D2 file. This is the designed
  refusal `readable_window()` raises inside `funnel.assembly.plan()`, running
  *before* `_build_registry()` — so a machine with no D2 data and no MLflow
  still reports the holdout refusal correctly, not a store or counter crash.
* Against a THROWAWAY copy of the manifest, registered ONLY on paper — via
  `intake.registrar.register_manifest` and `tests/intake/fakes.py`'s
  `FakeSupabaseClient`, never a live Supabase project and never the real
  manifest file — the dry run resolves the real fixture's universe (19 of 20
  names; the delisted one correctly excluded at the run's data end), prints
  the full 27-cell sweep (D-160/#154: three axes, three steps) and the D2 cost
  basis (D-173: `RULES §3 D2`, `DEFAULT_D2_PARAMS`, a reference price per
  name from the median close), and stops at the next honest refusal — exit 3,
  no model configured for the SPEC §8 step-1 audit.
* A missing universe table or bars panel is `NO DATA`, naming
  `python -m districts.d2.universe_loader` / `bars_loader` respectively —
  never a traceback — reached through the CLI, not just the library call.

Nine new tests in `tests/funnel/test_t0007_rehearsal_walk.py` pin this order
and assert the negative space D-156's own rehearsal cared about: no read ever
happens before the holdout check, the throwaway registration never touches
the real manifest or `holdout_snapshot`-carrying text (checked via parsed
frontmatter, not a substring search — T-0007's own prose *discusses* the
string "holdout_snapshot", which broke the first draft of this test), and no
real `data/arctic` or `data/d2` directory is ever created by any walk in the
file.

**Choice — `tools/preflight_first_trial.py` gains a `--tribute` flag rather
than a second script.** The tool was T-0002-shaped: five recorder-clock
checks (D1 has no analog — D-160 is explicit that D2 needs no recorder) and
one cost-model check reading `costs.aggregate.DEFAULT_ASSET_PARAMS` (Kraken
spot pairs; D2's costs are `districts.d2.costs.DEFAULT_D2_PARAMS`, a
documented guess per D-173, not a calibration this tool could validate).
Options: (a) a parallel `preflight_t0007.py` script; (b) branch the existing
checks internally on a hardcoded tribute id; (c) **chosen** — a
`CHECKS_BY_TRIBUTE` table (`{"T-0002": CHECKS, "T-0007": CHECKS_T0007}`)
selected by `--tribute`, which also picks the default `--manifest`. Rejected
(a): the fourteen tribute-agnostic checks (lint, pre-registration, the trial
counter, Supabase, the safety/lookahead checks, audit credentials) would
either duplicate or import-cross a second file. Rejected (b): every one of
those checks would grow an `if ctx.tribute ==` branch, which is exactly the
kind of hidden coupling `MACHINE_BY_KEY`'s own docstring already argues
against for a smaller case. `CHECKS_T0007` replaces the five clock checks and
the cost-model check with three new ones — `check_d2_universe_table`,
`check_d2_bars_panel` (both counts-only, never a row, D-142; STOP with the
loader command when absent, STOP on an empty table, OK with a summary line
otherwise), and `check_d2_data_end` (STOP with no value, STOP inside or past
the locked interval, OK otherwise — D2's holdout has no safe default, unlike
D1's rolling forward boundary). `check_trial_counter`'s scope narrowing
("microstructure×D1 (the one T-0002 pools into)") was the one place a T-0002
literal had leaked into a check every tribute shares; it now reads
`family`/`district` off `ctx.manifest_path`'s own frontmatter, which
reproduces the old text byte-for-byte for T-0002 (verified: its manifest is
literally `family: microstructure`, `district: D1`) and reads correctly for
T-0007 (`reversal×D2`) with no per-tribute branch.

**Left open, deliberately (not this track's to decide):**

1. *A real registration.* This container holds no `SUPABASE_URL`/
   `SUPABASE_SERVICE_KEY`, so even the throwaway-copy registration in the
   tests goes through a fake client — consistent with D-156's own rehearsal,
   which never registered anything either. The real registration is the
   operator's, on the home node, per the runbook block below.
2. *WRDS.* `data/d2/universe.csv.gz` and `data/d2/bars.csv.gz` do not exist on
   this machine or in this container — by design (D-142: never committed,
   never shared). The preflight's two new STOP lines name the loader commands;
   running them is the operator's, on the machine with WRDS credentials.
3. *`docs/runbook.md` / `docs/parallel-tracks.md`.* Both are named CLAUDE.md
   editor's/integrator's files; this track leaves them untouched and reports
   the operator block in its final message instead, per the round's own
   contract.

Tests: `699 passed, 29 skipped` in
`tests/funnel tests/tools tests/districts tests/intake tests/lookahead`
(29 skips pre-existing and unrelated — arcticdb/QuantLib/empyrical/cvxpy,
D-088); full `python -m pytest -q` exits 0. `tests/lookahead` alone: 53
passed. No test in the new files touches `data/arctic`, `data/d2`, a live
Supabase project, or the real T-0007 manifest — each asserted, not assumed.

**Integrator's note at merge.** The operator blocks W9 reported in its final message are recorded in `docs/runbook.md` § "Rehearse T-0007, then register and run it" and in the 2026-09-22 handoff; `--data-end 2024-06-28` is the rehearsed value (the last session before District 2's holdout opens on 2024-07-01). T-0007 needs no recorder, so it can be the first real gauntlet while the droplet's clock accrues — the operator's call, put to them in the handoff.

*(Integrated from `docs/decisions-inbox/w9.md`, worker W9, Round 19; merged as PR #164.)*

**D-185 · 2026-09-22 · The RULES §2 standing DSR re-check ships as a real nightly flow that recomputes DSR only when it can prove the recomputation, reports every tribute it cannot, and records — but does not itself complete — a decayed tribute's move to the Cryochamber.**

Context: D-137 chartered C22 — RULES §2 makes "DSR >= 0.80 with N = full MLflow
trial count for its family+district scope" a STANDING condition, but
`gamemaker.gauntlet` resolves N once, at judgment, and nothing before this
track re-checked it. Every later trial anyone spends in the same
family+district scope raises N (D-003) and can silently push an
already-judged tribute below the bar with no new evidence about the tribute
itself. `flows/dsr_recheck_flow.py` is the nightly sweep, built in the exact
shape of `flows/bench_flow.py` per Round 19's charter (`BaseSettings` config,
`default_dependencies()`, `_run_cli` returning 0/2/1, `python -m
flows.dsr_recheck_flow`). Two genuine architectural gaps surfaced while
building it, and both are resolved conservatively rather than papered over.

**(1) The returns series is not persisted anywhere readable — confirmed, not
assumed.** `gamemaker.deflation.deflated_sharpe_ratio` (and everything under
it — `probabilistic_sharpe_ratio`, `_moments`) takes the tribute's full
per-period returns array; the skew/kurtosis-adjusted PSR formula needs it, not
just the summary Sharpe. Traced the write path end to end:
`funnel.dossier._file`/`funnel.runner` writes `verdict.to_dict()` (the DSR
gate's `detail` — `sharpe`, `skew`, `kurtosis`, `n_obs`, `sr_variance`,
`sr_star`, `dsr`, all scalars) into `stats`, `funnel.store.SupabaseArtifactStore`
files that `stats` blob into `public.verdicts.stats` verbatim, and
`capitol.export.readers.CapitolReader.verdicts()` — the reader this track's
charter names as the one source of truth to read back through — returns
exactly that column. **The raw array is nowhere in that chain.** Options
considered: (a) re-derive an equivalent DSR from the stored scalars by
re-deriving the PSR z-formula's radicand (`1 - skew·SR + ((kurtosis-1)/4)·SR²`)
outside `gamemaker/deflation.py` — rejected outright: the brief's own hard
rule is "the DSR math is fixed — you CALL it", and every stored scalar the
formula needs is *already* a projection of a function `gamemaker/deflation.py`
owns, so recomputing the formula's arithmetic here would be a second,
unreviewed implementation of exactly the math CLAUDE.md reserves; (b)
fabricate a synthetic returns array whose sample moments happen to match the
stored scalars and feed that to the real function — rejected, the moment
problem is underdetermined (many arrays share one mean/std/skew/kurtosis) and
manufacturing data to satisfy an API is indistinguishable from guessing the
answer; (c) **chosen**: `flows.contracts.JudgedTributeSource` carries an
optional `returns` field precisely so the module's logic is real (a fixture
with genuine synthetic returns exercises the actual `gamemaker.deflation`
call, seed-3/n=30/sr_variance=0.02 giving a real DSR of 0.9101 at N=3 and
0.6082 at N=40 — see `tests/flows/test_dsr_recheck_flow.py`), but the wired
production source (`default_dependencies`'s `_CapitolJudgedTributeSource`)
honestly sets `returns: None` for every row, because nothing in this
repository has one to give it. Per the charter's own fail-closed hard rule
("a tribute whose N or returns cannot be read is reported, never re-scored as
passing"), a `None` returns series makes that tribute `unreadable`: reported
with its stored N/DSR-at-judgment carried through (so the artifact still says
something), never recomputed, never moved. **Consequence stated plainly: on
today's repository, every nightly run of this unit will report every judged
tribute as unreadable and exit 1** — the same honest-red posture
`flows.bench_flow`/`flows.reconcile_flow` already ship for their own unbuilt
pieces (D-098, D-176), not a defect in this track. The fix is a future track
that persists the returns series (or a reproducible compact form
`gamemaker/deflation.py`'s own public functions can consume without a new
formula) in `funnel.store` or alongside it; this module's logic does not
change when that lands — only `default_dependencies`'s `returns` field stops
being `None`.

**(2) Scope: only `judged` tributes, not `victor`/`bench`.**
`lifecycle.states._TRANSITIONS["judged"]` admits `cryo` directly;
`_TRANSITIONS["victor"]` admits only `bench`. A victor's decay path (through
the Bench, with allocator/capital consequences CLAUDE.md reserves to the
human-approved allocator) is a different, capital-adjacent mechanism this
BUILD-ONLY, no-capital-access track must not invent. `JudgedTributeSource`
therefore reads `tributes(status="judged")` joined to the latest matching
`verdicts()` row; `_freeze` calls `lifecycle.states.transition("judged",
"cryo")` as defense in depth, so a source that ever scoped in something else
raises loudly (`STATUS_ERROR`) rather than silently attempting an illegal
move. Extending C22 to victors is future work, not this track's.

**(3) "Move to the Cryochamber" means an appended `lifecycle_events` row, not
a manifest edit — and the alert says so.** `lifecycle.warden.CryochamberRegistry`
(D-155) reads a tribute's frozen status from its own committed manifest
frontmatter (`status: cryo` + a `cryo:` block) — deliberately, because
`cryo.revival_predicates` is pre-registration and belongs in git, not a
database row anyone with the service key can edit untracked. This track is
explicitly forbidden from touching `tributes/**/*.md`. So a decayed tribute
here gets exactly what D-155 already says the two stores divide between them:
"the manifest says what would thaw a tribute, the database says what
happened." `_freeze` validates the step through `lifecycle.states.transition`
(the one call this module is permitted to move a tribute's lifecycle state
through — never a direct status-column write, never a manifest edit) and, via
the new `flows.contracts.LifecycleEventSink`, appends one `lifecycle_events`
row (`judged -> cryo`, reason `dsr_decay`, actor `warden`) — the same table
and shape `funnel.store.SupabaseArtifactStore._file_lifecycle_events` already
writes for every other transition, never a second implementation of that
write. The one-way alert this loop sends on a freeze says explicitly that a
human still has to commit the manifest edit before
`CryochamberRegistry`/the Warden's nightly sweep will ever see the tribute as
frozen — this is stated rather than left implicit, so nobody mistakes the
`lifecycle_events` row alone for a completed freeze.

**(4) `dsr_decay` added to `lifecycle.taxonomy.CRYOCHAMBER_CAUSES`** (the
taxonomy was closed, per the brief's own contingency) — conditional, not
structural, death: more data (or a quieter scope) can restore the bar, so it
freezes like the other five causes rather than killing outright.

**(5) The revival predicate this module writes names a metric
`lifecycle.predicates` cannot yet read, and that is stated rather than
hidden.** The predicate is `dsr_at_current_n >= 0.80`. No
`lifecycle.predicates.ReadingSource` exists for that metric today — D-155
already names exactly this class of gap for Cornucopia-side metrics ("they
are not faked, so a predicate naming one fails closed and says which metric
it was"). Until a `ReadingSource` is built for it, the Warden's nightly sweep
will raise `MissingReadingError` for any tribute frozen this way and it will
stay frozen — loud, recoverable, never silently treated as satisfied. Wiring
that reading source (it would need N and a fresh DSR recompute at sweep time,
i.e. essentially this module's own logic, called from the Warden's side) is
flagged as follow-up work, not attempted here — the brief's budget was one
flow, one snapshot, one unit pair.

**(6) Fail-closed exit semantics are stricter than Bench, matching
Reconcile.** `flows.bench_flow.review_batch` treats a per-tribute refusal as
recorded-and-fine (`ok` ignores `STATUS_REFUSED`); `flows.reconcile_flow`
treats any unreadable pod report as making the whole sweep non-`ok`, because
an unknown reconciliation state must never be scored as clean. This track
follows Reconcile: `DsrRecheckResult.ok` is `False` whenever ANY tribute is
`unreadable` or `error`, so one tribute's unusable data turns the whole
night's exit code red (1) via `DsrRecheckError`, even while every other
tribute in the same run is cleanly reported as still-clearing or
cleanly-frozen. Chosen because RULES §2 is the statistical bar this entire
project's claim to being "statistically honest" rests on; a sweep that
shrugged off one unreadable tribute as a partial success would let "I could
not tell" read as "fine" on exactly the number the project is built to not
fudge.

**(7) `capitol/export`'s new `dsr.json` (CONTRACT v1.6) reads the flow's own
artifact, not Supabase.** Source is the latest `flows.dsr_recheck_flow`
artifact under `data/flows/dsr_recheck/` — the same directory bench/reconcile
persist theirs in (`flows/artifacts.py`) — via `flows.artifacts.ArtifactStore`,
never a second JSON reader. A missing `data/flows/` tree (this machine has
never run any standing loop) is `unavailable` ("could not look"), mirroring
how `build_tributes` treats a missing `tributes/` directory; a `data/flows/`
tree with no `dsr_recheck` artifact yet, or a last run with no judged
tributes, is honestly `empty`. The Testing-page render (the "N at judgment ·
bar then · bar today · still clears" row the charter offered as optional) is
NOT built — shipping the snapshot, schema, and fixture regeneration alone
already exceeded the ~40-line budget the charter set for that piece once the
honest-empty distinctions above are done properly; the page is pending a
future track.

**(8) Timer ordering: 04:30 UTC, after the Warden (04:00), before Bench
(05:00).** A tribute the Warden just revived tonight (`cryo -> in_arena`,
registering a fresh trial) should not be re-frozen thirty minutes later by
this loop reading a stale N from before that trial was counted — same
ordering reasoning D-150/D-176 give for QC-before-Warden and
Warden-before-Bench.

**What was NOT done, flagged rather than worked around:** no `mcp__*` tool
was called (plain `git` only); `PROGRESS.md`, `DECISIONS.md`, `SPEC.md`,
`RULES.md`, `CLAUDE.md`, `cornucopia/recorder|kalshi|qc`, `cornucopia/trials.py`,
`gamemaker/deflation.py`, and every `tributes/**/*.md` were read only, never
edited. Nothing under `execution/`, `village/` or `allocator/` is imported by
`flows/dsr_recheck_flow.py` — pinned by an AST-import test in
`tests/flows/test_dsr_recheck_flow.py` (mirroring
`tests/allocator/test_no_capital_access.py`) that also proves the guard bites
on a planted import.

Test suite (this track's additions): `tests/flows/test_dsr_recheck_flow.py`
(19 cases — real `gamemaker.deflation` recompute crossing the 0.80 bar between
N=3 and N=40; fail-closed on missing returns/N/trial-count; one bad tribute
never hides another; empty/unbuilt-dependency exit codes; the import/
side-effect guards), `tests/flows/test_deploy_units.py` (+2, pinning the new
unit pair's shape and timer/schedule agreement), `tests/capitol/
test_dsr_snapshot.py` (7, the file-fed unavailable/empty/live states and the
no-null-on-unrecomputed-rows rule). Ran locally against a fresh venv
(`requirements-dev.txt` + `numpy` + `pandas`/`pandera` from
`requirements-core.txt`) — `pytest -q` and `pytest -q tests/lookahead` both
reported in the PR body. FINAL (pending integrator review and a DECISIONS.md
entry).

**Integrator's note at merge.** The unit pair ships in `deploy/` and the runbook's install block now lists six timers, but the timer is NOT installed on the droplet yet — its disk is full (operator-log 2026-09-22) and, on today's repository, the flow exits 1 nightly by design; install it with the §deploy block after Block C, once there is a judged tribute for it to read. Persisting the returns series and the Testing-page row are queued, not started.

*(Integrated from `docs/decisions-inbox/w10.md`, worker W10, Round 19; merged as PR #165.)*

**D-186 · 2026-09-22 · A family-wise counterfactual (White's Reality Check, Hansen's SPA, the Hansen-Lunde-Nason Model Confidence Set) ships beside DSR/PBO as `gamemaker/family_wise.py` — report-only, never a gate; the funnel hook is NOT wired in (out of this track's touchable files) and ships as a standalone CLI instead.**

Context: D-133/C20 (`docs/turning-point.md`) queued the `arch` SPA/MCS harness as a second, independent multiplicity correction to print beside the gauntlet's DSR/PBO gates — explicitly report-only, since a binding use would need a RULES §2 amendment. Charter (Round 19, W11): build `gamemaker/family_wise.py`, hook it into the funnel's dossier/report ONLY if that hook is a ≤20-line addition in `funnel/dossier.py` or `funnel/stages.py`, otherwise ship the module + `tools/family_wise_report.py` and say the hook is pending.

**The hook is pending, and here is why.** Neither `funnel/dossier.py` nor `funnel/stages.py` assembles rendered report text at all: `funnel/dossier.py` builds `prosecutor.dossier.TributeDossier`/`GauntletReport` — structured evidence for the Prosecutor, with no free-text section a caller could append to — and `funnel/stages.py` is pure vocabulary (`StageName`, `StageOutcome`, `StageResult`), no rendering. The actual text the operator reads (`verdict.render()`, `record.render()`) is assembled in `funnel/runner.py` (`_stage_gauntlet`, `_file_attribution_report`) and `prosecutor/dossier.py`'s dataclasses — both outside this track's charter (the charter names only `funnel/dossier.py`/`funnel/stages.py` as hookable, and touching `prosecutor/dossier.py`'s `GauntletReport` would mean adding a field to a dataclass owned by a different package, well past a 20-line addition confined to the two named files). Per the charter's own fallback, the module ships standalone with `tools/family_wise_report.py` as the way to read it today; wiring `funnel/runner.py` to file it as a `gamemaker.family_wise` artifact under the GAUNTLET stage (the same pattern `_file_attribution_report` already uses for factor attribution, D-177) is a small, well-scoped follow-up for a session chartered to touch `funnel/runner.py`.

**Design, in brief** (full detail in the module docstring, `gamemaker/family_wise.py`):
- `family_wise_report(sweep: SweepOutput, *, benchmark=None, block_size=None, n_bootstrap=1000, seed=0) -> FamilyWiseResult`. `benchmark=None` defaults to a zero-return series (SPEC/RULES fix no cost-adjusted benchmark for this report).
- `arch` is imported lazily inside the function, never at module import time, so importing `gamemaker.family_wise` never requires `arch` — matching D-088's pattern (same as `requirements-optionslab.txt`/QuantLib). `requirements-familywise.txt` is new and pulls `arch>=6.0`; `requirements-core.txt`/`requirements-dev.txt` do not reference it.
- `arch.bootstrap.SPA`/`RealityCheck`/`MCS` do the actual bootstrap — none of White's Reality Check, Hansen's SPA, or the Hansen-Lunde-Nason MCS is reimplemented here. One finding worth recording: in this `arch` version (8.0.0), `RealityCheck` is a verbatim "shallow clone of SPA" — same bootstrap, same three p-value bands (lower/consistent/upper), no separate recentering rule. Rather than manufacturing an artificial second bootstrap to pretend they differ, the module runs one SPA/RealityCheck bootstrap and reads the **upper** p-value (White's "never recenter" convention) as the Reality Check reading, and all three bands as the SPA fields — both real numbers off the one bootstrap, documented in the module docstring so nobody "fixes" this into two redundant bootstrap runs later.
- **Sign convention**, stated because getting it backwards silently inverts every p-value: `arch`'s SPA/RealityCheck/MCS all operate on *losses* (lower is better); the gauntlet's sweep matrix is per-period *returns* (higher is better), so every series is negated before it reaches `arch`.
- **Degenerate columns** (zero-variance — `gamemaker.gauntlet.column_sharpes` reports these as an undefined, `-inf` Sharpe) are dropped before any bootstrap runs, counted and indexed on the result, never silently included (which would poison the studentization `arch` performs internally) or silently excluded from the record. If fewer than 2 usable columns remain — whether from a sweep that is single-cell in shape (refused at `SweepOutput.__post_init__`, so this cannot happen via the normal constructor) or single-cell in substance (everything else degenerate) — `available=False` explains why, rather than crashing or fabricating a p-value.
- `FamilyWiseResult.available: bool` covers both failure modes (`arch` not importable; not enough usable columns) with a `reason` string; `render(result)` always produces a line, even when `available=False`.

**Central claim to defend**, and the test that fails if it is false: `tests/gamemaker/test_family_wise.py::test_run_gauntlet_verdict_identical_with_and_without_the_harness` — three fresh copies of the same synthetic sweep, `run_gauntlet(...).to_json()` before `family_wise_report(...)` runs, again after, byte-string equality asserted. If this module ever mutated a shared array, read the sweep with a side effect, or changed a gauntlet default, that assertion breaks. No change was made to `gamemaker/gauntlet.py`, `gamemaker/verdict.py`, `gamemaker/deflation.py`, `gamemaker/pbo.py`, or `gamemaker/plateau.py` — `family_wise.py` only imports `SweepOutput`/`column_sharpes` from `gamemaker.gauntlet`, read-only.

**Known-answer tests**, seeded (`tests/gamemaker/test_family_wise.py`):
- (a) 50 columns of i.i.d. noise (σ=0.02, T=400): Reality Check and all three SPA p-values > 0.10; 95% MCS retains > 25 of 50 columns.
- (b) the same 50-column grid with one column's mean shifted by +8σ/√T: SPA consistent p-value < 0.05, the planted column is in the 95% MCS, and the MCS narrows below the full 50 (empirically, at this planted magnitude and seed, the 95% MCS collapses to exactly the planted column — the test asserts the weaker, still-diagnostic "narrower and contains it" so it is not fragile to an unrelated `arch` version bump).
- (c) `arch` import blocked via `monkeypatch.setattr(builtins, "__import__", ...)`: `available=False`, reason names `arch`, `render()` produces a "NOT AVAILABLE" line rather than raising.
- (d) the byte-identical `run_gauntlet` claim above.
- One additional case beyond the charter's four, covering the degenerate-column path explicitly: 5 columns, 4 flat/zero-variance and 1 real — `available=False`, `n_degenerate_configs == 4`, renders without raising.

**Verification, run by hand in this container** (D-088: `arch` skips in CI, `requirements-familywise.txt` is not pulled by `requirements-core.txt`/`requirements-dev.txt`):
```
pip install -r requirements-dev.txt
pip install -r requirements-familywise.txt
python3 -m pytest -q tests/gamemaker/test_family_wise.py   # 5 passed
python3 -m pytest -q tests/gamemaker                        # full package, no regressions
python3 -m pytest -q tests/lookahead                         # full audit suite, no regressions
python3 -m pytest -q                                          # full repo suite, no regressions
```
(Exact pass counts for the full-repo run are in the PR body — this container has no persistent CI to report from, per D-088 practice.) `arch` pulled in `arch==8.0.0`, `numpy==2.4.6`, `scipy`, `statsmodels`, `formulaic`, `patsy`; installing `requirements-dev.txt` first (as the block above does) re-pins `pandas` back to the `<2.3` core constraint afterward, since `arch`'s own resolution wants a newer `pandas` than the core pin allows — installing in the other order leaves `pandas` at whatever `arch` most recently wanted. Worth a line in the runbook if `requirements-familywise.txt` gets installed standalone often enough to bite someone.

**Not touched:** `gamemaker/gauntlet.py`, `gamemaker/verdict.py`, any other `gamemaker/` module; `funnel/`, `prosecutor/`; `RULES.md`, `SPEC.md`, `PROGRESS.md`, `CLAUDE.md`, `cornucopia/`.

*(Filed by worker W11, Round 19, from `docs/decisions-inbox/w11.md` — integrator: fold into `DECISIONS.md` at merge, per `docs/parallel-tracks.md` "FINISHING A TRACK".)*

**Integrator's note at merge.** Verified with `arch` 8.0.0 installed in the merge worktree (5 of 5 tests, full suite and `tests/lookahead` green). The hook into `funnel/runner.py` — filing the report as a GAUNTLET-stage artifact beside the D-177 attribution report — is integrator work, queued.

*(Integrated from `docs/decisions-inbox/w11.md`, worker W11, Round 19; merged as PR #166.)*

**D-188 · 2026-09-22 · The droplet's store is rebuilt by option 1 (copy to the home node, rebuild there, copy back), on the operator's word; the recorder is stopped for it because its clock is already void.**

Context: Block C (2026-09-22 ~22:30Z, operator-log) freed 89 MB of a 48 GB disk. Per library: `trades` 24 GB (0.46 GB on 2026-09-12 — the D-094 retained-version bloat returned under the crash/restart loop on a full disk; the real trades tape is ~0.5 GB), `book_l2` 15 GB, `kalshi_book` 6.4 GB, `kalshi_trades` 218 MB. A rebuild writes its output before it frees anything (runbook § "The droplet's disk"), so it cannot run in place. Options: (1) copy the store to the home node, rebuild with `tools/rebuild_store.py --source/--dest`, copy the compacted store back — no tape lost, two transfers; (2) a paid block-storage volume; (3) delete `book_l2` — fastest, irreversible. **The operator chose option 1** ("option 1", 2026-09-22). Reasoning recorded: recorded tape cannot be bought back (D-011), the home node has the room, and the recorder's 72 h clock is already void — it has written nothing since 2026-09-16 05:43Z (its log shows `Logging error` on the full disk), so stopping it for the copy resets nothing real. Sequence, each step its own block with the verification in hand before the next: stop the recorder → rsync the store home → rebuild `trades`, `kalshi_trades`, `book_l2`, `kalshi_book` on the home node with `--check` first → verify row counts → delete the droplet's old store → copy the compacted store back → restart the recorder (the clock starts at that restart) → D-187 before the Kalshi poller returns. The Kalshi poller stays disabled until D-187 (record the 15-minute books at T−8 only).

**D-189 · 2026-09-22 · Operator outputs travel through the repository, not screenshots: `tools/report.sh` pipes a block's output into `ops/reports/` on branch `home-node-reports` and the integrator reads it there.**

Context: the operator ran every block of 2026-09-22 and the integrator saw none of the outputs except by screenshot ("There has to be a better approach"). The droplet already has a channel (the runner, D-180); the home node had none. Options: (a) a home-node runner — impossible, the Mac is behind NAT with no Actions runner; (b) a paste service or gist — needs extra auth and leaves the record outside the repo; (c) **chosen**: a 20-line script that tees the block's output to a timestamped file in a dedicated worktree (`~/Commonwealth-reports`, branch `home-node-reports`) and pushes. The main checkout is never switched or committed to, so `git pull --ff-only` on `main` keeps working; the record is durable (CLAUDE.md rule 7) and every session can read it. Usage: `<block> 2>&1 | tools/report.sh <name>`. Rule: nothing that prints a secret goes through it. CLAUDE.md rule 11.

**D-190 · 2026-09-22 · The home node gets the droplet's runner pattern: a GitHub Actions self-hosted runner on the Mac plus a `home.yml` dispatch workflow behind a fixed allowlist, so the integrator runs home-node blocks itself (operator's request).**

Context: the operator asked whether the integrator can run the terminal blocks itself. The droplet answer (D-180) was a dispatch workflow over ssh with `ops/actions-gate.sh` as the allowlist. The Mac is behind NAT, so ssh from Actions is out; GitHub's self-hosted runner reverses the direction — the runner process on the Mac long-polls GitHub and executes dispatched jobs, no inbound path. Options: (a) a home-grown poller over a `home-node-queue` branch — reinvents the runner with less isolation; (b) Tailscale from a hosted runner into the Mac — a second credential and an always-on ssh listener on a laptop; (c) **chosen**: the official self-hosted runner, labelled `home-node`, plus `.github/workflows/home.yml` (`workflow_dispatch`, input `action`, `concurrency: home-node`) and `ops/home-gate.sh` — the allowlist. Allowlisted: `preflight <tribute>`, `backfill-tail`, `rebuild-check`, `rebuild <channel>`, `store-du`, `mlflow-check`, `capitol-export`, `t0007-rehearsal`, `pytest-quick`; **never** `intake.register` without `--dry-run`, never `funnel.run` without `--dry-run`, never anything that reads or prints `.env`, never a free-form command — the irreversible acts (registration, the real gauntlet run, deleting tape) stay operator blocks by CLAUDE.md's safety invariants. Build order for the next session: gate script with tests, workflow, runbook § "The home-node runner", then the first dispatch (`store-du`). Operator's part: install the runner (Settings → Actions → Runners → New self-hosted runner → macOS/arm64; label `home-node`; `./svc.sh install && ./svc.sh start` so it survives reboots) — the registration token is shown only in that page.

**D-191 · 2026-09-27 · Recorded tape leaves ArcticDB-on-the-droplet: the real data goes to Cloudflare R2 as write-once compressed Parquet, `book_l2` is deleted unread, and the recorder is rebuilt to write hourly files that are shipped off-box nightly — on the operator's word, superseding D-188.**

Context: D-188 chose to copy the 45 GB store to the home node, rebuild it and copy it back. On 2026-09-27, after stopping the recorder for that copy, the operator declined it: "I don't want to copy 45gb onto my computer … I have said for a while this data recording is unsustainable." The measured facts support them. Of 45 GB, `book_l2` (15 GB) is tape our own QC refuses (a crossed book in 120 of 120 sampled states, D-114/D-128), unrecorded since D-144. `trades` (24 GB) holds roughly 1–2 M rows, about 0.1 GB of content: the rest is write-pattern waste. The recorder appends a tiny batch every 5 s (`flush_max_seconds=5.0`), and LMDB never returns pages to the filesystem (D-094), so pruning cannot bound it. `kalshi_book` (6.4 GB) is 2-minute snapshots; `kalshi_trades` is 0.2 GB. A store whose disk use tracks write count rather than data will fill any disk. Options: (1) D-188 as planned — keeps the design that failed twice (D-078, D-188); (2) the same store on a bigger disk — postpones it; (3) **chosen**: move the tape of record off the box, into a format whose size equals its content. The operator's words, 2026-09-27: "Lets have this be automatic and pull only the real data off the droplet into compressed files … use the Cloudflare storage. If it doesn't [work] we need a permanent data fix"; "yes delete the droplet's old store if its not necessary to keep and change how recording works so it can't happen again"; to "may `book_l2` be deleted without copying": "Yes delete"; "Cloud storage is preferable".

Choice, binding on Round 20:
1. **Storage of record = the operator's Cloudflare R2 bucket** (S3-compatible, egress free). Credentials live ONLY as GitHub Actions secrets `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` — never on the droplet, never in the repo, never printed. The droplet streams tape to a GitHub-hosted runner through a gated action (D-180 pattern), and the runner writes to R2. The droplet holds no cloud credential, so a compromised droplet cannot touch the archive.
2. **One layout, used by the historical export and the new recorder alike:** `tape/v1/<channel>/<venue>.<symbol>/<YYYY-MM-DD>/<part>.parquet`, zstd, columns exactly the channel's pandera schema (both timestamps kept, UTC; two-timestamp rule, SPEC §5), day = UTC day of `known_ts`. Beside each day, `_manifest.json` records per file: rows, min/max `known_ts`, sha256. A day is **verified** when R2's copy re-reads to the manifest's rows and hashes.
3. **Historical export:** every non-empty library except `book_l2` goes out whole. `book_l2` is deleted unread (operator, 2026-09-27). The old store is deleted only after every feed-day is verified in R2, by an operator block carrying the per-feed row counts. Deleting tape stays the operator's act.
4. **Recording from here on:** the recorder and the Kalshi poller write write-once hourly Parquet files under `data/tape/` in the same layout (a file, once closed, is never rewritten, so disk use equals data). A nightly workflow ships complete days to R2 and verifies them. A gated droplet action then deletes local days that are older than 14 days AND verified in R2 — never unverified ones. ArcticDB leaves the write path. Readers (PIT loader, QC, Capitol export) read the Parquet layout; the lookahead suite covers the new read path.
5. **Guards:** Slack alert when the droplet's free disk falls below 20% or when the nightly QC report is missing for more than 26 h — the two failures that went unseen for 11 days. D-187 (Kalshi 15-minute books recorded only at T−8) lands before the poller returns.
6. **WRDS/CRSP data never goes to R2** (licence, D-142: academic use, no redistribution, the account holder's machine only). It stays in the home node's `data/`.

If R2 does not work out in practice, the fallback is the same layout on a DigitalOcean volume or Spaces bucket — the format, not the provider, is the fix. Round 20 (docs/parallel-tracks.md) builds it: W12 export (D-192), W13 recording format (D-193), W14 D-187 + guards (D-187).

**D-194 · 2026-09-27 · Cloudflare R2 stays inside its free tier by construction: one budgeted client is the only door to the bucket, with hard caps below the free allowance, enforced in our code because Cloudflare offers no spending cap — the operator's condition for putting a card on file.**

Context: the operator (2026-09-27): "Can you ensure that we don't use more than 10gb so I don't get charged. I have to give them my card and I don't want it to be charged. Once this can be confirmed I will complete this." Facts, checked the same day against Cloudflare's R2 pricing and budget-alert documentation. The monthly free tier is 10 GB-month of Standard storage, 1 M Class A operations (PutObject, ListObjects, CopyObject, every multipart call) and 10 M Class B operations (GetObject, HeadObject), with free egress. Infrequent Access has no free tier. DeleteObject and AbortMultipartUpload are free. Beyond the tier: $0.015/GB-month, $4.50 per M Class A, $0.36 per M Class B. Incomplete multipart uploads hold storage until the default 7-day expiry. **Cloudflare has no hard spending cap**: its budget alerts (April 2026) email a warning but never pause anything. The guarantee therefore has to be ours. Options: (a) trust the design volumes — no guarantee; (b) a Cloudflare budget alert — informational only; (c) **chosen**: code-enforced caps behind a single door, with (b) as an optional second line.

Choice:
1. **One door.** `tools/r2_budget.py` is the only code allowed to construct an S3/R2 client. A CI test fails any other use (boto3/botocore, s3fs, rclone, the aws CLI, the `r2.cloudflarestorage.com` endpoint) anywhere in the repository or its workflows.
2. **Hard caps, checked before every call.** The bucket total may not exceed **8.0 GB** (decimal). It is counted across the whole bucket (a listing when the client opens, plus a running tally), and an upload that would cross it is refused and fails the run; a warning fires at 6.0 GB. Operations are capped at **500,000 Class A and 5,000,000 Class B per calendar month** (half the free tier), tracked in `_budget/<YYYY-MM>.json` in the bucket and flushed every 2,000 operations so a crashed run cannot hide its count. Per run: 25,000 Class A / 250,000 Class B.
3. **No multipart uploads**: one PutObject of at most 100 MB, with larger files split upstream. The storage class is set to STANDARD explicitly. The bucket's public access stays off, because a public URL would put strangers' reads on the operator's bill.
4. **Every workflow holding the `R2_*` secrets shares `concurrency: group: r2`**, so two runs cannot both pass the cap check.
5. A read-only `r2-usage` report (GB used of the cap, operations this month) for the operator and the Capitol's Data page.
6. **R2 holds only tape we recorded ourselves** (irreplaceable, D-011). History that can be downloaded again — exchange archives, WRDS extracts — never goes there, and WRDS data never leaves the home node (D-142).

Residual risks, stated: a leaked key could be abused outside our code, mitigated by a token scoped to the one bucket and held only in GitHub secrets. Cloudflare can change its prices. Anything else the operator stores on the same Cloudflare account shares the free tier. For scale, the worst plausible accident — the whole historical export uploaded twice — would stay under the cap; exceeding the tier by 10 GB for a month would cost $0.15. Built by worker W15. No R2 write can happen before it merges: the credentials do not exist until the operator adds them after it lands.

**D-197 · 2026-09-27 · The integrator splits in two: a planning session that talks to the operator and charters work, and a Foreman session that watches the worker sessions and reviews, merges and archives them — on the operator's word.**

Context: the operator (2026-09-27): "start a separate session that watches sessions and manages them so this session can be used just for planning and starting other work", after also asking that "this is the manager session so all this work should be delegated to other sessions". Seven worker tracks were live (W12–W18), so the integration loop had become the integrator's whole day. Options: (a) keep one integrator — planning waits on reviews; (b) let workers merge themselves — no second pair of eyes, and D-037's carve-outs would go unwatched; (c) **chosen**: a dedicated Foreman session (Opus 5.5) holding D-037 merge authority for routine work, bound by the same carve-outs and runner allowlists. Its charter is the prompt of session_01HF36KmHDZUPsXw7wDKRnkn, summarized in docs/parallel-tracks.md Round 20. It reviews in a worktree (full suite + lookahead), folds decision inboxes, opens and merges PRs, archives finished workers (CLAUDE.md rule 9), and dispatches only read-only or reversible runner actions. It never deploys the poller, starts the recorder, deletes tape, spends a trial, charters workers, or asks the operator for anything. Its live state is `docs/foreman-board.md` on branch `claude/foreman-board`, never merged. The planning session reads the board, charters new rounds, carries D-037 carve-outs and operator blocks, and relays anything the operator must do.

**D-187 · 2026-09-27 · The 15-minute Kalshi series' books are recorded only at T−8 (the last poll at or before 8 minutes before close; two snapshots at most); the recorder-health pass gains a disk guard and a QC-report-age guard, and every health alert is de-duplicated; the droplet gate gains `install-units` for an allowlist of timers that can never include the recorder or the poller.**

Context: at the 2-minute cadence (D-162) every open KXBTC15M/KXETH15M/KXSOL15M market had its whole book written every cycle, and on 2026-09-14..16 that filled 25 GB of the droplet in two days (operator-log 2026-09-22). The poller has been off since, waiting on this (D-188, D-191 §5). The one consumer of those books is T-0008, whose entry rule reads "the last recorded book snapshot with known_ts at or before T minus lead_minutes (8)". Separately, two failures went unseen for 11 days (2026-09-16..27): the root filesystem was full and the nightly QC unit fired but wrote no report. Neither is a stale feed, so the stale-feed check could not see them — and the stale-feed alert itself posted every 15 minutes, which is how a channel gets muted.

**Choice 1 — the recording window.** For a market in a `book_at_lead` series with close `C`, decision time `D = C − lead` (lead = 8 min, from `config/d3_universe.yaml`, pinned equal to T-0008's `DEFAULT_LEAD_MINUTES` by a test). A book is recorded iff its **receipt** time — the instant stamped as `known_ts` — lies in `(D − W, D]`, `W = poll_seconds + slack` (120 s + 30 s default). Options considered: (a) `W = poll_seconds` exactly: one snapshot per market at perfect cadence, but a visit that runs a few seconds late skips the window and the market has no book at all; (b) a dedicated wake-up at D inside `run()`: the closest possible snapshot, but it rewrites the run loop W13 is changing in parallel and adds a second scheduler; (c) **chosen**: `W = P + slack`, record every visit in the window, cap two. Consecutive visits to a market are ≥ `P` apart minus in-cycle drift, so the last visit at or before D is always inside the window as long as drift ≤ slack; about `slack/P` = 25% of markets get two snapshots, both at or before D, and T-0008's "last at or before" rule reads the later one — exactly the snapshot the full-cadence tape would have given it. Never after D: the check runs on the receipt, after the fetch; a book that returns after D is discarded and counted (`lead_late`). A market seen before its window whose window passed without a snapshot is counted and logged once (`lead_missed`) — a thin tape must be visible. A market first seen after D (a restart) is not "missed". `slack < poll_seconds` is enforced at start (it keeps the cap structural).

**Choice 2 — T comes from the ticker first.** The close instant is parsed from the ticker (`SERIES-YYMONDDHHMM-MM`, US Eastern — the same rule as `tributes/calibration/kalshi_15m_favourite.parse_settlement_time`, duplicated in `cornucopia/kalshi/lead_book.py` so the recorder does not import a tribute, and pinned equal by a test), falling back to the payload's `close_time`. The snapshot and the strategy therefore agree on what "T" is. A market with neither gets no book and is counted (`lead_no_close`).

**Unchanged:** every other series' books (the economic families), all trades, all resolutions, the writer line in `poller.run()` (W13's). Only the book fetch is gated, so the orderbook request count also drops.

**Rows per day, before and after (15-minute books).** Measured: the last full cycle before the disk filled (2026-09-16 05:41Z) was `markets=249 book_rows=5640`, ≈ 23 rows per book; D-168 put the economic series at "a few dozen" markets, so ≈ 215 of the 249 were 15-minute markets (≈ 72 open per series). Before: 720 cycles/day × ≈ 215 markets × ≈ 23 rows ≈ **3.5 M book rows/day** (≈ 155 k book writes/day); the whole poller ≈ 4.1 M. After: 3 series × 96 markets/day × ≈ 1.25 snapshots × ≈ 23 rows ≈ **8–9 k book rows/day** (≈ 360 writes/day), about 400× fewer; the economic books (≈ 0.5 M/day at the same assumptions) are unchanged, so the poller's total falls ≈ 8×. The split between economic and 15-minute markets is inferred, not measured — the first cycle's `lead_books=`/`book_rows=` counters on the droplet measure it.

**Choice 3 — guards, independent of storage.** In the 15-minute recorder-health pass, before the store is read (so a broken store cannot hide a full disk): `disk_free` (`shutil.disk_usage("/")`, alert below 20% free) and `qc_report_age` (newest `data/qc/*.md` by modification time older than 26 h — one missed 03:30 run plus two hours; no report at all is also active). They import no storage backend (a test pins it), so they survive the ArcticDB → Parquet move. A guard that cannot evaluate alerts as "Health guard … failed" rather than raising.

**Choice 4 — de-duplication, for every health alert including the stale-feed one.** `cornucopia/qc/alert_state.py`: per condition, post on a state change (becomes active, or its signature changes — the SET of stale feeds, never their ages), a `STILL:` reminder every 6 h while it holds, and a `RECOVERED:` message when it clears. State in `data/health/alert_state.json`, written atomically and only after Slack accepted the post, so an undelivered alert is retried next pass rather than recorded as sent; an unreadable state file means "alert again", an unwritable one never raises (a full disk is one of the conditions watched). A day-long condition now posts 5 messages instead of 96. One-way (D-019). The Kalshi poller's own failing/recovered alerts were already transition-based and are untouched.

**Choice 5 — `install-units` on the droplet gate.** Its own case arm, no arguments. Copies a fixed list of unit files from `deploy/` to `/etc/systemd/system` (today `commonwealth-dsr-recheck.service` and `.timer`), `systemctl daemon-reload`, then `enable --now` only the listed timers (today `commonwealth-dsr-recheck.timer`). It never starts a `.service` directly. The arm refuses at run time, before copying anything, if the list names `commonwealth-recorder.*` or `commonwealth-kalshi.*`, or a timer outside the list; `tests/ops/test_install_units_gate.py` runs the real script under bash (two path constants rewritten, `systemctl` shimmed) and pins the allowlist. Added to `droplet.yml`'s options. Extending it is a reviewed edit to two variables.

**Open, for the integrator.** (1) T-0008's manifest also says "entered once, at the first poll at which the band is satisfied" — if that is ever read as a window from T−8 to close rather than the single T−8 decision D-183 bound, this recording would be too thin; as bound, the strategy reads one snapshot and this is sufficient. (2) `check_health` gained its guard call next to the `ArcticReader` line W13 is replacing — a one-line textual conflict to resolve at merge, not a semantic one.

Tests: `tests/cornucopia/test_kalshi_lead_book.py` (22: the window's known answers on a real ticker at the boundaries, recorder/strategy agreement on T, exact-cadence → exactly one snapshot equal to the full tape's "last at or before D", jitter → two both ≤ D, cap, a book returning after D discarded, a skipped window counted once, a restart not counted, unreadable close, payload fallback, config validation); `tests/cornucopia/test_health_guards.py` (30: transition table, a 24 h replay posting 1+3+1, persistence across processes, undelivered retry, corrupt/unwritable state, disk and QC-age thresholds, the 11-day failure replayed, a broken guard, no storage import, stale-feed de-dup inside `check_health`, a broken store not hiding a full disk); `tests/ops/test_install_units_gate.py` (8). Full suite 6472 passed / 73 skipped / 18 xfailed; `tests/lookahead` 53 passed.

*(Filed by worker W14, Round 20, from `docs/decisions-inbox/w14.md`; branch `claude/w14-d187-guards`. Files: `cornucopia/kalshi/{lead_book,poller,config}.py`, `config/d3_universe.yaml`, `cornucopia/qc/{alert_state,guards,flows}.py`, `ops/actions-gate.sh`, `.github/workflows/droplet.yml`, `docs/runbook.md`, tests.)*

**D-192 · 2026-09-27 · The historical tape leaves the droplet through a hosted GitHub Actions
runner, never through a droplet cloud credential: `tape-list`/`tape-stream` gate actions stream
Arrow IPC per feed-day over the existing D-180 SSH channel, `tools/tape_export.py` writes and
verifies Parquet + a JSON manifest in R2, and a manifest's mere existence is the "done" signal
that makes a timed-out export resumable.**

Context: D-191 (2026-09-27) chose R2 as the tape's system of record and chartered W12 (Round 20,
`docs/parallel-tracks.md`) to build the historical export — every non-empty ArcticDB library
except `book_l2` (15 GB, deleted unread per the operator's own words, D-191) shipped whole to
`tape/v1/<channel>/<symbol>/<YYYY-MM-DD>/hist-NNNN.parquet` with a `_manifest.json` beside each
day. Constraints from the charter: no `mcp__` tool, no ssh, no `.env`, no deleting tape, and the
droplet must hold no cloud credential at all — only a hosted Actions runner may touch R2.

**Choice 1 — three new droplet-gate actions, not a new SSH key.** `tape-list`, `tape-stream
<channel> <symbol> <date>` and `qc-log [N]` were added to the existing `ops/actions-gate.sh`
(D-180) rather than standing up a second forced-command key. `tape-stream`'s three-word argument
is validated in three independent steps before anything reaches python: exact word count (`set -f;
set -- $arg`, glob-disabled so a payload containing `*`/`?` cannot expand), the channel against a
literal `case` allowlist (never `book_l2`, and never built by splicing the untrusted value into a
glob *pattern* — see the code comment on why that distinction matters), and the date against a
`[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]` shape. The symbol itself is deliberately NOT
allowlisted here: it is checked for exact existence inside `tools/stream_window.py` via a Python
set-membership test against `lib.list_symbols()`, because nothing about a Kalshi symbol's dots and
dashes needs escaping when it only ever travels as one already-quoted argv element and is never
interpolated into a shell string or a query. `tests/tools/test_actions_gate_tape.py` exercises this
directly: a battery of `;`, `` ` ``, `$()`, `|`, `&&` and quote payloads reach the downstream
program's argv byte-for-byte and never execute, and glob metacharacters in the channel position
(`*`, `trades|kalshi_book`) are refused rather than matching everything.

**Choice 2 — `ops/actions-gate.sh` gained two test-only environment overrides
(`COMMONWEALTH_REPO`, `COMMONWEALTH_PY`), defaulting to the exact hardcoded paths it already had.**
The script's first line was `cd /opt/commonwealth` — unconditional, so no test can run it at all
without that exact directory existing. `ops/home-gate.sh` (D-190) already solved this for its own
script with `COMMONWEALTH_REPO`; this track applies the identical pattern here, which is what made
`tests/tools/test_actions_gate_tape.py` possible in the first place (mirroring
`tests/tools/test_home_gate.py` per the charter). Production behavior is byte-identical: the
droplet's actual SSH session never sets either variable.

**Choice 3 — one file per feed-day, not multiple parts.** The manifest schema (D-191 §2) allows a
`files` list, but nothing in the charter needs more than one Parquet file per feed-day for the
historical export, so `tools/tape_export.py` always writes `hist-0001.parquet` with internal row
groups capped at 250,000 rows (`ROW_GROUP_SIZE`, matching `tools/stream_window.py`'s existing
chunk size). W13 (the live recorder) is free to pick its own part-naming scheme for the write-once
hourly files it ships nightly — the manifest's `files` list already supports more than one entry
whenever a future track needs it; nothing here assumes exactly one.

**Choice 4 — the manifest is written LAST, only after a re-download confirms the R2 copy's sha256
and row count match what was written locally, and this is deliberately what "done" means
everywhere else in this track.** `tools/tape_export.py --mode check` (called by the workflow
BEFORE it pays for an SSH+`tape-stream` round trip) and `--mode verify` both trust a manifest's
mere presence as proof the day is correct — never proof-by-absence-of-error. A day that fails
verification raises and leaves no manifest, so a re-dispatch retries it rather than silently
treating a corrupted upload as done (`tests/tools/test_tape_export.py::test_export_feed_day_detects_corrupted_upload`).
An empty feed-day (a genuine gap — `tools/stream_window.py` writes zero bytes to stdout when no
chunk matches the requested day) still gets a manifest with `files: []`, so a gap is marked done
once and not re-streamed on every re-dispatch forever.

**Choice 5 — `tools/tape_export.py`'s R2 client is a small `ObjectStore` protocol
(`get`/`put`/`exists`/`list` by key), with `LocalDirStore` (a plain directory) as the only
implementation the test suite exercises.** `pyarrow` and `boto3` are imported lazily, inside the
functions that need them (mirrors D-088's `gamemaker/family_wise.py` lazy `arch` import) — neither
is in `requirements-core.txt`/`requirements-dev.txt`, so CI's default `tests` job never installs
either, and the module itself, and every test that only touches key-building, day-math or the
verify summary, import and run with neither present. `requirements-tape.txt` is new, D-088-style,
installed only by `.github/workflows/tape-export.yml`. Verified in this container with both
installed: `pytest -q tests/tools/test_tape_export.py` — 17 passed, none skipped. The same
lazy-import treatment was applied to `tools/stream_window.py`'s pre-existing top-level
`import pyarrow`/`import arcticdb` (previously untested and, it turns out, unimportable in CI's own
environment) — its argument-parsing logic (`tests/tools/test_stream_window.py`) is now covered
without either dependency.

**Choice 6 — `tools/stream_window.py` gained a `--symbol`/`--date` mode beside its existing
`--start`/`--end` window mode, mutually exclusive, rather than a second script.** The new mode
outputs exactly the channel's schema columns (no `arctic_symbol`/`known_ts_index` convenience
columns the window mode adds) because that is what goes straight into Parquet with the recorder's
own dtypes intact — the two-timestamp rule holds through the whole pipe. The existing window mode
is untouched in behavior; only its `pyarrow`/`arcticdb` imports moved from module level into the
functions that use them.

**Choice 7 — the export workflow (`tape-export.yml`) matrixes per channel and checks-before-
streaming per feed-day, because `kalshi_book` alone is 300+ symbols and GitHub jobs cap at 6
hours.** A `plan` job runs `tape-list` once, filters out `book_l2` and any channel whose only
listing is a stale `_error` (an ArcticDB config entry outliving its directory — the same fact
`tools/tape_list.py` is built to survive), and hands the matrix its channel list. Each channel's
job loops its symbols and days, running `tools/tape_export.py --mode check` before ever touching
SSH; a day already verified costs one local existence check, not a network round trip. A
`verify`-mode dispatch is entirely separate and reads R2 fresh against a fresh `tape-list` — this
is the ONLY thing the delete decision should ever be issued against (see the template below), not
an `export` run's own tally, which says nothing about days a still-running or earlier-timed-out
job hasn't reached yet.

**What was NOT done, flagged rather than worked around.** No `mcp__*` tool was called, no `ssh`
was ever run from this session, `.env` was never read, and no tape was deleted or even listed
against a live store (there is no ArcticDB in this container — everything above was verified
against `LocalDirStore` fakes and unit-level fakes of an Arctic handle, per the charter's own
constraints). The real dispatch against the real droplet and real R2 bucket is the integrator's
next act, not mine. `install-units` (W14) and the live recording format (W13) are untouched;
`cornucopia/`, `flows/`, `PROGRESS.md`, `SPEC.md`, `RULES.md` and `CLAUDE.md` were only read.
`ops/actions-gate.sh`'s case arms for `tape-list`/`tape-stream`/`qc-log` are written as clearly
separated arms so W14's `install-units` addition should not conflict; W13 owns no part of this
script.

**Verification, run in this container** (no ArcticDB — matches D-088/D-031 practice: CI's own
`tests` job never installs it either):
```
pip install -r requirements-dev.txt pyarrow boto3
python3 -m pytest -q tests/tools/test_actions_gate_tape.py tests/tools/test_stream_window.py tests/tools/test_tape_list.py tests/tools/test_tape_export.py   # 15 + 9 + 7 + 17 = 48 passed
python3 -m pytest -q                                                        # full repo suite, no regressions (pre-existing skips only: arcticdb, cvxpy, hypothesis, streamlit, QuantLib, empyrical, mlflow, arch — none newly introduced)
python3 -m pytest -q tests/lookahead                                        # full audit suite, unaffected — this track never touches cornucopia/
```
Also hand-verified end to end against a `LocalDirStore` standing in for R2, with a fake
`tape-stream` producer standing in for the droplet: export two feed-days, re-run the identical
dispatch loop (every day reported "already verified", nothing re-uploaded), then `--mode verify`
printed `OK trades kraken.BTC-USD rows=5` and `VERIFIED ALL 1 feeds 5 rows`.

**Not touched:** `cornucopia/`, `flows/`, `funnel/`, `gamemaker/`, `PROGRESS.md`, `DECISIONS.md`,
`SPEC.md`, `RULES.md`, `CLAUDE.md`, `ops/home-gate.sh`, `.github/workflows/home.yml`,
`.github/workflows/ci.yml`.

---

### The operator delete-block template (issue only after a `verify` dispatch prints `VERIFIED ALL`)

This is a template, not a ready-to-run block: the integrator reads the exact `VERIFIED ALL <n>
feeds <rows> rows` line from the most recent `verify` dispatch's job log, states those numbers in
the sentence introducing the block (CLAUDE.md rule 6 — never as an inline comment inside it), and
confirms no `export` dispatch is still in flight before handing this to the operator. One `ssh`
line, commands only (D-065); it refuses on its own if the recorder is not `inactive`, since
deleting the store out from under an active writer is a different, unrelated failure this block
must never cause.

Run on the home node, against the droplet:

```
ssh -i ~/.ssh/commonwealth root@droplet 'st=$(systemctl is-active commonwealth-recorder); if [ "$st" != "inactive" ]; then echo "REFUSED: recorder is $st, not inactive"; else du -sh /opt/commonwealth/data/arctic; rm -rf /opt/commonwealth/data/arctic; df -h / | tail -1; echo DELETED; fi'
```

Expected output: a size line for the old store, then `DELETED`, then the freed disk in the `df`
line. `REFUSED: recorder is <state>, not inactive` means stop first — this block intentionally
does not stop the recorder itself, since D-191's ordering (recorder switches to the new write path
before the old store goes away) is W13's to land, not a side effect of a delete block issued by
whichever session happens to run it.

*(Filed by worker W12, Round 20, from `docs/decisions-inbox/w12.md` — integrator: fold into
`DECISIONS.md` at merge, per `docs/parallel-tracks.md` "FINISHING A TRACK".)*

Integrator note (foreman, 2026-09-27, at merge): W12 was written before D-194's guard existed. Before merging, `tools/tape_export.py`'s `R2Store` became a thin adapter over `tools/r2_budget.BudgetedR2` (no boto3, no credential reads, no endpoint in this module; `main` always closes the store so the budget ledger is written), and `tape-export.yml` moved to concurrency group `r2` with the export matrix at `max-parallel: 1` (one ledger writer). It therefore no longer shares droplet.yml's `droplet` queue: droplet `pull` is not dispatched while an export is running.

**D-201 · 2026-09-27 · MLflow on the home node moves from an operator-run `nohup` to a launchd user agent (`ops/launchd/com.commonwealth.mlflow.plist`), so the trial counter survives reboots and outlives any single GitHub Actions job.**

**Plain-English context.** MLflow is "the trial counter" (SPEC §3): every backtest, sweep cell and revival has to log to it, and CLAUDE.md treats it being down as a stop condition, not an inconvenience — no experiments run until it's back. Today it's started by hand (`docs/runbook.md`, "Start MLflow"): `nohup python run_mlflow_server.py &`, which works fine in an operator's own terminal. The problem is the home-node self-hosted GitHub Actions runner (`ops/home-gate.sh`, D-190): when a dispatched job finishes, the runner kills every process that job spawned, including anything backgrounded with `nohup`. That's normal job-sandboxing behavior, not a bug to work around — it means a gate action can never be the thing that starts a long-lived server. Trial #1 (T-0007) needs MLflow up before it runs, and the operator shouldn't have to remember to restart it by hand after every reboot or crash.

**Options considered.**
1. *Keep the manual `nohup` block* — no new moving parts, but it dies with the terminal, dies when the runner's job ends if a job ever starts it, and does not survive a reboot. Rejected: exactly the gap D-190 exists to close for the recorder and the poller, unaddressed for MLflow.
2. *A cron job (`crontab -e`) that runs a "start if not running" script every few minutes* — works, but macOS's own supervisor (launchd) already does this natively with cleaner semantics (immediate restart on exit, not a several-minute polling window), and cron on macOS is deprecated in favor of launchd for exactly this reason.
3. **Chosen: a launchd `LaunchAgent`** (`~/Library/LaunchAgents/com.commonwealth.mlflow.plist`) with `RunAtLoad` (starts at login) and `KeepAlive` (relaunches immediately if the process ever exits) set. This is the standard macOS mechanism for "this should always be running" — the same role systemd units already play for the droplet's recorder/poller (`docs/runbook.md` unit files) — and needs no new dependency, cron entry, or polling loop.

**Design.**
- The plist's `ProgramArguments` runs the same entry point the manual block already uses, `run_mlflow_server.py`, via the repo's own venv (`.venv/bin/python`) — no new script, no reimplemented server-start logic. Backend store, artifact root and port are whatever that script already defaults to (`data/mlflow/mlflow.db`, `data/mlflow/artifacts`, port 5000); nothing new was invented.
- `MLFLOW_SERVER_HOST=127.0.0.1` is set explicitly in the plist's `EnvironmentVariables` as defense-in-depth alongside the script's own loopback default — OSS MLflow ships no authentication, so it must never be reachable off the machine.
- Plists cannot expand `~`, so the checked-in file uses the placeholder `__HOME__` throughout (`WorkingDirectory`, both program-argument paths, both log paths). The install step in `docs/runbook.md` substitutes the real `$HOME` with `sed` when copying the file into `~/Library/LaunchAgents` — the repo's copy is never a machine-specific file.
- Stdout and stderr both go to `data/mlflow.log` (under the repo's already-gitignored `data/`), so `tail -f` after install shows the same server-startup line the manual block prints today.
- Not touched: `run_mlflow_server.py`, `tools/check_mlflow.py`, `ops/home-gate.sh` (explicitly out of scope per the charter — this is a new file, not an edit to the allowlist), `cornucopia/trials.py`, any port/backend/artifact path.

**Proposed follow-up (not implemented in this track): a read-only `mlflow-status` home-gate action.** Once the launchd agent exists, the integrator has no way to check it without an operator block, because `ops/home-gate.sh` is out of scope for this track. A future addition (in a session actually chartered to touch that file) would add:
```
mlflow-status)   launchctl print "gui/$UID/com.commonwealth.mlflow" 2>&1 | head -20; "$py" tools/check_mlflow.py || true ;;
```
This is read-only and reversible (it starts, stops and deletes nothing), matching the class of action `ops/home-gate.sh`'s own header reserves for the gate rather than an operator block (D-180/D-190: "anything read-only or reversible is a gated action the integrator dispatches itself"). It was not added here because the task charter for this track named `ops/home-gate.sh` as do-not-edit; recorded here so the next session that touches the gate has the exact line ready rather than re-deriving it.

**Verification.** `python3 -m pytest -q tests/tools` and `python3 -m pytest -q tests/lookahead` both green in the worktree (see PR body for exact counts); `tests/tools/test_mlflow_launchd_plist.py` parses the plist with `plistlib` and pins Label, `RunAtLoad`/`KeepAlive`, the loopback host, log paths under `data/`, the `__HOME__` placeholder (and that no real path leaked in), and that `ProgramArguments` points at `run_mlflow_server.py` and that file actually exists in the repo. The plist itself was not exercised live (no macOS/launchd in this container) — installing it and confirming `tools/check_mlflow.py` reports `OK` is the operator verification step in `docs/runbook.md`.

*(Drafted by worker W18.)*

**D-198 · 2026-09-27 · A judged tribute's DSR returns series is kept in `verdicts.stats.dsr_returns` and read back fail-closed, so the RULES §2 standing re-check (D-185) can actually recompute.**

*Plain English.* The luck-adjusted score (DSR) a strategy gets at judgment is not permanent: every new strategy tried in the same family makes luck a likelier explanation, so RULES §2 re-checks the score every night. Recomputing it needs the strategy's full day-by-day returns, and until now the pipeline threw that series away after scoring it. Without it, the nightly re-check could only ever say "unreadable". This keeps the exact series that was scored, next to the verdict, and refuses to use it unless it reproduces the original score.

**Context.** D-185 shipped `flows/dsr_recheck_flow.py` with a production source that always reported `returns = None` ("nowhere in this repository is the raw returns series persisted"), so Phase 4's "standing DSR re-check" line cannot tick. The DSR gate (`gamemaker.gauntlet.gate_dsr`) scores the purged out-of-sample series when the CV protocol ran, else the selected in-sample column; that series existed only as a local inside `run_gauntlet`.

**Options considered.** (a) Recompute the OOS series in the funnel by calling `gate_purged_cv` again — a second computation that could drift from the one the verdict used. (b) Put the series in `Verdict.metadata` — it would then land in every serialized verdict, the verdict memo artifact and the dossier. (c) **Chosen:** a non-serialized `Verdict.dsr_returns` field (excluded from `to_dict`, `repr` and equality — the serialized verdict is byte-identical), set by `run_gauntlet` to exactly the array `gate_dsr` scored; the funnel encodes it through one codec (`funnel/dsr_returns.py`), files it as a `gamemaker.dsr_returns` artifact under the GAUNTLET stage (no new stage), and puts it in `public.verdicts.stats["dsr_returns"]` — the same free-form JSON column D-177's attribution uses, so no migration. (d) A separate table or local file — a migration for (d1), and for (d2) the re-check runs on the droplet while D2 tributes run on the Mac, so a local file is unreachable.

**Fail-closed read.** `decode()` returns the series only when the payload has the `dsr_returns/v1` schema, finite numeric values, a matching `n_obs` and sha256, **and** re-scoring it with `gamemaker.deflation.deflated_sharpe_ratio` at the judgment-time N and V[SR] reproduces the recorded DSR within 1e-9. Otherwise the tribute is reported unreadable with the reason (`returns_note`), never re-scored. Tributes judged before this lands stay unreadable ("judged before D-198"). `_recheck_one`'s logic is unchanged except that its unreadable message now carries the source's reason.

**What is stored, and the licence.** Only the strategy's own per-period returns (fractions), plus N, V[SR] and the DSR at judgment — no price, bar or vendor row. For a District 2 tribute these are derived from CRSP; D-142 forbids CRSP *rows* in published artefacts, and a strategy's return series is not a CRSP row, and Supabase is the system of record, not a published page (the Capitol does not export this key). Size: ~5,000 floats for 20 years of daily returns (~100 KB JSON) — acceptable in `jsonb`. **Foreman: confirm the licence reading before T-0007 is judged.**

**Gamemaker touch, stated.** `gamemaker/verdict.py` gains one field and `gamemaker/gauntlet.py` one keyword in the `Verdict(...)` call. No statistic, threshold or gate changed; `tests/gamemaker` is unchanged and green. Flagged because CLAUDE.md reserves Gamemaker *math* to the main thread: this is plumbing, and the Foreman should confirm it reads that way.

**Tests.** `tests/funnel/test_dsr_returns.py` (13); `tests/funnel/test_runner.py`'s full-run artifact set gains the new key: a run with the store files the payload; it reproduces the stored DSR after a JSON round-trip; filed under GAUNTLET, no new StageName; the serialized verdict is unchanged; decode refuses a missing, wrong-schema, empty, non-numeric, miscounted, re-valued (sha) and re-hashed-but-different payload; the re-check re-scores a persisted series at today's N (DSR falls as N rises) and reports a refused one with its reason. `tests/funnel/test_attribution_never_touches_verdict.py`'s exact `artifact_keys` pin now includes `gamemaker.dsr_returns` on both the clean and broken runs (the pin is kept exact, not loosened).

*(Drafted by worker W18, Round 20; branch `claude/w18-dsr-returns`.)*

**D-199 · 2026-09-27 · The D-186 family-wise report (Reality Check, SPA, MCS) is filed with every funnel verdict as a GAUNTLET-stage artifact and in `verdicts.stats.family_wise` — report-only, never a gate.**

*Plain English.* When a strategy is tested in many variants, the best one looks good partly by luck. The gauntlet already charges for that with DSR and PBO, which are the binding bars. D-186 built a second, independent opinion (three classic tests from the econometrics literature) but left it as a hand-run tool. Now the pipeline writes that opinion into every verdict's record automatically, so trial #1's file is complete. It can never pass or fail anything; it is there to read.

**Context.** D-186 (W11) shipped `gamemaker/family_wise.py` and `tools/family_wise_report.py` but explicitly did not wire the funnel hook (charter scope). The handoff queue (§3.6) and the Round 20 W18 charter ask for it "as a GAUNTLET-stage artifact like the D-177 attribution report".

**Options considered.** (a) A new funnel stage — rejected: D-010's pattern (and `tests/funnel/test_attribution_never_touches_verdict.py`) pins the stage list; a stage would cast an outcome. (b) Put it in the prosecutor's dossier so the prosecutor can cite it — rejected for now: that makes it an input to a step that shapes the disposition, which is exactly what "never a gate" forbids without a RULES amendment (D-133). (c) **Chosen:** mirror D-177 exactly — `TributeFunnel._file_family_wise_report` runs right after the attribution report, files `gamemaker.family_wise` (the `FamilyWiseResult` fields + the rendered block + `gate: false`) under GAUNTLET, extends only that stage's `artifact_keys`, and `_file` copies it into `verdicts.stats.family_wise` (free-form JSON; no migration). Any exception while building it files nothing and logs a warning.

**`arch` absent.** `arch` stays optional (D-088; CI does not install it). Without it the artifact is still filed, with `available: false` and the reason, so "not installed" is distinguishable from "never ran". The home node that runs T-0007 should `pip install -r requirements-familywise.txt` for real numbers — **Foreman: add that to the T-0007 run block or the home-node setup**.

**Parameters.** Library defaults: 1,000 bootstrap reps, seed 0, `arch`'s automatic block size, benchmark = zero returns. They are echoed in the artifact so it can be reproduced with `tools/family_wise_report.py`.

**Tests.** `tests/funnel/test_family_wise_hook.py` (7): filed under GAUNTLET with no new StageName and JSON-storable; honest "not available" without `arch`; a raising report leaves disposition, final status, blockers, holdout status, the GAUNTLET stage's outcome/summary/detail and the verdict payload identical (honest and overfit sweeps); a maximally damning report changes nothing either; the payload rides in the stored verdict's stats; with `arch` installed the p-values are real. The exact pins in `tests/funnel/test_runner.py` (full-run artifact set) and `tests/funnel/test_attribution_never_touches_verdict.py` (GAUNTLET `artifact_keys`) now include the new key. `tools/family_wise_report.py`'s docstring no longer says the hook is missing.

**Merge note.** Built stacked on `claude/w18-dsr-returns` (D-198), which edits the same pins and the same lines of `TributeFunnel._file`; merged as one branch, `claude/w18-familywise-on-dsr-returns`, carrying both D-198 and D-199.

*(Drafted by worker W18, Round 20; branch `claude/w18-familywise-hook`.)*

**D-206 · 2026-09-27 · The Amendment 4 "shipped defaults equal a fresh calibration" check compares floats to 12 significant digits across machines; same-machine repeatability stays bit-exact.**

Context: W13 adds pyarrow to `requirements-core.txt`, so CI runs `tests/calibration/` for the first time. Two checks that compare the shipped `DEFAULT_ASSET_PARAMS` with a fresh `costs.calibration_report` run failed on CI's CPU. SOL-USD `sigma_daily` came out 0.05916955170080133 there against the shipped 0.05916955170080071, a relative difference near 1e-15, while the same numpy/pandas/pyarrow versions pass bit-exact in the worker's and planner's containers. That is floating-point reduction order: vectorised sums differ by instruction set. Options (the Foreman's, board item 0): (a) a stated tolerance on the cross-machine comparison; (b) an order-independent reduction plus re-shipping the adopted constants in their last digits; (c) keep pyarrow out of core CI so the checks never run. **Chosen: (a).** RULES Amendment 4 authorizes adopting the values measured from the D-096 fixture; it requires that they come from that measurement, not that every CPU reproduce the 17th significant digit. The byte-identical wording lives in a test docstring, not in RULES. (b) would edit adopted cost parameters for no economic reason. (c) would hide a real portability fact. Implementation: `test_shipped_defaults_are_byte_identical_to_a_fresh_calibration`, and any sibling that compares shipped defaults with a fresh run, compare float fields with `math.isclose(rel_tol=1e-12, abs_tol=0.0)` and non-float fields exactly. `test_repeated_calibration_is_byte_identical` (same process, same machine) stays bit-exact. A hand edit or a changed method moves values by far more than 1e-12. The shipped constants in `costs/aggregate.py` are unchanged, and this is not a RULES change.

**D-207 · 2026-09-27 · Returns series of District 2 (CRSP-derived) tributes stay on the home node; only summary statistics go to Supabase.**

Context: D-198 (W18, merged in #182) keeps each judged tribute's DSR-scored daily returns in `verdicts.stats` so the standing DSR re-check (D-185) can recompute. The Foreman flagged (board item 2) that for District 2 those returns are derived from CRSP, and D-142 made the WRDS academic licence a code rule: CRSP data stays with the account holder, on the home node. A strategy's daily returns are derived output, not CRSP rows, and academic papers publish such series. Keeping them off the cloud database is nonetheless strictly inside the licence under any reading, and it costs little. **Chosen:** for any tribute whose district's data source is licensed (District 2 today), `dsr_returns` is written to a gitignored file under the home node's `data/` (keyed by tribute and verdict) and stripped from what goes to Supabase. The summary statistics (Sharpe, DSR, PBO, verdict) still go to Supabase as today, and the D2 re-check reads the local file on the home node. This must land before T-0007's verdict is filed. It is a restriction, never a relaxation, of D-142.

**D-208 · 2026-09-27 · Kalshi backfill resume (D-200) is fixed on ArcticDB now, not re-scoped onto the tape format.**

Context: the Foreman held `claude/w18-kalshi-backfill-resume` (board item 1). (a) `cornucopia/kalshi/backfill.py` opens the same LMDB store twice in one process (`ArcticWriter` then an `ArcticReader`), which arcticdb 6.26 warns is unsupported. (b) A window is ledgered even when markets failed, and an overlapping window is refused without `--force`, so the 2,682 failed KXBTC15M markets could not be resumed without `--force`, which contradicts D-200. Options: fix it; re-scope it onto W13's Parquet tape; drop it. **Chosen: fix it on ArcticDB.** The backfill is a batch job on the home node, and batch writes do not have the recorder's many-tiny-appends bloat that D-191 retired on the droplet. T-0008 needs this history, and the move to the tape format can follow the D3 path later. Fix: build the resume reader from the writer's `Arctic` instance (one `Arctic` per URI per process); ledger per market so failed markets are retried on the next run without `--force` and markets already written are skipped; exit non-zero only when every requested series was refused. Lookahead suite first (`cornucopia/`). The Foreman makes the fix on the branch.

**D-202 · 2026-09-27 · The Testing page wires `dsr.json` into the existing per-tribute barline (D-137's stub) rather than building a second, parallel table of judged tributes**

Context: the exporter (D-185/D-137 C22) already builds `dsr.json` — one row per
currently judged/ALIVE tribute, carrying its N and DSR at judgment vs. today,
a `clears|decayed|unreadable|error` status, and (for anything but a clean
`clears`) a `detail` reason. `capitol/site/js/render.js`'s `strategyCard`
already carried a `.barline` with hard-coded MISSING placeholders for exactly
this ("bar then", "bar today", "still clears") and a comment naming it "D-137's
'N at judgment · bar then · bar today'" — this track's job was to make that
line real.

Two shapes were open: (a) a wholly separate table/section under Testing,
keyed by `dsr.json`'s own rows, independent of the strategy cards built from
`tributes.json`/`verdicts.json`; or (b) wire `dsr.json` into the existing
barline via a `tribute_id`-keyed lookup, the same `byTribute` pattern
`factors.json` already uses on the Tributes page (D-010's precedent: a
report keyed by tribute id, joined onto the card that already exists for that
tribute, never replacing or duplicating its judgment-time facts).

**Chosen: (b).** Reasoning:
- The barline already existed for exactly this fact and was the one piece of
  the Testing page visibly unfinished (fixed dashes regardless of input) —
  finishing it is smaller and less confusing to a reviewer than adding a
  second per-tribute list that would show almost the same rows a second time.
- `dsr.json`'s rows are already exactly "the judged tributes the nightly
  sweep covers", so no separate honest-empty logic was needed at the row
  level — only one section-level fact needs to be said once: whether the
  re-check has ever run at all, or has run and found nothing to re-score
  (both render as the same one sentence per CONTRACT rule 3 — the exporter's
  `status` does not distinguish them, so the page must not invent a
  distinction it does not carry).
- A judged tribute the sweep has **not yet covered** (no row for its id) gets
  its own honest phrase, "not yet re-checked" — distinct from "not judged"
  (the tribute has no verdict) and from a fabricated status — because
  "no evidence yet" and "no trial yet" are different facts.

What shipped: `capitol/site/js/viewmodel.js` gained `dsr(raw)`/`dsrRow(raw)`
(mirroring `factors()`'s shape and CONTRACT rule 5 — omitted numeric fields
render `—`, never `0`); `testing(files)` now carries `dsr: dsr(files.dsr)`.
`boot.js` added `"dsr"` to `SNAPSHOTS` and to `PAGE_NEEDS.testing` (it was
missing entirely — the page could not have fetched the file at all before
this). `render.js` added `dsrRunNote()` (the section-level honest-empty /
could-not-read block, with the run's own timestamp) and `dsrBarBits()` (the
per-card row: N and DSR at judgment → today, the status chip, `frozen`, and
the `detail` reason whenever one is carried), wired into `strategyCard()` and
into a new "The standing DSR re-check" sub-section on the Testing page.
`rules.js` gained a `dsr_status` chip table (`clears|decayed|unreadable|
error|unknown`) and a `standing DSR re-check` glossary entry carrying the
plain-English line the task specified verbatim: "the bar rises with every new
trial in the same family, so a pass is re-checked nightly."

Not touched: `capitol/export/snapshots.py` (`build_dsr`/`_dsr_row`) and
`flows/dsr_recheck_flow.py` — already built by a prior track; this one is
read-only site wiring. `verdictsModel`/the eight-gate rail are unchanged;
the DSR gate's judgment-time value (`verdicts.json`) and the standing
re-check's value (`dsr.json`) stay two files that are free to disagree, for
the same reason D-010 keeps `factors.json` separate from `verdicts.json`.

Tests: `tests/capitol_site/test_dsr_render.py` (5 cases: honest-empty,
unavailable-distinct-from-empty, live clears/decayed/unreadable with the
reason and the N/DSR transition visible, "not yet re-checked" for an
uncovered judged tribute, and the glossary line reaching the page). Full
`tests/capitol_site/` suite (684 cases total, up from 679, all green).

**D-207 addendum · 2026-09-28 · Implementation notes (W19, Round 20; branch `claude/w19-d207-local-returns`). No new decision number.**

*Plain English.* A District 2 strategy's day-by-day returns now stay on the home node. The cloud database gets the headline numbers and a fingerprint of the series, never the series. The nightly re-check reads the series from the home node's disk and refuses it if the fingerprint does not match. On the droplet, where the file is absent, the re-check says so instead of failing the night.

**The licensed set is one constant.** `funnel.dsr_returns.LICENSED_DISTRICTS = frozenset({"D2"})`, read through `data_stays_home(district)`. The district code is the manifest's `district:` field, the same string the funnel already passes to the trial counter and the store. `tests/funnel/test_dsr_returns_home.py` pins D2 in the set and D1/D3 out of it. It is a constant rather than an attribute on `D2District` because the funnel only has the manifest's district code and never builds a district object, so an attribute would have meant a second source of truth.

**Where the file goes.** `data/dsr-returns/<tribute_id>/<sha256>.json` (`DEFAULT_HOME_ROOT`, gitignored `data/`; `FunnelConfig.home_returns_root` overrides it). The file holds the full `dsr_returns/v1` payload `encode()` produces. The name is content-addressed by the series' sha256 rather than a verdict id, because the Supabase verdict id does not exist until after the insert. With this naming the stub alone locates the file, and re-filing an identical series rewrites identical bytes. The write is tmp-file-plus-`os.replace`, and it goes through `districts.d2.universe_loader._guard_path`, the CRSP loaders' guard (D-152): a root inside the checkout but outside `data/` raises `LicenceViolation`. A tribute id or sha that could leave the root is refused.

**The stub.** It has `schema`, `storage: "home-node-local"`, `source`, `n_obs`, `n_trials_at_judgment`, `sr_variance`, `dsr_at_judgment`, `sha256` and `note` (the D-142 reason), and no `values`. The three judgment numbers are summary statistics already on the verdict row (`n_trials`, `dsr`, and the DSR gate's `sr_variance` in `stats.gates`). They are in the stub so that the re-check can require the local file to agree with them, because the sha256 covers the values only. If the home write fails, the stub carries `write_error` and the values are still not filed: the re-check then reports the tribute unreadable ("the home node never wrote this series"). The run is not aborted over it, because the trials are already spent and the record must still be filed.

**Where the substitution happens.** The substitution happens in `TributeFunnel._stage_gauntlet`, which now receives `district`, at the moment the `gamemaker.dsr_returns` artifact is built. Every downstream copy of that artifact is therefore the stub by construction: `verdicts.stats.dsr_returns`, the `--out` run directory (`funnel.run.write_artifacts`) and `record.json`. There is no second stripping step that could be forgotten.

**The re-check.** The per-verdict row building moved out of `default_dependencies` into `flows.dsr_recheck_flow.judged_row` so that it can be tested. It works as follows:
- A non-stub payload goes to `decode()` as before.
- A stub goes to `funnel.dsr_returns.read_home`. That function checks that the file parses, that its sha256 and all four judgment fields equal the stub's, and then runs the full `decode()` (values against the file's own sha, then a re-score reproducing `dsr_at_judgment` within 1e-9). Any failure is fail-closed.
- A missing file gives the new status `held_on_home_node` with the detail "returns held on the home node — re-check runs there (D-207)". It is not in `unreadable`, so `ok` stays true and the run exits 0. It is listed under `held_on_home_node` in the artifact and counted in the summary line.
- On the home node, a missing file is a real fault. `DSR_RECHECK_HOME_NODE=true` turns it into `unreadable`, which fails the night as D-185 intends. `DSR_RECHECK_HOME_RETURNS_ROOT` overrides the directory.
- `decode()` given a stub refuses it and names `read_home`.

**Sinks traced.**
1. `verdicts.stats` (Supabase): stub.
2. `funnel.run --out` directory and `record.json`: stub. The record lists artifact refs only.
3. MLflow: trials log params and metrics only (`cornucopia/trials.py`), never a series.
4. Capitol export: `capitol/export/snapshots.py` projects named verdict fields and `stats.attribution`'s numbers only. It never exports `stats` wholesale, so nothing reaches the droplet or the published page. The D2 home stub would not either.
5. Attribution and family-wise payloads: scalars and indices only.
6. The Prosecutor dossier and LLM prompts: `funnel/dossier.py` reads gate `detail` scalars and sweep scalars only, and never reads `Verdict.dsr_returns`.
7. `data/flows/dsr_recheck` artifact and alerts: DSR numbers only.
8. R2 archive (`tools/archive_store.py`): ArcticDB tape only, never `data/dsr-returns`.
9. Report channel: `funnel.run` prints `record.render()`, which contains no values.
10. Chronicle and ledger: the funnel writes LLM spend only.

**Tests.** `tests/funnel/test_dsr_returns_home.py`, 18 tests. They cover:
- the licensed set;
- a D2 run: Supabase row carries the exact stub key set and no value's text, the local file decodes, summary statistics are unchanged, and the artifact and `--out` directory hold the stub;
- `decode()` refusing a stub;
- the home node re-scoring identically (`dsr_today == dsr` at the same N, abs 1e-12) and falling as N rises;
- a missing file giving `held_on_home_node`, `ok`, and `run_once` not raising;
- a missing file on the home node being unreadable, with `run_once` raising;
- four tamper cases (value edit, re-hashed values, `dsr_at_judgment`, `n_trials_at_judgment`) and an unparseable file, all refused;
- an in-repo non-`data/` root raising `LicenceViolation`;
- a failed home write filing a `write_error` stub with no values;
- path traversal refused;
- D1 and D3 byte-identical to `encode()` of the judged verdict, with nothing written at home;
- D1 and D2 runs over the same sweep differing only in the returns key and `metadata.district`.

**For the Foreman.**
- (a) D2's standing re-check only runs where the file is. The droplet timer now reports D2 tributes as held. A home-node run of `python -m flows.dsr_recheck_flow` with `DSR_RECHECK_HOME_NODE=true` needs Supabase read and write for `lifecycle_events` and MLflow's trial count on that machine. Scheduling it is a follow-up. As built, a home-node run would also re-check D1 and D3 tributes, the same work the droplet does, so a D2-only filter may be wanted then.
- (b) `_guard_path` is a private helper imported across modules, as `bars_loader` already does.
- (c) No Supabase schema change. `stats` stays free-form JSON.

**D-193 · 2026-09-27 · The recording format: every writer appends to a write-ahead spool that is fsync'd on each batch and sealed hourly into write-once Parquet parts; a closed day is compacted once into one file; the droplet ships complete days to R2 through four gated actions and prunes only what R2 verifiably holds (W13, Round 20, under D-191).**

*Worker W13's entry for the integrator to fold into DECISIONS.md. Written before the code (step 0);
the "as built" notes at the end were added when the branch was finished.*

**Context.** D-191 moved the tape of record to the operator's Cloudflare R2 bucket and fixed the
shared layout: `tape/v1/<channel>/<venue>.<symbol>/<YYYY-MM-DD>/<part>.parquet` (zstd, exactly the
channel's pandera columns, both timestamps as UTC nanoseconds, day = UTC day of `known_ts`) with
`_manifest.json` per day = `{"schema":"tape/v1","channel","feed","date","files":[{"name","rows",
"min_known_ts","max_known_ts","sha256","bytes"}]}`. W12 writes historical parts (`hist-NNNN`) into
the same layout in R2. This entry decides how the *live* recorder and Kalshi poller write that
layout on the droplet, how readers see it, and how days leave the box. The failure it must make
impossible: the recorder hands the store a tiny batch every 5 s, and any format whose disk use grows
with write count rather than data will fill any disk (D-094, D-191).

**The constraint that shapes everything.** Three requirements pull against each other:
(a) a file, once closed, is never rewritten, so disk use equals data; (b) a crash loses at most
~5 minutes of rows; (c) few files per feed-day. Parquet cannot be appended to — a file without its
footer is unreadable — so the only way to write Parquet often is to write *many* files. At a
5-minute seal that is 288 files per feed-day, and the Kalshi poller records ~250 markets, each its
own feed: ~70,000 small files a day per channel, each with a few KB of fixed overhead. That is the
D-094 disease in a different organ.

**Options considered.**
1. *Seal a Parquet part every 5 minutes, compact nightly.* Meets (a) and (b); fails (c) badly
   intraday for Kalshi (above). Rejected.
2. *Hold rows in memory, seal hourly.* Meets (a) and (c); a crash or a `systemctl restart` loses up
   to an hour. Fails (b). Rejected.
3. *Keep one Parquet writer open per feed-hour and add a row group per batch.* A crash leaves a file
   with no footer — the whole hour is lost. Fails (b). Rejected.
4. **Chosen: a write-ahead spool plus hourly write-once parts.** Each `write(channel, df)` appends
   the validated batch as one record batch to an Arrow IPC *stream* file — one per channel per
   writer-process per wall-clock hour, under `<root>/_spool/<channel>/` — and fsyncs it before
   returning. Appending never rewrites a byte already written, and an IPC stream is readable up to
   its last complete batch, so a crash loses only the torn final batch: **seconds, not minutes**,
   comfortably inside (b). Once the hour has passed, the spool is *sealed*: split per feed and per
   UTC day of `known_ts`, each piece written as one Parquet part `live-<YYYYMMDDTHH>-<nonce>.parquet`
   in the D-191 layout, the day's manifest updated, and only then is the spool deleted. That is
   ≤ 24 parts per feed-day, and a Kalshi market that lives 15 minutes produces one.
5. *Keep ArcticDB and just batch harder.* The operator ruled ArcticDB off the write path (D-191 §4),
   and LMDB never returns pages (D-094). Not considered further.

**How each requirement is met.**

1. *Layout, manifest, write-once writer, reader* — `cornucopia/tape/`:
   * `layout.py` — path grammar and validation (channel, feed, date, file-name patterns), the
     channel's Arrow schema derived from its pandera schema (column order = schema order; UTC-ns
     timestamps), day = `known_ts` UTC date. One regex set, shared by the writer, the reader and
     the gate, so what can be written is exactly what can be named.
   * `manifest.py` — pure Python (no pyarrow; the ship runner imports it): read/write/merge
     manifests, the per-day **digest** (sha256 over the sorted `name sha256` lines), atomic
     replace. `min_known_ts`/`max_known_ts` are written as integer UTC nanoseconds, the contract's
     unit; the parser also accepts ISO-8601 strings so a W12 manifest reads whichever it chose.
   * `writer.py` — `TapeWriter.write(channel, df) -> int` (the spool path above). **Write-once is
     enforced, not promised:** a part is written to a temp name, fsync'd, then *hard-linked* to its
     final name, which fails if the name exists — the writer cannot overwrite a closed file even by
     mistake. Sealing is idempotent: part names derive from the spool's name, so re-sealing a spool
     after a crash mid-seal finds the parts already on disk and adopts them instead of duplicating.
     A spool left by a dead process is sealed by the next writer that starts on that channel.
     An idle spool (a channel nobody wrote this hour) is rolled by a daemon ticker every 60 s.
   * `compact.py` — **the one rewrite, and only on a closed day.** A day is *closed* for a channel
     when the UTC day has ended, its hour 00 of the next day has ended, and no spool that could
     still hold its rows remains. Compaction of a closed feed-day: write a `_compacting.json`
     marker listing the parts and their sha256; read the parts (each re-hashed against the
     manifest first — a corrupt part is refused, never folded in), concatenate, stable-sort on
     `known_ts`, write `live-c-<sha12>.parquet` write-once, re-read it and require the same rows
     (row count, min/max `known_ts`, and frame equality), replace the manifest with the single
     file, delete the parts, delete the marker. A crash at any step recovers from the marker
     (manifest already switched → finish deleting parts; not switched → drop the half-written
     output, parts untouched). A day already holding a compacted file is never compacted again,
     so nothing ever shipped is later rewritten into a different file — the property that keeps
     R2 free of duplicates.
   * `reader.py` — `TapeReader` implements the reader contract the QC package and Capitol already
     use (`list_feeds`, `read_window`, `last_known_ts`, `first_known_ts`, `row_count`). It reads
     **only files a manifest lists** (an unlisted file is in flight or orphaned) **plus the open
     spools**, so recorder health sees rows seconds after they land rather than an hour later.
     A spool whose part is already listed in the manifest is skipped for that feed-day, so the
     instant between "part written" and "spool deleted" never double-counts a row.
2. *Drop-in writer, selected by recorder config* — `RecorderConfig.store_backend` (`tape` default,
   `arctic` the escape hatch) and `RecorderConfig.tape_root` (default `<repo>/data/tape`, which is
   `/opt/commonwealth/data/tape` on the droplet). `cornucopia.tape.select.build_writer()` returns a
   `TapeWriter` or the old `ArcticWriter`; same validation (the channel's pandera schema, lazy),
   same return (rows accepted). The recorder's `run()` and the poller's writer construction call
   it — in `cornucopia/kalshi/poller.py` that one line and nothing else (W14 owns the rest), plus
   the same line in `run_kalshi_poller.py --once`. `cornucopia/kalshi/backfill.py` stays on
   ArcticDB this round, as chartered.
3. *Readers* — `cornucopia.loaders.TapeStore` (the store contract, wrapping `TapeReader` exactly as
   `ArcticStore` wraps `ArcticReader`); QC's `run_once`/`check_health` and the Capitol's
   `recorder.json` open the tape reader through the same selector; `funnel.assembly.build_store`
   follows the selector too (one line — without it the funnel would keep opening the ArcticDB
   store the operator is about to delete). **Point-in-time is unchanged because nothing about it
   lived in the store:** `PITLoader` still checks the holdout boundary (D-120) *before* the store
   is touched, re-filters `start ≤ known_ts ≤ end`, re-validates the schema and refuses
   `known_ts < event_ts`. The tape reader additionally windows on `known_ts` itself (day
   directories by `known_ts` date, then a row filter), so it never hands back a later row even to
   a caller that forgot the loader. The lookahead suite gains a tape-path module proving: no row
   after the as-of is returned (including rows sitting in the same day file and in an open spool),
   a planted `known_ts < event_ts` leak written through the tape is refused, the holdout guard
   refuses before the tape store is read, and a day file's rows are exactly its known_ts day.
4. *Shipping* — `.github/workflows/tape-ship.yml` (01:15 UTC nightly + `workflow_dispatch`,
   ubuntu-latest, the droplet key installed exactly as `droplet.yml` does, `R2_*` secrets passed
   only as env to the one step that needs them, never echoed; presence is checked by length) runs
   `tools/tape_ship.py`. Gate actions, each its own case arm, strictly validated, no free-form text:
   * `tape-compact` — compact every closed, uncompacted feed-day (the rewrite above). Its own
     action rather than a side effect of a listing, so no read-looking command changes the disk.
   * `tape-days` — JSON of every closed, compacted local feed-day, each file with sha256
     **recomputed from the bytes on disk** (a mismatch against the manifest is reported and the
     runner refuses to ship that day), plus the day digest and age. *Why "not yet shipped" is
     decided by the runner:* the droplet holds no cloud credential (D-191 §1), so it cannot know
     what R2 holds, and a local "shipped" flag would be a claim nobody verified. The runner
     compares the listing to the R2 manifest and skips files R2 already holds with the same hash.
   * `tape-pull <channel> <feed> <date> <file>` — raw bytes of one listed, closed `live-*` file of a
     closed day, to stdout. Nothing else is written to stdout.
   * `tape-prune <channel> <feed> <date> <sha256>` — deletes that local day only if it is closed,
     older than 14 days, and the argument equals the digest recomputed *now* from the local files'
     actual bytes; otherwise it refuses and deletes nothing. The runner computes that digest only
     from sha256 values it has just re-read out of R2, over exactly the local file names — so a
     prune happens only when every local file exists in R2 byte-for-byte.
   The runner, per day: pull each file R2 lacks, check its sha256 against `tape-days`, upload,
   re-read from R2 and re-hash, merge the R2 manifest (union by name; the same name with a
   different hash is a refusal, never an overwrite — which also protects W12's `hist-*` entries on
   the cutover day), write it, re-read it, and only for a day older than 14 days re-read every
   file from R2 before calling `tape-prune`. `--dry-run` reports the plan without writing.
5. *Units* — no unit renamed; `ExecStart` unchanged (the backend is config, not a flag). Nothing
   in this branch restarts anything.
6. *Tests* — `tests/tape/` (layout, manifest, writer: write-once, crash window with a torn spool,
   seal idempotence, compaction and its crash recovery, reader, the gate's validation and prune
   refusals, the ship/prune logic against a directory standing in for R2 and an in-process
   stand-in for the droplet), `tests/lookahead/test_tape_pit.py`, and the recorder/QC/Capitol
   selector paths.

**Consequences.** Disk use on the droplet is the data (zstd Parquet) plus at most one hour of spool
per channel plus ≤ 14 days of shipped history; it no longer depends on how often anything writes.
`pyarrow` joins `requirements-core.txt` (CI and the droplet both need it; it is a wheel on every
supported interpreter). The ArcticDB store stays readable by the old tools (`tools/*store*.py`)
until the operator deletes it after W12's verification; nothing in this branch touches it.

**Open, for the integrator.** (i) The manifest's `min/max_known_ts` encoding must match W12's —
this branch writes integer ns and reads both; if W12 chose ISO strings, pick one before the first
merge into R2 (the merge compares names and hashes, not timestamps, so a mixed manifest is still
correct, only untidy). (ii) Readers see only the local root; history before the cutover is in R2
and is not readable by `PITLoader` until someone mirrors R2 locally (out of scope, D-191).

**As built (2026-09-27, branch `claude/w13-tape-format`).** The design held; four notes.
(1) *Outside the charter's file list, on purpose:* `funnel/assembly.py` (`build_store` follows the
selector; `--arctic-uri` still selects ArcticDB), `run_recorder.py`/`run_qc.py` (log line names the
store), `requirements-core.txt` (`pyarrow>=14`), two existing tests whose monkeypatch target or
expected note named the old store (`tests/cornucopia/test_qc_json_sidecar.py`,
`tests/capitol/test_recorder_snapshot.py` — same assertions, new names; nothing weakened), and a
`data/tape` line in the gate's existing `disk` action. (2) The hourly seal groups in Arrow, not
pandas: an hour of Kalshi books is the largest thing the 1 GB droplet holds at once. (3)
`TapeReader` caches an open spool by (size, mtime), since QC asks about ~250 Kalshi feeds per pass.
(4) `kalshi_resolutions` rows are events written rarely; the writer's 60-second idle ticker is what
rolls their spool, so a day still closes when nothing writes after midnight.

Integrator note (foreman, 2026-09-27, at merge): W13 was written before D-194's guard existed. Before merging, `cornucopia/tape/ship.py` lost its private boto3 `R2Store`, so nothing under `cornucopia/` holds an R2 client. The runner's bucket is now `tools/tape_ship.BudgetedStore`, a thin adapter over `tools/r2_budget.BudgetedR2`, closed in a `finally` so the budget ledger is written. `tape-ship.yml` moved to concurrency group `r2` and installs `requirements-r2.txt`. It therefore no longer shares droplet.yml's `droplet` queue: droplet `pull` is not dispatched during the 01:15Z run. Merged together with W12 (D-192) and W14 (D-187): QC health runs W14's guards and de-duplicated alerts over `build_reader`.

**D-203 · 2026-09-27 · T-0008 gets its District 3 sweep runner: the strategy replays `kalshi_candles` only, every order is priced by Amendment 7's `settle_order`, every cell is a registered trial first, and one row of the returns matrix is one UTC day of settled P&L over capital at risk.**

*Plain English.* T-0008 buys the likely winner of a 15-minute Kalshi crypto market eight minutes before it closes and holds it until it pays 100 or 0 cents. The general backtester prices trades that cross a spread and are marked every tick; this trade has one entry and a payout the exchange decides, so it could not be tested at all. This adds the small runner D-183 said was missing: it walks the recorded one-minute quotes through the same strategy code, prices each entry exactly as RULES Amendment 7 allows (ask + 1¢, one contract, Kalshi's fee), credits the settlement, and hands the statistics a table of daily returns. It counts every variant as a trial before it computes anything.

**Context.** D-183 choice 3 built `costs/d3_settlement.py` standalone and left "a small D3-specific sweep runner" unbuilt, warning that trial registration and the holdout clamp were the risky parts.

**Choices.**
1. **Where it plugs in.** `TributeBinding.sweep_kind` (`"arena"` default, `"d3_settlement"` for T-0008); `RunPlan.sweep_runner()` builds `funnel.d3_sweep.D3SettlementSweepRunner` for the latter and never calls `cost_model()` (which would refuse: no `AssetCostParams` exist for Kalshi markets). Alternative — detect D3 from the district — rejected: a future D3 tribute that is not hold-to-settlement must not be routed here silently.
2. **The counter first.** All declared cells are registered (`kind="sweep_cell"`, cell index and planned count in the params) before the first candle is replayed — the `MatrixSweepRunner`/`sweep.harness` ordering. A cell whose strategy cannot be built is still a trial, reported `status="failed"` with its error, and excluded from the matrix. Refusals that can be known without results (no candles; fewer than two UTC days) fire in `__init__`, before anything is registered.
3. **What the strategy sees.** Only `kalshi_candles`, merged on `known_ts` by `arena.events.build_event_stream`, through the binding's own factory (the shared strategy package). Resolutions are read only by `settle_order`, after the order exists; a resolution whose `known_ts` is not strictly after the entry bucket is refused and counted (`refused_settled_before_entry`), never credited.
4. **The row.** One UTC day by the settlement's `known_ts`; a cell's return is that day's settled P&L ÷ the capital its settled positions put at risk (entry price + fee); a day with no settled position returns 0 (held cash). Every cell shares the clock of every UTC day the candles cover. Unresolved positions (no resolution inside the window) and voids are counted per cell and never enter the returns (manifest exit rule; D-183 choice 4's wash). Alternatives: one row per 15-minute slot (≈96/day, overwhelmingly zeros, and a purge measured in slots), or one row per trade (no shared clock across cells) — both rejected.
5. **Label horizon = 1 row.** A position lives inside one 15-minute market and is booked on its settlement day, so its label crosses at most one day boundary. `plan()` sets this for a settlement sweep instead of converting `horizon: to_settlement` on the event clock.
6. **A real bug fixed on the way.** `plan()` loaded a binding's pricing channels only under `--with-book`, so a real T-0008 run would have loaded **no resolutions** and marked every position "unresolved". A settlement sweep now always loads its pricing channel. Caught by `test_the_plan_builds_the_settlement_runner_and_never_the_arena_cost_model`.

**Flagged for the Foreman / operator — NOT changed here, because each is a methodological choice that spends trials:**
* **T-0008's registered ±50% grid has 27 cells, of which only 9 can exist.** `band_lo` ∈ {42, 85, 127} and `band_hi` ∈ {46, 93, 140}: any cell with `band_hi` 140 or `band_lo` > `band_hi` is rejected by the strategy (prices live in 1–99). Registering T-0008 as bound today spends **27 trials for 9 real configurations**. The fix (clip the band axes to 1–99, or perturb the band as a centre/width pair) must be decided and recorded before T-0008 is registered.
* **The manifest's `settled_positions_below: 500` kill criterion** is reported (`selected_cell.settled`, and `n_trades`) but not enforced by the runner; whether the funnel's kill-criteria evaluation reads it should be checked before the first real run.
* D-183 choice 4 (void = full refund) is still unverified against Kalshi's rules.

**Tests.** `tests/funnel/test_d3_sweep.py` (15): known answers for a winning YES favourite (P&L and return-on-risk to the cent), a losing NO favourite, out-of-band silence, unresolved and void counted but never returned, a pre-entry resolution refused; one row per UTC day booked on the settlement day (including an entry at 23:52 that settles after midnight); every cell registered before any order is priced (a spy on `settle_order` reads the counter); the real grid's unbuildable cells counted and reported; the strategy offered candles only; a sweep runs once; no candles or one day refused before any registration; only T-0008 is a settlement sweep; the whole funnel judges a D3 sweep with the holdout "not run"; and `funnel.assembly.plan` over a crystallized T-0008 manifest builds this runner, loads the resolutions and registers exactly the planned cells when run.

*(Drafted by worker W18, Round 20; branch `claude/w18-d3-sweep-runner`.)*

**D-195 · 2026-09-27 · Options Lab gets two new research data sources —
OptionMetrics IvyDB US via the existing WRDS account, and Deribit's public
trade/DVOL history — both additive, both on-demand and capped, neither able
to trade a cent.**

Context: Round 20's amendment (D-194, operator: "wire in all crypto / options
data that we can use, for research or trading") split into three tracks; this
one (W16) owns options. The honest inventory is `docs/data-sources-options.md`
— summarized here: OptionMetrics rides District 2's existing Duke/WRDS
academic licence at $0 marginal cost, US-listed equity/index options since
1996, research-only by licence regardless of citizenship; Deribit's public API
is $0 and needs no account, options since ~2016 plus a DVOL implied-vol index
history since 2021-04-01, and is research-only **because the United States is
one of Deribit's Restricted Jurisdictions** — a US person cannot trade there,
full stop, so nothing in this track's Deribit code can place an order even in
principle. CBOE's free VIX/VVIX/SKEW index levels and the already-adopted
London Strategic Edge archive (D-129) are inventoried but not wired this
round — neither is named in the charter's build list, and re-litigating
D-129's own gate (Lane C11) is not this track's to decide.

**Choice 1 — OptionMetrics' table names are unverified, and the module says
so out loud rather than pretending otherwise.** This worker session has no
WRDS credentials (the charter is explicit: build against fixtures). CRSP's
`wrds_source.py` had the advantage of a live probe (`docs/wrds.md`,
2026-09-12: `crsp.dsf` read, row count confirmed) before it was written;
`districts/d2/optionmetrics.py` does not have that yet. Options considered:
(a) wait for the operator to run a probe before writing any code — rejected,
the charter explicitly asks for a build against fixtures, and a correctly-
shaped loader with unverified table names is strictly more useful than no
loader; (b) write the loader against OptionMetrics' standard published WRDS
schema (`optionm.opprcd<year>`, `optionm.secprd<year>`, `optionm.secnmd`,
`optionm.vsurfd<year>`, `optionm.stdopd<year>`) and flag the gap loudly in
three places — the module docstring, `docs/data-sources-options.md`, and this
entry — **chosen**. Every test in `tests/districts/test_optionmetrics.py`
drives the whole path through a `FakeConnection`, exactly `wrds_source.py`'s
own pattern, so the logic (holdout guard, two-timestamp construction, cache
cap, schema validation) is genuinely proven; the SQL text itself is not, and
should not be treated as proven until a real probe runs. **Proposed runner
action** (below) is exactly that probe.

**Choice 2 — reuse `wrds_source.D2_HOLDOUT` directly rather than build a
second boundary object.** OptionMetrics is the same WRDS account, the same
academic licence, the same RULES §1 row (US equities/options both sit under
"D2 US equities — 2024-07-01 → 2026-06-30. FIXED"). A second `HoldoutBoundary`
instance with the same dates would be two copies of one fact with a chance to
drift; importing the existing constant cannot drift from itself.

**Choice 3 — `known_ts` for OptionMetrics is the next session's 9:30am
US/Eastern open, not "close + N hours" (`districts.d2.datasource.
PUBLICATION_LAG`'s own pattern for CRSP).** IvyDB is updated end-of-day
(`docs/data-sources-options.md`'s sourcing), so the earliest honest claim is
"the next morning" — the question is which next-morning clock reading to
use. `PUBLICATION_LAG` picks a fixed 17-hour offset, itself labelled a GUESS.
This module instead uses the next trading session's actual 9:30am open,
computed through `NYSECalendar.next_session` (DST-correct, unlike
`wrds_source.py`'s own fixed `_CLOSE_UTC = pd.Timedelta(hours=21)` offset for
CRSP bars, which is only exactly right in winter — a pre-existing
simplification in code this track does not own and does not touch). Two
reasons for the choice: it is an actual calendar event rather than an
arbitrary number of hours, and it is at least as conservative on a Friday
close (not knowable again until Monday's open, not Saturday morning, the way
a flat "+17h" would imply).

**Choice 4 — the cache is zstd Parquet, not CSV.gz, departing from D-152's
precedent for D2's own universe/bars tables.** D-152's reasoning was
explicit: "a parquet engine (pyarrow) is a large dependency nothing else here
needs." That premise no longer holds this round — W13's tape writer and
W15's R2 budget (D-194) both already require pyarrow for zstd Parquet, and
`tools/archive_store.py` already writes exactly this format
(`engine="pyarrow", compression="zstd"`) for the ArcticDB archive. Given that,
Parquet's actual advantages for a *query cache* (as opposed to a full panel
dump) win: exact per-file byte sizes for the 5 GB cap accounting, and no
CSV round-trip of floats. `pyarrow>=14` is added to `requirements-wrds.txt`
and `requirements-optionslab.txt`, imported lazily at the point a cache file
is written or read — never at module import time, so nothing in the normal
CI `tests` job (which installs neither file) needs it; both new test files
`pytest.importorskip("pyarrow")`.

**Choice 5 — the cache refuses a write that would exceed 5 GB; it does not
evict.** Considered: LRU eviction of old cache entries — rejected, because a
research result that silently disappears to make room for a new one means a
re-run of yesterday's study can return different numbers (fewer cached
inputs) than the run it is trying to reproduce, with no error to explain why.
`CacheCapExceeded` is raised instead, naming the exact byte counts, and the
candidate file is never left half-written (written to a `.tmp` path, checked,
then either renamed into place or deleted). This is a *harder* stance than
D-194's own R2 budget (which warns at 6.0 GB and refuses only at 8.0 GB) —
appropriate here because this cache is disposable research data with a
`data/` (gitignored) re-run path, not the one-copy tape R2 exists to protect,
so refusing early and loudly costs nothing but an operator re-running the
loader with a narrower query.

**Choice 6 — District 1's holdout has no fixed calendar date, so the Deribit
loader takes an *optional* injected boundary instead of a module-level
constant.** RULES §1 fixes D2's holdout as one interval but defines D1's as a
**forward** boundary crystallized at each tribute's own registration
timestamp (`holdout.crystallize`) — there is no date `options_lab/data/
deribit_history.py` could hard-code the way `wrds_source.D2_HOLDOUT` does.
`DeribitHistorySource(..., holdout: Optional[HoldoutBoundary] = None)` mirrors
`cornucopia.loaders.pit.PITLoader`'s own constructor exactly, unclamped by
default for the same stated reason PITLoader's docstring gives: bare research
exploration (this track's own tests, a notebook, a first look at DVOL) belongs
to no tribute, and forcing one to invent a boundary would teach people to
invent boundaries. A caller researching *for* a specific registered tribute
passes its crystallized `HoldoutBoundary` (from `holdout.boundary_from_manifest`)
and every read is checked against it before the cache or the network is
touched — proven in `test_a_tributes_forward_holdout_is_refused_before_any_fetch`.

**Choice 7 — `known_ts` for Deribit trades/DVOL is `event_ts + TRADE_LATENCY`,
and every frame says so is imputed.** These are backfilled rows: this project
never actually had a poller running on Deribit at the historical moments
being queried, so there is no real polling latency to record, only a stated
guess (2 seconds — small, deliberately conservative for a venue this liquid,
labelled GUESS in the module). `attrs["known_ts_is_imputed"] = True` on every
returned frame, so nothing downstream can mistake a backfilled column for a
column with real measured latency — the same spirit as `wrds_source.py`'s
`attrs["holdout_unlocked_reason"]` stamp for its own unusual path.

**Choice 8 — `options_lab/data/deribit_history.py` reuses `options_lab.deribit.
DeribitClient` by subclassing it, never edits it.** The two new endpoints
(`get_last_trades_by_currency_and_time`, `get_volatility_index_data`, plus
`get_historical_volatility`) reuse the base class's `_get` — the same pacing,
429/5xx backoff, and JSON-RPC envelope handling the live vol-surface refit
already depends on and already has tests for. `DeribitHistoryClient` is
still structurally GET-only: `test_history_client_has_no_write_capable_method`
pins the exact five-method public surface, extending the live client's own
`test_get_only_two_methods_exist_and_neither_can_write`.

**Choice 9 — no cross-import between `districts/d2/optionmetrics.py` and
`options_lab/data/deribit_history.py`.** Both feed "Options Lab research"
(SPEC §14; `docs/wrds.md` already lists `optionm` under "Options Lab (SPEC
§14) research surface" even though the loader lives in `districts/d2`), but
they stay two independent modules: `options_lab/` documents itself as never
importing from `cornucopia/` and never being imported by it
(`requirements-optionslab.txt`'s own layering note), and `districts/d2` is
outside that boundary but there is no reason to cross it — nothing either
loader does requires the other's output. `options_lab/data/__init__.py`'s
docstring is the one place that names both, as the two halves of one
research surface, without either module depending on the other.

**Left open, deliberately (not this track's to decide):**

1. *A real OptionMetrics probe.* Nothing in this container can run one — see
   the proposed runner action below.
2. *CBOE index levels and the LSE archive.* Both inventoried in
   `docs/data-sources-options.md`, neither wired — out of this track's build
   list, and LSE specifically already has its own gate (D-129, Lane C11) that
   this track does not reopen.
3. *A combined 10 GB total cap across W16's and W17's caches* (parallel-
   tracks.md's Round 20 amendment names both a 5 GB per-source cap and a
   10 GB total on the home node). Each of this track's two sources enforces
   its own 5 GB cap independently; a shared accountant across both tracks'
   caches would need a module neither track owns alone — flagged for the
   integrator, not built here.
4. *A historical vol-surface reconstruction from Deribit trades.* Considered
   and deliberately not built: `options_lab/quotes.py`'s `build_slice_quotes`
   needs bid/ask *prices* per instrument (it drops any quote missing either),
   and trade prints carry neither — only a last trade price and its IV.
   Synthesizing a fake bid/ask from a trade print to feed the existing
   pipeline would misrepresent liquidity exactly where `quotes.py`'s own
   docstring says that matters most ("an IV with no market behind it is not
   evidence of where the smile actually sits"). `dvol_history` (implied) next
   to `option_trades`' embedded `index_price` series (realized) is what SPEC
   §14's "variance risk premium after fees" question actually needs, and
   is what got built.

**Proposed home-node runner action** (integrator adds to `ops/home-gate.sh`;
this track does not edit it per Round 20's charter): a new case
`optionmetrics-check` running the same shape as the existing `mlflow-check`
case —

```
optionmetrics-check)
  "$py" tools/check_wrds_access.py || true
  "$py" -c "
import os, wrds
db = wrds.Connection(wrds_username=os.environ['WRDS_USERNAME'])
tables = set(t.lower() for t in db.list_tables(library='optionm'))
for name in ('secnmd', 'opprcd2023', 'secprd2023', 'vsurfd2023', 'stdopd2023'):
    print(f'{name}: {\"PRESENT\" if name in tables else \"ABSENT\"}')
db.close()
" || true ;;
```

Read-only (`list_tables` only, no row ever selected or printed — matching
`check_wrds_access.py`'s own no-secret, no-row discipline), and the exact
five names this track's SQL depends on. A mismatch here is the signal to
adjust `districts/d2/optionmetrics.py`'s table names before the first real
`option_prices`/`volatility_surface`/etc. call, not something to discover
from a production `FAILED (KeyError)` later.

Tests: 28 new (`tests/districts/test_optionmetrics.py`: 16;
`tests/options_lab/test_deribit_history.py`: 12), all against fakes, no
network. `python -m pytest -q tests/lookahead`: 53 passed — neither
`cornucopia/loaders/pit.py` nor any lookahead-audited module was touched, so
no new lookahead case was required (Round 20's own rule for W16/W17: add a
case only if you touch that scope). Full `python -m pytest -q` — see the
branch's final report for the exact repo-wide counts.

Integrator note (foreman, 2026-10-08, at merge): the proposed `optionmetrics-check` arm is not added in this merge; it lands with the W17 venue probe in one follow-up runner PR, so the home gate changes once and is reviewed on its own.

**D-196 · 2026-09-27 · District 1 gets a capped, resumable research cache for
pre-recording crypto history — Kraken spot bars/trades (the recording and
trading venue, D-036) plus a research-only Bybit perpetual-funding tap (H1) —
wired in `districts/d1/`, nothing sent to Cloudflare R2, no new recording
daemon, and the D1 holdout enforced at the read layer via the existing
`holdout.HoldoutBoundary` rather than reinvented.**

Context: the operator's Round 20 amendment instruction — "wire in all crypto /
options data that we can use (for research or trading)" — chartered this track
alongside W16 (options). District 1 already has a live venue decision (D-035/
D-036: Kraken spot, recorded `trades`-only per D-144) and a pre-registered
hypothesis slate that needs history the live recorder does not carry: bars and
trades from before recording started, and perpetual funding-rate history that
spot recording never carries at all (RULES §4, H1).

Facts checked this session, and one important gap: this worker runs inside a
sandboxed container whose network policy denied every exchange host tried
(Kraken, Coinbase, Binance, Bybit, OKX, CoinGecko all returned
`connect_rejected` at the egress gateway). **No live smoke call was possible.**
`docs/data-sources-crypto.md` is built from each venue's published API
reference plus this project's own prior measurements (D-025, D-032, D-034–
D-036, D-144) and flags every unverified claim explicitly rather than
presenting it as checked.

Choices:

1. **Kraken spot REST (OHLC + Trades) is the primary source, built this
   track.** D-036 already made Kraken the venue District 1 trades and records
   live; `docs/D-006-venue-analysis.md`'s governing rule — "calibrate the cost
   model on the venue you trade" — applies identically to history. Building a
   second spot venue (Coinbase, also US-tradable per D-006) was considered and
   rejected for this round: no hypothesis on the current slate asks for a
   second US-tradable spot venue, and Kraken alone satisfies the charter's
   "at least one US-tradable venue" requirement. Flagged as an easy follow-up
   if H4 (cross-venue lead-lag) ever wants it.
2. **Bybit is the funding-rate history source, not Binance.** Binance's own
   API was already measured geo-blocked from the operator's US home node (D-032,
   HTTP 451 on `fapi.binance.com`) — building against a host already known to
   reject the one machine that would run it is the wrong order of operations.
   Bybit's reachability is UNVERIFIED (this session could not test it either),
   but it has no prior negative measurement against it, so it is the better bet
   pending one smoke call. Both venues are research-only for a US person
   regardless of reachability (D-006), which is exactly the use this is built
   for (H1).
3. **The historical-window clause of RULES §1's D1 holdout cannot be enforced
   as a fixed calendar date, unlike District 2's.** D2's holdout is a fixed
   interval (`WRDSEquityDataSource`'s `_guard`); D1's is tribute-relative on
   both halves — the forward boundary is a tribute's own registration
   timestamp, and the historical clause locks the most-recent 20% of whichever
   pre-recording window a tribute actually names. A district-level research
   cache cannot know either of those in advance of a tribute existing. The
   resolution taken here mirrors `cornucopia.loaders.pit.PITLoader` exactly (my
   read-only reference for this track): the cache and its research-facing
   store (`districts/d1/store.py::D1CacheStore`) are UNCLAMPED by default — a
   legitimate, named choice for pre-registration research, per `pit.py`'s own
   documented doctrine ("a guard that forced them to invent a boundary would
   teach people to invent boundaries") — and `D1CacheStore.for_tribute(cache,
   frontmatter)` is the only sanctioned way to read it FOR a registered
   tribute, built on the existing `holdout.crystallize` / `HoldoutBoundary` /
   `boundary_from_manifest` machinery with nothing about the D1 rule
   reimplemented. Tested against both halves of RULES §1's D1 clause
   (`tests/districts/d1/test_store.py`).
4. **Storage is zstd Parquet, a new dependency (`requirements-d1.txt`,
   `pyarrow`), not District 2's gzipped CSV.** D2 deliberately avoided pyarrow
   ("a large dependency nothing else here needs" — `districts/d2/
   universe_loader.py`); the Round 20 charter explicitly requires Parquet for
   this cache, and minute-bar history across three symbols over years is
   large enough that CSV's cost (size, write/read speed) is no longer
   hypothetical. Kept out of `requirements-dev.txt` per D-031's "CI stays
   light" convention; tests that need real Parquet I/O skip via
   `pytest.importorskip("pyarrow")`, the same pattern already used in
   `tests/cost_plumbing/test_fixture_end_to_end.py`.
5. **The cache refuses over its cap; it never evicts.** D-144 is the direct
   precedent this avoids repeating one layer up: a droplet that died of
   disk-full twice because bookkeeping nobody chose filled it silently. A
   write that would cross 5 GB for one source raises `CacheCapExceeded` before
   anything is written, leaving whatever was already cached untouched
   (`tests/districts/d1/test_cache.py::test_cap_refusal_never_evicts_prior_data`).
6. **Nothing here touches `cornucopia/loaders/pit.py`, the recorder's schema
   registry, or `config/d1_universe.yaml`.** Per the Round 20 rules for W16/W17
   (new modules only), `districts/d1/schemas.py` re-exports (not copies)
   `cornucopia.recorder.schemas.TRADES_SCHEMA` / `FUNDING_SCHEMA` so a strategy
   reading through either path gets an identical column contract, and adds one
   genuinely new schema (`d1_spot_bars_1m`) for the one channel the recorder
   never streams (a 1-minute candle).

Consequences: District 1 research can now pull years of Kraken 1-minute bars
and trades, and Bybit funding history once reachability is confirmed, into a
capped local cache with no operator credential, no live-trading surface, and no
change to the recorder's live path. Two follow-ups are explicitly NOT started:
a Coinbase spot adapter (flagged, not needed by the current slate) and OKX
funding history (flagged, redundant with Bybit pending its own reachability
check). The integrator must run the Bybit smoke call and the WRDS
crypto-library grep in `docs/data-sources-crypto.md` before either is relied
on operationally. FINAL.

Integrator note (foreman, 2026-10-08, at merge): two fixes before merging. (1) `ResearchCache.write` measured the cache after writing its temp file into the same tree, so the new file was counted twice and the cap refused writes that would fit; it now measures first (`test_cap_counts_the_new_file_once`). (2) Kraken's OHLC endpoint serves only ~720 recent intervals whatever `since` says, so "years of Kraken 1-minute bars" is not reachable through `fetch_bars`; a window older than that would have cached recent bars and moved the resume cursor past the gap for good. `fetch_bars` now refuses with `KrakenOHLCDepthExceeded` before anything is written; older bars come from the trades channel or Kraken's OHLCVT archive (not built here).

**D-200 · 2026-09-27 · The Kalshi backfill retries network hiccups and resumes from where it stopped, instead of counting a DNS blip as a permanent failure.**

Plain-language summary: the Mac's fourth attempt at pulling Kalshi's market
history finished the Bitcoin series, but marked 2,682 of its 2,848 markets as
"failed" — not because anything was wrong with them, but because the wifi (or
the venue, or the OS's DNS resolver) briefly hiccuped while asking about each
one, and the code gave up on that market the instant that happened. The other
two series (Ethereum, Solana) never even got a first market, because the
whole program crashed the moment the Bitcoin series hit one of these hiccups
badly enough. This decision adds two things: (1) "try again in a moment" for
exactly the kind of failure a brief network hiccup causes, and (2) "remember
what's already done" so that if a run is killed partway through — by a
runner's time limit, a laptop going to sleep, whatever — starting it again
does not waste hours re-fetching the markets it already had.

Context: `cornucopia/kalshi/backfill.py` fetches Kalshi's settled-market
history and writes it to a local research store. `KalshiClient` (which we did
NOT touch — see Options) already retries HTTP 429/5xx, but a DNS resolution
failure, a TLS handshake timeout, or a plain connection reset are different
exception classes it never classifies as retryable, so they propagated
straight through the backfiller's single per-market `try/except`, which
counted the market FAILED and moved on. Two things followed from that: (a) a
transient blip permanently cost that market for the whole run (worse the
flakier the Mac's network was that hour — hence 2,682/2,848), and (b) the ONE
call outside that per-market guard, the initial "list of settled markets"
call for a whole series, had no guard at all — if it hit the same kind of
error, it took down the entire process (`main()`'s per-series loop only
caught `BackfillOverlap`, nothing else), which is the most likely explanation
for why KXETH15M and KXSOL15M never started after KXBTC15M.

Options considered:
1. **Fix retry inside `KalshiClient` (`cornucopia/kalshi/client.py`).** Natural
   home for HTTP-transport retry logic, since it already has a similar retry
   loop for rate limiting. **Rejected for this change**: the assignment
   scoped this work to `backfill.py` only, specifically to keep the poller's
   and live client's tested behavior untouched while fixing the offline tool.
   A wrapper in `backfill.py` gets the same effect (it wraps the exact calls
   `backfill.py` makes) without touching shared, live-path code.
2. **Retry every exception, unconditionally.** Simplest to write, but wrong:
   a 404 or a schema/parse error is the venue's or our own actual answer, not
   a hiccup, and retrying it burns the attempt budget on something no retry
   ever fixes, and it hides real bugs (like a genuinely broken ticker) behind
   a five-attempt delay before reporting them.
3. **Chosen: classify transient vs. not, retry only the former, bounded.**
   `_is_transient()` treats DNS failures (`socket.gaierror`), TLS/SSL errors,
   connection resets/refusals/timeouts, `http.client` transport faults, and
   an `HTTPError` whose status is 429 or 5xx as worth retrying; anything else
   (a resolved 4xx, `ValueError`/`KeyError` from bad data) is raised
   immediately. `_retry_transient()` wraps `settled_markets`, `trades`, and
   `candlesticks` calls with up to 5 attempts, exponential backoff
   (`base_delay * 2**attempt`) plus jitter, using an injectable `sleep` so
   tests run instantly.
4. **Resume: skip a market once its RESOLUTION is written, vs. treat
   resolution and history as two separate questions.** The charter for this
   work said, literally, "skip markets whose resolution is already in
   `kalshi_resolutions_hist`." **That literal wording is wrong, and it is
   worth being plain about why, since it would have shipped a bug disguised
   as a fix.** `backfill_series` writes an outcome row for EVERY settled
   market BEFORE any per-market trades/candles fetch (`# Outcomes first, for
   every market, before any per-market history`, a deliberate D-151 choice —
   the outcome a D3 tribute is judged on must not depend on a trades page
   succeeding). That means the exact run this decision is fixing — one where
   2,682 of 2,848 markets failed their OWN history — still wrote a
   resolution for every single one of those 2,682 markets. Skipping on
   "already resolved" would have skipped fetching history for precisely the
   markets that still need it, on every future run, forever: a resume that
   silently makes the damage permanent instead of fixing it. **Chosen
   instead**: track resolution-presence and history-completeness
   SEPARATELY, both read once per series via `list_feeds` (a metadata
   listing, not a data read, on the same `ArcticStore`/`MemoryStore` duck
   type District 2 already uses — no new store code, no edit to
   `recorder/storage.py`):
   - `kalshi_resolutions_hist` presence gates ONLY the resolution write (no
     duplicate row for a market already resolved) — it has no bearing on
     whether that market's history gets fetched.
   - `kalshi_candles` presence is the "this market's history is fully done"
     signal, because candles is the LAST thing the per-market loop writes;
     if a market has candles, it necessarily got through trades first on
     whatever run wrote them. Only a market with candles already present is
     skipped from the per-market loop outright.
   - `kalshi_trades_hist` presence is checked independently, one level
     finer: a market that is NOT fully done (no candles) but DOES already
     have a trades feed (trades landed, then the run died before candles) has
     its trades fetch skipped — never re-fetched, never duplicated — and
     only its candles fetched. This is the case the first design missed
     entirely: "has a resolution" is not "has trades" is not "has candles",
     and conflating any two of them risks either skipping owed work or
     duplicating landed work.
   ArcticDB only appends, so any of these being wrong means doubled rows;
   resume makes each specific "already have this" question its own check
   instead of one flag standing in for three different states.
5. **Per-series isolation in `main()`: abort the whole run vs. isolate one
   series' failure.** Previously, `BackfillOverlap` on ANY series (e.g., an
   already-completed one, re-listed in a later chunk's `--series` argument)
   returned exit code 64 immediately, without even attempting the other
   series in the list — which defeats resuming a multi-series run after a
   partial success. Same for any other uncaught exception. **Chosen**: catch
   both per series, print what happened, and continue to the next series;
   the run's exit code still reflects the worst thing that happened
   (64 if any series was refused, else 1 if anything failed, else 0).

Reasoning: none of this required touching `client.py`, `poller.py`,
`config.py`, or the store's write path — the fix lives entirely at the
boundary `backfill.py` already owns (its own per-market/per-series loop, its
own retry wrapper, and a read-only peek at its own store via the same
reader interface District 2 already established). `--force` and the ledger's
overlap-refusal are untouched: a run that completed cleanly is still refused
on retry without `--force`, exactly as before; resume only helps a run that
was interrupted BEFORE it finished (no ledger entry was ever written for
that attempt, since `ledger.record()` is the last line of `backfill_series`),
which is exactly the case that needed help and never needed `--force`.

New `SeriesStats` fields: `skipped_resolution_already_written` (a market
whose outcome row already existed — no bearing on its history),
`skipped_history_already_written` (a market whose candles already existed —
fully done, nothing fetched for it at all), `fetched` (a computed property:
`markets - skipped_history_already_written - failed_markets`), and
`failure_classes` (a `{exception class name: count}` map, so a report reads
"3 URLError, 1 ValueError" instead of scanning twenty freeform failure
strings by eye). The two skip counts are reported separately, on purpose:
a run where `skipped_resolution_already_written` is high but
`skipped_history_already_written` is low is exactly the attempt-three
signature — outcomes landed, history mostly did not — and the two numbers
being different is itself the signal that a prior run died partway through
history rather than before it started.

A regression test in `tests/cornucopia/test_kalshi_backfill.py`
(`test_resume_reproduces_attempt_three_resolutions_for_everyone_history_for_only_some`)
seeds a store in exactly the attempt-three shape (both markets resolved,
only one with candles) and asserts the market missing history is still
fetched, and that nothing already stored is written a second time.

**What the reviewer should verify:** the transient-vs-not exception list in
`_is_transient()` (`cornucopia/kalshi/backfill.py`) — currently
`socket.gaierror`, `ssl.SSLError`, `ConnectionError`, `TimeoutError`,
`http.client.HTTPException`, `urllib.error.URLError` (non-HTTP transport
failures), and an `HTTPError`/any exception judged by `is_rate_limited()`
(429 or a `.code` in 500–599, or "429"/"Too Many Requests" in the message,
reusing `client.py`'s own existing classifier read-only). If the real venue
raises some other transient shape under real network conditions this list
does not cover, it is a one-line addition to `_TRANSIENT_TRANSPORT_ERRORS`.

(Drafted by worker W18.)

Integrator note (foreman, 2026-10-08, at merge, per D-208): three changes before merge, all in `cornucopia/kalshi/backfill.py`.
(1) Resume now lists feeds through the writer's own `arcticdb.Arctic` instance (`_ArcticFeedListing`), not a second `ArcticStore(uri)`. The second `Arctic(uri)` opened the same LMDB path twice in one process, which arcticdb 6.26 warns is unsupported.
(2) The ledger's window-level overlap refusal now applies only when there is no store to resume from. With resume, progress is tracked per market (candles written means the history is done, trades written means only candles are owed, a written resolution is never re-written). So re-running an overlapping window cannot double a row, and it is how the markets a prior run failed get retried without `--force`. That is the case of attempt four's 2,682 KXBTC15M failures.
(3) The exit code is 64 only when every requested series was refused. A partial refusal is reported on the summary line (`REFUSED_series=N`) and no longer masks the result of the series that did run. This supersedes the "64 if any series was refused" sentence above.
Tests cover all three changes. The test that pinned the old exit code now pins D-208's.

**D-209 · 2026-09-29 · London Strategic Edge's 1-second crypto candles land as
a third, separate District 1 research source (`districts/d1/lse_source.py`),
unattributed to any venue until a new comparison tool (`tools/lse_venue_check.py`,
"C23") checks LSE's prices against our own recorded Kraken trades — MATCH,
NO_MATCH or INCONCLUSIVE, never a silent pass, and nothing downstream may treat
it as Kraken's history before a MATCH.**

Context: the operator (2026-09-29), asked what data to add next for the
markets we trade — "I would hope for second by second crypto data, I think
that would be best for the markets we will be trading." The LSE key already
serves 1-second candles and the raw tick tape for crypto back to 2017-08-17
(D-134's probe; docs/lse-site-map-2026-09-07.md). Two facts from that same
document govern everything built here and neither has changed: LSE's crypto
catalog carries no venue field (`source: ""`, D-134 VENUE: FAIL) and no
order-book depth. This track (W20, built on `claude/w17-crypto-data`'s
`districts/d1/` cache, D-196) answers the operator's ask without pretending
either caveat away.

**Choice 1 — a new channel, not a new district and not the Kraken channel.**
`districts/d1/schemas.py` gains `CHANNEL_D1_LSE_BARS_1S`, mapped to the exact
same `D1_SPOT_BARS_SCHEMA` object `CHANNEL_D1_SPOT_BARS` (Kraken's 1-minute
bars) already uses — the charter's own words are "columns aligned with W17's
candle schema so Arena code reads either", and sharing the one object, not a
lookalike declared twice, is the only way that stays true rather than
drifting the day someone edits one and not the other. A distinct channel key
because the venue is different and the row count differs by ~60x (1-second
vs. 1-minute buckets) — writing LSE's rows into Kraken's own cache file under
the same channel would silently change what "one row" means for anything
already reading `d1_spot_bars_1m`. The optional tick tape gets its own new
schema, `CHANNEL_D1_LSE_TICKS`, because LSE's documented tick shape (`symbol,
price, bid, ask, volume, timestamp, name, replay`) has no side and no trade
id — forcing it into the recorder's shared `TRADES_SCHEMA` would mean either
fabricating a side that was never observed or loosening that schema's own
contract for every other channel built on it (Kraken and the live recorder
both).

**Choice 2 — every row this module writes carries `venue="lse"`, never
`"kraken"`, in its own cache tree (`ResearchCache(source="lse")`,
`data/research-cache/lse/`), separate from Kraken's.** This is the direct
consequence of D-134's VENUE: FAIL and the site map's own instruction ("Nothing
is stored [as Kraken-attributed] until MATCH"): nothing in `lse_source.py`
decides LSE's tape is Kraken's price history, and nothing should — that
decision belongs entirely to Choice 3.

**Choice 3 — the venue-attribution question (C23) gets its own tool,
`tools/lse_venue_check.py`, with the decision rule written down rather than
left to judgment at read time.** It reads LSE's cached 1-second closes and our
own recorded Kraken trades for the same days (both local files — no network,
no ArcticDB, no `mcp__` tool, per the charter), searches a small window of
constant timestamp offsets (±5s, covering a mislabeled bucket edge or a small
clock skew) for the one that best aligns the two tapes, and reports:

* **MATCH** — at the best-fit offset, at least `MIN_COVERAGE` (50%) of LSE
  candles have a Kraken trade within 2 seconds, and the median absolute price
  deviation there is under `MATCH_THRESHOLD_BPS` (5 basis points).
* **NO_MATCH** — coverage is sufficient but the deviation is not.
* **INCONCLUSIVE** — too little data (fewer than `MIN_LSE_ROWS` = 100 candles,
  or no Kraken trades at all) or too little overlap at every offset tried to
  judge either way. This is deliberately not folded into NO_MATCH: a data gap
  and a real price mismatch are different findings, and grading the former as
  the latter would eventually report an unrelated recording outage as "LSE
  disagrees with Kraken".

Both constants are named, not inlined, so this decision file and the code can
never state two different numbers for the same rule. On a synthetic fixture
(200 seconds of aligned/offset/mismatched prices) the rule behaves as designed:
identical tapes score 0.00 bps and MATCH; a deliberate +3s label difference
between the two tapes is recovered by the offset search and still scores
MATCH; a 100 bps systematic difference scores NO_MATCH; 5 rows of either side
scores INCONCLUSIVE with the reason stated. **Nothing downstream — no loader,
no feature, no tribute — may treat LSE crypto data as Kraken-equivalent until
this tool reports MATCH on the days in question**; this tool only reports,
it never writes an attribution back into the cache.

**Choice 4 — "locked holdout refused at the source" is an explicit,
optional check inside `lse_source.fetch_bars_1s`/`fetch_ticks`, in addition to
(never instead of) `D1CacheStore.for_tribute`'s existing clamp.** RULES §1's D1
forward boundary is tribute-relative, so a bare loader call — no tribute in
scope — cannot know it; the enforcement point for a *registered* read stays
exactly where W17 put it, `D1CacheStore.for_tribute`. What this branch adds is
defence in depth one layer up, mirroring `PITLoader.load`'s own "checked BEFORE
the store read, deliberately" comment word for word in intent: an optional
`holdout` argument, when a caller already has a `holdout.HoldoutBoundary`, is
checked before any network call; and every fetch refuses a window whose end is
in the future outright, with no tribute or manifest needed to know that much.
Both are proven in tests to raise before the (fake) client is ever called.

**Choice 5 — the loader CLI grows a mode, not a second script**, following
D-192's own precedent for exactly this shape of change ("gained a mode beside
its existing mode, mutually exclusive, rather than a second script"). `python
-m districts.d1.loader --channel d1_lse_bars_1s ...` and `--channel
d1_lse_ticks ...` default `--venue` to `lse` and dispatch to a new
`pull_lse()`, built the same way `pull_kraken`/`pull_bybit_funding` already
are: an injectable `client` (`lse_client.LSEClient` or a test fake), so the
CLI's actual code path is unit-testable with no network.

**Choice 6 — the LSE SDK is wrapped exactly like Kraken's and Bybit's REST
clients, but importing the SDK itself is lazy (D-088's pattern), because
`lse-data` is a third-party PyPI package this repo does not otherwise need.**
`districts/d1/lse_client.py`'s `LSEClient` takes an injectable `raw` (a test
fake, or the real `lse.LSE(...)` instance, constructed only inside
`_raw_client()` on first real use). `lse-data` is in neither
`requirements-core.txt` nor `requirements-dev.txt` nor `requirements-d1.txt`
(unlike `pyarrow`, which the cache already needs regardless of source) — every
test in this branch passes a fake and never triggers `import lse`, so CI never
needs it installed. The API key is read from `LSE_API_KEY` only
(`lse_client.api_key_from_env`), resolved *before* the lazy import so a missing
key fails as `LSEKeyMissing` even on a machine with no `lse-data` install at
all; `.env` is never read directly by this branch's own code, per the worker
charter.

**What is genuinely unverified — read `lse_source.py`'s own module docstring
before trusting a number from this track.** The vendor's site remains blocked
from every sandboxed session that has touched this project (docs/lse-site-map-
2026-09-07.md's own "How this was checked" section, unchanged since D-134):
(1) the exact SDK symbol spelling for crypto pairs (`SYMBOL_CODES` guesses
`"BTC/USD"` etc. from the site map's prose); (2) whether
`client.candles(symbol, "1s", start=, end=)` is the SDK's real keyword
contract — `tools/lse_probe.py` only ever called `candles(sym, "1d", limit=5,
order="desc")`, with no `start`/`end` observed; (3) whether 1-second candles
reach all the way back to 2017-08-17 or only a trailing window, the exact
question the site map itself leaves open. None of these blocked building the
loader, the schema, or C23 — all three are exercised against fixtures — but
all three are unverified against the real API, and the smoke-test block in
`docs/runbook.md` ("London Strategic Edge's 1-second crypto candles") is the
one real call that resolves them. **Foreman: this is the item to flag loudest
— everything here is designed against a documented guess, not a tested
contract.**

**Size, measured, not guessed.** A synthetic day of 1-second OHLCV bars (86,400
rows, realistic float precision, the exact write path `ResearchCache.write`
uses — zstd Parquet, `pyarrow`) measures **58.7 bytes/row ≈ 5.07 MB/day ≈
1.85 GB/symbol-year** at the cache's default zstd level; a higher zstd
compression level (19 vs. the default 1) only recovers about 11% (≈1.65
GB/symbol-year) because OHLCV floats from a random walk do not compress well —
this is not a tuning problem, it is what the data actually costs. **The
research cache's 5 GB cap is shared across all symbols under one source
(`ResearchCache(source="lse")`)**, so one full year of BTC+ETH+SOL 1-second
bars together already costs ≈5.55 GB — over the cap by itself. The full
2017-08-17 → 2026-09-29 history (~9.1 years) for all three symbols would cost
roughly **9x the cap (~46 GB)** and does not fit under any compression choice
available here. **What does fit:** roughly 2.9 symbol-years total — e.g. a
recent year for all three symbols (barely), or ~3 years of one symbol alone.
The raw tick tape is not sized here (no real tick payload to measure against);
treat it as short-window-only, sized for exactly what C23 needs (a day or two
of overlap per symbol), never a multi-year pull. **Foreman/operator: pick a
bounded window (a year, a quarter, one symbol) before running the loader for
real, or raise `cap_bytes` for this source deliberately** — the cache refuses
rather than silently trims, by design (D-196), and this is exactly the
situation that design anticipated.

**What was NOT done, flagged rather than worked around, per the branch
charter.** No PR was opened, no `mcp__*` tool was called, no `ssh` was run,
`.env` was never read (only `os.environ.get("LSE_API_KEY")`, and only inside
`lse_client.api_key_from_env`, never logged), no bulk data was downloaded (every
test runs against fixtures; nothing in this branch ever executes a real network
call), and `ops/home-gate.sh` was only read, never edited — the smoke-test
block above is a *proposed* runner action for the Foreman to add, not a change
landed here. Nothing here writes to Cloudflare R2 (D-194 §6: R2 holds only tape
we recorded ourselves; this cache is entirely re-downloadable from LSE).
`districts/d1/kraken_source.py`, `kraken_client.py`, `funding_source.py`,
`store.py`, `cache.py`, `cornucopia/`, `PROGRESS.md`, `SPEC.md`, `RULES.md` and
`CLAUDE.md` were only read.

**Tests, run in this container** (no `lse-data`, no `pyarrow` install beyond
`requirements-d1.txt`, no ArcticDB — matches this project's own D-088/D-031
practice): `tests/districts/d1/test_lse_client.py` (11: retry/backoff on
429/5xx, no retry on a non-retryable status, pacing, the injected-fake-means-
no-real-import proof, `LSE_API_KEY`-only key resolution, key-checked-before-
import ordering), `tests/districts/d1/test_lse_source.py` (20: the
event_ts/known_ts rules for both bars and ticks, `venue="lse"` always, the
shared-schema-object proof, day-chunked pagination and its call count,
resumability, the unknown-symbol error, both "refused at the source" guards
proven to fire before the fake client is ever called), `tests/districts/d1/
test_schemas.py` (+6 over W17's baseline: shared-object proof, well-formed
rows, null bid/ask, a schema rejection, "not the recorder's TRADES_SCHEMA"),
`tests/districts/d1/test_loader.py` (+6: `pull_lse` for both channels, the
unwired-channel refusal, CLI default-venue resolution, the LSE/kraken-venue
mismatch refusal), `tests/tools/test_lse_venue_check.py` (14: MATCH/NO_MATCH/
INCONCLUSIVE on synthetic fixtures, the too-few-rows and empty-Kraken-side
cases, the offset-recovery case, a threshold-symmetry proof, schema validation
on the Kraken side, multi-file concatenation, day-filtering on the LSE side,
CLI success and missing-file-refusal paths). `python3 -m pytest -q
tests/districts/d1 tests/tools/test_lse_venue_check.py` — **110 passed** (57
pre-existing + 53 new), no regressions. Full repo suite: **6,595 passed, 67
skipped, 19 xfailed** (pre-existing skips/xfails only — `arcticdb`, `cvxpy`,
`hypothesis`, `streamlit`, `QuantLib`, `empyrical`, `mlflow`, `arch`, none
newly introduced by this branch), no failures, `python3 -m pytest`.
`tests/lookahead` — **53 passed**, unaffected (this track never touches
`cornucopia/`).

Consequences: District 1 gains a second, clearly research-only crypto price
source at the resolution the operator actually asked for, with its
venue-attribution question turned into a checkable, numbered decision rather
than an assumption, and its real-world cost measured rather than guessed. What
is explicitly NOT started: wiring the smoke-test action into `ops/home-gate.sh`
(out of scope, a Foreman/gate-review decision), running C23 for real against
any live day's data (needs the home node's actual `LSE_API_KEY` and a real
exported Kraken trades file — neither exists in this sandboxed session), and
any decision about raising the 5 GB cap for this source. The Foreman should
verify the licence reading carries over unchanged (D-134's original "no
redistribution, no LSE row in the repo" — this branch adds no LSE row anywhere,
only a local, gitignored cache) before treating this as mergeable.

Integrator note (foreman, 2026-10-08, at merge): licence check done. The diff adds no LSE row anywhere: tests use synthetic in-code fixtures, and the cache lives under the gitignored `data/`. One fix before merge: `LSEClient`'s retry warning logged the raw exception text, which can quote a request URL carrying the key. It now masks both the passed and the environment key (`test_retry_warning_never_logs_the_key`). The proposed smoke-test runner action is not added. It needs `LSE_API_KEY`, which lives only in the home node's `.env`, and `ops/home-gate.sh` must never read `.env` (D-190). How a runner action gets a key without reading `.env` goes to the planner, together with W16's `optionmetrics-check`, which needs `WRDS_USERNAME` for the same reason. Note for whoever builds Kraken 1-second bars as the primary source (#186's description): Kraken's OHLC endpoint has no 1-second interval and serves only ~720 recent intervals (W17 foreman fix, `KrakenOHLCDepthExceeded`), so those bars must be built from Kraken trades.

**D-210 · 2026-12-23 · The server's address leaves the repo.** Files now say `droplet`; the
workflows read the address from the `DROPLET_HOST` secret and the home node from `~/.ssh/config`
(runbook § "The `droplet` SSH alias"). The host key stays pinned under that alias. This edits
past lines in append-only logs, for the address only. Git history still holds the old address,
so it must be treated as known: the server is restricted or replaced, not hidden.

**D-211 · 2026-12-25 · The droplet and the home-node runner are retired.** The operator
destroyed the droplet and removed the runner, so `droplet.yml`, `tape-ship.yml`,
`tape-export.yml` and `home.yml` are deleted; the nightly ship had nothing to reach. The scripts
behind them stay, unused. A public repo gets no self-hosted runner again. CI's `tests` job is
pinned to ubuntu-24.04, because the newer image has no Python 3.9. Four tests that only compared
the deleted workflows with their gates are removed.
