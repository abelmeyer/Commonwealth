---
title: "The Turning Point — where The Trading Games is, where it goes, and how"
date: 2026-08-09
type: roadmap
status: adopted
supersedes: none
decisions: [D-113, D-114, D-115, D-116]
---

# The Turning Point

*Written 2026-08-09, the day the build-out rounds closed. Dated edit 2026-09-06 (D-129): Lane B6 rewritten, C11–C15 added; Phase 0 acceptance MET 2026-09-01 (D-127). This is the standing
answer to "where are we and what happens next." PROGRESS.md tracks the live
state; this document explains the arc. When they disagree, PROGRESS.md is
current and this file needs a dated edit.*

## Plain-English summary

For five weeks this project has been **building a machine**. As of today the
machine is built: every organ named in SPEC.md exists as merged, tested code —
the recorder that captures markets, the Arena that replays strategies against
them honestly, the Gamemaker that judges results with multiple-testing
discipline, the gates that keep a bad idea (or a bad actor) away from capital,
and the paper that will eventually report whatever happened, good or bad.
Roughly a hundred pull requests, ~4,000 tests, and an adversarial red-team
audit that tried to break the safety promises and mostly could not.

What the machine has **never done is run end to end on its own real data**.
That is the turning point. The next phase is not "write more code" — it is
"turn the machine on, one deliberate step at a time, and let it produce the
thing it was built to produce: honest verdicts on trading strategies." Code
still gets written, but from now on code serves the run; the run no longer
waits on the code.

## Where we are (verifiable facts, not vibes)

**Built and merged.** Recorder + QC (restart-proof, storage-crisis resolved at
1% of original size, D-094); Arena engine + cost model; Gamemaker statistics
(DSR, PBO/CSCV, purged CV with embargo, plateau, shuffle audit retuned at
N_SHUFFLES=20, D-092); intake linter + registrar (mechanism floor enforced in
three layers); tribute funnel (structurally unable to graduate anything);
lifecycle + Warden + Cryochamber; village gate + kill switch (fail-closed on
every path, red-team confirmed); paper execution adapter; reconciliation
(halts on any mismatch, now including side/symbol, D-110); allocator (risk
parity, CVaR, drawdown ladder, hysteresis, pod optimizer with the cost model
as its turnover penalty, RULES §5 rotation); factors (Barra-lite, Ledoit-Wolf
verified against the 2004 paper); the Bench (shadow-trading with
evidence-vs-harness separation, D-098-compliant); Observatory + quarterly
memo; Chronicle; Mission Control; Bursar; Mentors/Prosecutor/Audits with a
real, env-gated Anthropic adapter behind them; Prefect flow definitions; the
paper skeleton whose results sections only the Chronicle can fill; and the
pre-registered slate as code, with **T-0002 (order-flow imbalance) linted and
ready to be the first tribute**.

**Proven where proof was possible.** The taker fill model reproduces 248 real
Kraken orders to floating-point noise on a coherent book (Track AY). The
safety machinery survived a dedicated red team (Track AW): you cannot get an
order past an engaged kill switch, cannot make the funnel emit "graduated,"
cannot register a mechanism-free tribute, cannot under-count a trial by
crashing, cannot hand the allocator a backtest.

**The honest-gaps register.** Ranked by how much they matter now:

1. **The recorded L2 book stream is depth-capped (top 3) without removal
   events**, so long reconstructions accumulate stale price levels. Effect,
   measured not guessed: the fill simulator is **+4.7 bps optimistic on
   BTC-USD, +4.4 on ETH-USD** as shipped (77–88% of orders filled better than
   reality). The model is exact; the book it is fed degrades. (Track AY;
   D-114.)
2. **Amendment 4's BTC/ETH spread parameters rest on 9-of-200 and 3-of-200
   surviving samples** — `costs/calibrate.py` silently drops crossed book
   states, and on BTC/ETH the corrupted reconstruction crosses 95–98% of the
   time. The adopted spread (0.0154 bps vs the 2.0 bps guess) is a ~130×
   cost reduction standing on nine unrepresentative samples. Anti-conservative
   direction. **RESOLVED 2026-08-11: operator approved the revert; RULES
   Amendment 5 / D-117 restored the conservative guesses on BTC/ETH (SOL's
   validated measurement stands).** The underlying recorder defect (item 1)
   is still open, so those costs remain somewhat optimistic until it lands.
3. ~~**The locked holdout is a convention, not a wall, at the loader layer**~~
   **CLOSED 2026-08-11 (D-120)**: `holdout/` crystallizes each tribute's exact
   dates at registration and `PITLoader.for_tribute` / `D2District.for_tribute`
   refuse a holdout window before the store is touched. Residual, stated
   honestly: the unclamped reader still exists for QC/ops, and hand-editing a
   registered manifest's snapshot is fraud rather than an API mistake.
4. **Two SPEC organs are still stubs**: the §10 grammar candidate sampler
   (Mentors can validate candidates, not generate them) and tribute-id
   minting. MiroFish runs on placeholder forecasts. Kronos deferred.
5. **Operational tail not yet installed**: Supabase migrations unapplied;
   deploy/ systemd units not installed; Slack alerts wired but the nightly QC
   loop not yet scheduled on the VPS.
6. **Coverage limits**: fixtures span ~54 min/symbol in bursts (the 50.6 h
   recorder gap, D-099); D1 is three Kraken spot symbols, which is below the
   factor model's own minimum universe (it correctly refuses to run); H1/H4–H7
   of the slate wait on funding/derivatives/second-venue/D2 data we do not
   record yet.

None of these is embarrassing; all of them are written down, most have tests
pinning them. That is what "statistically honest" was supposed to buy.

## Where it goes

The arc from here has four stations, each producing something the previous
one could not:

**Station 1 — the machine runs (this week).** The 72-hour zero-gap clock
completes ≈ **2026-08-12 04:55 UTC** (Phase 0 acceptance). The holdout guard
(H2) lands. T-0002 registers — crystallizing its holdout dates at entry, per
RULES §1 as actually implemented by then — and spends **trial #1** of the
sacred counter. The gauntlet runs on real D1 data and produces the project's
first verdict. Whatever it says, the Chronicle records it and the paper's §6/§7
begin to fill themselves.

**Station 2 — the slate gets judged (weeks 2–4).** The runnable hypotheses
(T-0002/H2, then H3 cascade-continuation) go through intake → gauntlet →
verdict at the pre-registered cadence. Survivors reach the Bench and start
shadow-trading through the real gate + paper adapter, producing the daily
hash-chained records the exit hooks read. Dead ideas go to the Graveyard with
their cause of death published. In parallel, the recorder's book-depth fix
lands and a clean recalibration replaces Amendment 4's contested BTC/ETH
numbers with measurements the AY harness can actually validate.

**Station 3 — paper capital (Phase 8, months 2–3).** The paper pod runs the
full loop daily and unattended: recorder → QC → strategies → gate →
paper fills → reconciliation → allocator proposal → human approval →
Bench records → Observatory memo. This is the dress rehearsal the RULES
demand, and it is where the remaining silent failure modes get found, because
now there is a clock and nobody is watching every tick.

**Station 4 — the decision (month 3+).** With bench/paper evidence in hand,
the operator decides whether any strategy earns small live capital (Phase 5's
carve-outs all still apply: human approval, trading-scoped keys, withdrawals
disabled, kill switch wired). Independently of that decision, the quarterly
memo and the paper get written from the Chronicle — **the paper is a
deliverable even if every tribute dies**, and RULES §7 was designed so a
kill-list-only paper is still publishable, honest work.

After Station 4 the ceiling rises rather than the project ending: more venues
and assets (which is what makes factors/optimizer/rotation earn their keep),
a derivatives district (unblocking H1/H4–H7), deeper book recording enabling
size-aware validation, the Mentor loop generating candidates against the
grammar under the trial counter, and the dynamic-vs-static result — whatever
it is — as a finding in its own right.

## How — the three lanes

Everything remaining sorts into three lanes by who can move it. The spine
below the lanes is the order that matters.

### Lane A — calendar-gated (nobody can accelerate these)
| # | Item | Gate |
|---|---|---|
| A1 | 72 h zero-gap clock → Phase 0 acceptance | ≈ 2026-08-12 04:55 UTC, verified by QC report |
| A2 | Bench/shadow evidence accumulation | starts at first bench entry; weeks of wall-clock |

### Lane B — operator-gated (one command block or one decision each)
| # | Item | What unblocks it |
|---|---|---|
| B1 | Apply Supabase migrations | operator runs the prepared block (runbook §migrations) |
| B2 | Install deploy/ systemd units on the VPS (recorder, nightly QC, flows) | operator runs the prepared blocks (runbook §deploy) |
| B3 | **Amendment 4 partial revert** | **DONE 2026-08-09** — operator approved; Amendment 5 in RULES.md, applied and pinned (D-117) |
| B4 | **Recorder book-depth fix**: subscribe deeper Kraken book and/or record level-removal events, then recalibrate and re-run the AY harness until BTC/ETH read VALIDATED | operator approves the recorder change window (touches the data clock; do it right after a QC-green day, never mid-clock) |
| B5 | T-0002 registration + first gauntlet run | A1 done AND C2 (holdout guard) merged AND operator says go |
| B6 | D-007 second-source data purchase | **Rewritten 2026-09-06 (D-129):** London Strategic Edge is a $0 candidate, so the gate is no longer the Ledger — it is the delisted-ticker check (C11). Operator supplies the free API key (PROGRESS blocked table); EODHD/Databento remain paid fallbacks |

### Lane C — integrator/worker buildable now (no operator dependency)
| # | Item | Status |
|---|---|---|
| C1 | H1 constructor guards (`Verdict`/`TributeRecord` refuse empty blockers) | **done in this commit** |
| C2 | H2: RULES §1 manifest holdout-date snapshot + raising loader clamp | **DONE 2026-08-11 (D-120)** — `holdout/` crystallizes at registration; `PITLoader.for_tribute` / `D2District.for_tribute` raise before the store is read. The last code gate before T-0002 is cleared |
| C3 | `costs/calibrate.py` reports dropped crossed-state counts loudly | **done with B3** (D-117): counts logged always, warning under 50% survival, non-adoptable per Amendment 5 |
| C4 | `paper/tests` → `tests/paper` so CI runs the 19 build tests | **done in this commit** |
| C5 | `requirements-allocator.txt` stale header comment | **done in this commit** |
| C6 | Public `PositionBook.portfolio` accessor; bench drops its private read | queued |
| C7 | Chronicle self-defense (status normalization, source-vs-rendered count reconciliation) + reader pagination | queued (dormant risk; before roster ~1000) |
| C8 | SPEC §10 grammar sampler + tribute-id minting + Observatory→RULES §5 label mapping (needs a small pre-registration entry) + Mission Control bench page + bench flow wiring | chartered as future worker rounds once the first verdict exists |
| C10 | **Visual layer — DECIDED 2026-08-10 (D-118)**: one web app ("the Capitol"), snapshot-exporter + zero-build static site; plan of record `docs/visual-layer.md`; Round 13 Track CA chartered and LIVE | operator launches the CA worker session |
| C9 | MiroFish real forecast wiring; Kronos | deferred, unchanged |
| C11 | **LSE probe** (dated edit 2026-09-06, D-129): `tools/lse_probe.py` against the free key — delisted tickers (LEH, WCOM, ENRNQ, GMGMQ, a 2023 SPAC) with full history; crypto tick venue field; `/vault/usage` allowance; macro release timestamps. PASS → D2 loader track. FAIL → D-007 EODHD path stands | **DONE 2026-09-06 (D-134): DELISTED FAIL, VENUE FAIL, CALENDAR PASS, PIT PASS, MACRO FAIL** — D2 stays on D-007; LSE kept for the calendar + fundamentals cross-check |
| C12 | **Kalshi maker fee in the cost model** (D-130): `costs.fees` charges makers ~25% of the taker formula on every market until per-market data says otherwise — strictly more conservative (RULES §3 permits) | queued; small, reviewed PR |
| C13 | **skfolio** enters `requirements-allocator.txt` for Phase 7 estimators/variants + the MV-vs-CVaR counterfactual; pod optimizer untouched (D-129) | queued for Phase 7 open |
| C14 | **Steward mandate** — `docs/steward-mandate.md` WRITTEN 2026-09-06 (D-129/D-131), binding on any Hermes deployment; Slack digest first, then the **Quantbot** chat page in the Capitol (operator direction; Round 14 Track CB in `docs/parallel-tracks.md`), Mentor host at Phase 6 | mandate done; CB chartered — operator launches the worker or the integrator builds it |
| C15 | **H11 / H12 manifests** drafted per RULES Amendment 6 (blackout widths, quote parameters, cryo predicates pre-committed), linted, registered only when their Station 2 slot arrives (D-130) | queued; after T-0002's verdict |
| C16 | **healthchecks.io dead-man's switch** (D-133): recorder + Kalshi poller + nightly QC + disk-headroom cron each ping a check; silence alerts. Runbook blocks; operator creates the free account (20 checks) | queued; precondition for calling the recorder "running" again |
| C17 | **CryptoHFTData trial** (D-133): one-week overlap download vs our own Kraken tape (books + trades), diffed through the store; scores the free vendor for the data-strategy decision; backfill candidate for 08-16→08-24 | queued; half-day worker track |
| C18 | **Kraken official free CSVs loader** (D-133): trade history + OHLCVT → ArcticDB through the store (`known_ts = event_ts + ε`, convention recorded in DECISIONS at landing); Phase 7 regime backfill + σ/volume cross-checks | queued; half-day |
| C19 | **LiteLLM cheap-tier seam** (D-133): implements the `audits/` live-client interface + hard monthly budget + Ledger spend hook; closes Track BD's unticked box | queued; half-day |
| C20 | **`arch` SPA/MCS counterfactual** (D-133): report-only harness printing White/Hansen family-wise tests beside DSR/PBO per sweep; never a gate (a binding use would need a RULES amendment) | queued; ~1 day |
| C21 | **Release-calendar loader** (D-134): LSE `economic_calendar` (UTC `datetime`, `event`, actual/consensus) → ArcticDB through the store, cross-checked against official BLS/BEA/FOMC schedules; feeds H12's pre-registered blackout windows and the Observatory's macro release-timestamp join | queued; half-day |
| C22 | **Standing DSR re-check** (D-137): a nightly job re-reads N for every ALIVE tribute's family + district and re-scores DSR; one that no longer clears 0.80 moves to the Cryochamber with a shadow/live-record revival predicate (RULES §2 is already a standing condition; this implements it). Testing page: "N at judgment · bar then · bar today · still clears" per tribute | queued; small; before any second verdict |
| C23 | **LSE crypto tape attribution + 1s regime backfill** (D-138): extend `tools/lse_probe.py` — BTC/USD 1s candles for one recorded day, print-matched against our Kraken trades (share of LSE prints with a Kraken trade within 1 s and 1 tick), plus one 1s call on 2018-01-02 (does 1s reach the whole tape?). MATCH → loader for 2017→ candles through the store, `known_ts = event_ts + 1 day`; NO MATCH → tape stays unattributed, C18 carries the backfill. Nothing stored until MATCH | queued; half-day; read-only |
| C24 | **Observatory cross-asset daily inputs from LSE** (D-138): US10Y/US2Y/DE10Y, EUR/USD, USD/JPY, gold, crude, S&P 500 / Nasdaq, the `volatility` category — daily bars through the store, `known_ts = event_ts + 1 day`; prices are known at event time, so no release join is needed (unlike the MACRO FAIL series) | queued; half-day; after C21's loader pattern |

### The spine (strict order of the next two weeks)

1. **Today**: this document + H1 + C4 + C5 merge; DECISIONS records the round.
2. **Before the clock completes**: C2 (holdout guard + date snapshot) merges —
   it is the last code between us and an honest first registration. C3
   alongside it if time allows.
3. **≈ Tue 04:55 UTC**: clock completes; operator confirms Phase 0 acceptance
   from the QC report (one glance, one command block).
4. **Then**: B1 + B2 (operator blocks, ~10 minutes), then B5 — T-0002
   registers and the first gauntlet runs. The trial counter goes to 1.
5. **Same week**: ~~B3 decision~~ (done 2026-08-09, D-117); B4 scheduled for the
   first QC-green day after acceptance.
6. **Ongoing**: Station 2 cadence — one tribute at a time, verdicts published,
   Bench filling, no new build rounds until the run surfaces what it needs.

## What could kill this, and the standing defense

- **Data continuity** (the recorder stops and nobody notices) → nightly QC +
  Slack alerts + the clock discipline; recording continuity outranks features,
  as it has all along.
- **Silent optimism** (backtests flattered by bad inputs) → now *measured*
  (AY), with the fix and recalibration sequenced above; the validation harness
  is permanent regression armor.
- **Trial-counter erosion** (quiet experiments that never register) → the
  red team documented the honest floor: the counter counts what registers;
  harness discipline plus the append-only DECISIONS record is the defense.
- **Operator bandwidth** → every operator action in this plan is a single
  prepared block; the parallel-run era is over and the queue is short.

## What this project is, after the turning point

A machine that takes trading hypotheses in one end and emits pre-registered,
multiplicity-adjusted, cost-honest, holdout-respecting verdicts out the other —
with a paper trail a referee could audit. The next 90 days are about letting
it do exactly that.
