---
title: Objectives, ranked — what most advances Commonwealth (2026-09-27)
date: 2026-09-27
author: worker W18 (Round 20)
status: proposal
related: [D-183, D-185, D-186, D-187, D-190, D-191, D-194, SPEC-18]
---

# Objectives, ranked (2026-09-27)

*Written by worker W18 for the operator and the Foreman. Plain language first; the file and
decision references are there so each line can be checked.*

## The short version

The project has three finish lines (`docs/next-session-prompt.md`):

* **A — Atlas live.** The dashboard (the "Capitol") shows the system's real, current state.
  Today it cannot: the droplet's disk filled, the recorder stopped writing usable data on
  2026-09-16, and Round 20 (W12–W17) is rebuilding how data is stored. That work is in flight
  and owned by other workers; this list only tracks what sits *around* it.
* **B — Running on paper.** One real strategy goes through the whole honest pipeline and gets a
  verdict. The closest candidate is **T-0007** (a stock "short-term reversal" strategy on CRSP
  data that is already on the Mac). It needs no recorder. What stands between it and a verdict is
  small: MLflow (the trial counter) running as a service on the Mac, one rehearsal, and the
  operator's "go".
* **C — Running live.** Real money at minimum size. This is Phase 5 and is main-thread plus
  operator work by rule (CLAUDE.md): risk limits, the execution shell and reconciliation are
  never delegated to a worker.

The single most useful thing right now is to **get trial #1 (T-0007) done**, because every
later milestone reuses the path it proves. Several of the items below exist to make that first
verdict *complete* the moment it lands (its returns kept for the nightly re-check, the
family-wise report filed with it, the Testing page showing it).

## Ranked list

"Who" means: **W** a worker may build it; **O** only the operator can do it (their machine,
their accounts, an irreversible act); **M** main thread only (risk, execution, Gamemaker math,
`cornucopia/` recorder logic — CLAUDE.md).

| # | Objective (plain English) | Why it matters | Size | Depends on | Who | W18 status |
|---|---|---|---|---|---|---|
| 1 | **MLflow runs as a service on the Mac.** MLflow is the "trial counter" — the notebook that records every strategy variant ever tried, so the statistics can charge for luck. It is not running, and the GitHub runner on the Mac kills anything a job leaves behind, so it has to be a macOS login service (launchd). | Nothing may be tested with MLflow down (CLAUDE.md). Trial #1 cannot happen without it. | S | — | W builds the plist + runbook; **O** installs it (one block) | **Built** — `claude/w18-mlflow-launchd` (D-201); operator installs with the runbook block |
| 2 | **Trial #1: T-0007.** Rehearse (`t0007-rehearsal` gate action), then the operator registers and runs it. Registration is irreversible and spends a trial. | First honest verdict end to end = milestone B. | S (for us) | #1 | Foreman dispatches the rehearsal; **O** says "go" and runs the register-and-run block | Not started (needs #1) |
| 3 | **Keep each judged strategy's daily returns.** The nightly re-check (D-185) asks "does this strategy still clear the luck-adjusted bar now that more strategies have been tried?" It cannot answer because the returns series behind the verdict is thrown away after judgment. | RULES §2 makes the DSR bar a *standing* condition. Without this, the re-check reports "unreadable" forever and Phase 4's last item never ticks. | S | — | W | **Built** — D-198, merged via `claude/w18-familywise-on-dsr-returns` (with D-199) |
| 4 | **File the family-wise report with every verdict.** A second, independent "is the best of the sweep better than noise?" answer (White's Reality Check, Hansen's SPA, Model Confidence Set — D-186). It already exists as a tool but the pipeline never calls it. | Makes trial #1's record complete. It is **report-only**: it can never change a verdict. | S | — | W | **Built** — D-199, merged via `claude/w18-familywise-on-dsr-returns` (stacked on D-198; supersedes `w18-dsr-returns` and `w18-familywise-hook`) |
| 5 | **The Testing page shows the nightly DSR re-check.** The data file (`dsr.json`) exists, but no page draws it. | The operator can see whether a pass still holds without reading logs. | S | #3 to be meaningful | W | **Built** — `claude/w18-testing-dsr-row` (D-202: fills the Testing card's existing D-137 placeholder line rather than adding a second table) |
| 6 | **Kalshi history backfill, attempt four.** The Mac downloaded 15-minute crypto prediction-market history; 2,682 of 2,848 markets failed on network blips, and two of three series never started. The code now retries transient errors and resumes by skipping what is already written. | T-0008 (the District 3 strategy) needs this history. | S | — | W (code); Foreman adds a `backfill` gate action; the run goes through the home-node runner in `--days` chunks (6 h job limit) | **Built** — `claude/w18-kalshi-backfill-resume` (D-200). Resume is keyed per channel: the charter's literal "skip markets already in `kalshi_resolutions_hist`" would have skipped the 2,682 failed markets forever, because resolutions were written for all 2,848 first |
| 7 | **A sweep runner for District 3 (T-0008).** T-0008 buys the favourite in a 15-minute Kalshi market and holds to settlement. The general backtester cannot price a "hold to settlement" trade, so T-0008 needs its own small runner that registers every variant as a trial before running it (D-183 choice 3). | Makes the second tribute runnable. | M-size | #6 for real data | W, with a careful Foreman review (trial registration + holdout clamp are the risky parts) | **Built** — `claude/w18-d3-sweep-runner` (D-203). **Found:** T-0008's ±50% grid is 27 cells of which only 9 can exist (band axes leave 1–99) — decide before registering; and `plan()` never loaded resolutions without `--with-book` (fixed on that branch) |
| 8 | **Round 20 lands (other workers).** Recorder writes compact hourly files, history goes to R2, disk guards alert. | Milestone A. Also restarts the 72 h data clock T-0002 needs. | L | operator's R2 card, W12–W15 merges | W12–W17 + Foreman + **O** (delete old store) | In flight, not W18's |
| 9 | **Install the nightly DSR re-check timer on the droplet** (`deploy/commonwealth-dsr-recheck.*`). | Turns #3 into a standing loop. | S | #3, W14's `install-units` gate action | Foreman via runner | Not started |
| 10 | **T-0002** (District 1 order-flow strategy). | Second/third honest verdict. | S | three clean nightly QC reports after the recorder restart | **O** + Foreman | Waiting on #8 |
| 11 | **Bench shadow P&L on the Trading page.** The Bench paper-trades demoted strategies daily. The code (`bench/`, `flows/bench_flow.py`) exists; no page shows it. | Phase 6 acceptance line — but it cannot be *met* until a strategy has been live and demoted, so a page today would show an honest empty state. | S–M | a benched tribute (after Phase 5) for acceptance | W (page + snapshot) | Not started — lower value until there is data |
| 12 | **Phase 5 plan (main thread).** See the section below. | Milestone C. | L | a strategy that passed (B), the operator's key ceremony | **M** + **O** | Planned below, not built |

### Phase 5 — the plan (main-thread work; W18 did not implement any of it)

Plain English: before any real money moves, three things must exist and be proven —
something that sends orders exactly as the backtest imagined them, hard limits that stop it
automatically, and an hourly check that our records match the exchange's.

1. **Execution shell (M).** One adapter per venue behind `execution/protocol.py`, importing the
   *same* strategy package the Arena runs (SPEC: no reimplementation). Start with Kalshi
   (District 3; the account exists) rather than Nautilus/D1, because D3's hold-to-settlement
   shape has one order per market and no resting-order management. `execution/paper.py` is
   the template. Every order passes `village/gate.py` (mandate, limits, kill switch) first.
2. **Risk limits enforced (M + O).** `village/limits.py` reads a real `risk.yaml` (only
   `village/examples/risk.example.yaml` exists today — the real file is the operator's to
   approve in-session, recorded in DECISIONS.md). Acceptance test: induce a feed drop in a test
   harness and prove the staleness kill fires and no order leaves.
3. **Reconciliation (M).** `reconcile/` exists; wire `flows/reconcile_flow.py` to the live
   venue's fills/positions, hourly, alerting one-way; zero breaks for two weeks is the bar.
4. **Attribution per fill (W after M).** Live fills joined to the Arena's expected cost —
   the only legal source for re-calibrating the impact model (RULES §3).
5. **Key ceremony (O).** Trading-scoped, withdrawal-disabled Kalshi key into `.env` on the
   machine that trades; never into the repo, CI or Supabase.
6. **First pod at minimum capital (O).** The live flag and the capital figure are the
   operator's explicit in-session instruction, logged in DECISIONS.md. Then two weeks.

## Gaps found while scanning (none of these block the items above)

* **PROGRESS.md is stale.** Its "Last updated" line is 2026-09-12; the handoff (09-27) is the
  real state. Several checklist lines contradict merged work:
  * Phase 7 "Factor attribution on every judged tribute" is unticked, but D-177 (#152) built
    and wired it — it is *met in code*, pending the first judged tribute.
  * Phase 7 "Dynamic-vs-static counterfactual line" — D-178 (#153) built the Observatory page
    with it (the SPEC names "Mission Control"; the Capitol replaced it for this, D-141).
  * Phase 8 "Deribit vol surface fitting (daily refit)" is unticked, but D-175 (#151) built the
    refit and a timer (`deploy/commonwealth-volsurface.*`); it ticks when a daily fit is read back.
  * Phase 1 "Nightly QC report generating" — the droplet's newest report is 2026-09-16; the QC
    unit has fired for 11 days without writing one (operator-log 09-27). W14's missing-report
    alert covers the symptom; the cause is not yet written down anywhere.
  * The "Blocked" table still lists "Restart the 72h recording run" on the home node (2026-08)
    and "Quantbot — Round 14 Track CB" — both long superseded.
  → **Proposal:** the Foreman (not a worker; PROGRESS.md is the integrator's file) refreshes
  the header and these five lines at the Round 20 close.
* **`tools/family_wise_report.py`'s docstring** says the funnel hook has not landed. It becomes
  stale until `claude/w18-familywise-on-dsr-returns` merges — that branch updates it.
* **`flows/dsr_recheck_flow.py`'s docstring** says returns are persisted nowhere; stale when
  `claude/w18-familywise-on-dsr-returns` merges — that branch updates it.
* **Branch protection on `main` is not active** (private repo on the free plan, found
  2026-08-29). The CI gate is honour-system. Operator decision, held since August.
* **Phase 4 "LLM audit checklist" is unticked only for the live cheap-tier client seam.**
  T-0002's registration needs the operator's LLM-audit key. Small worker job once the operator
  picks the provider/key; tracked nowhere else as an objective.
* **Phase 6 "Mentor-authored tribute completes the full funnel"** and **"≥5 MiroFish forecasts"**
  have no owner and no date. Both are cheap *after* trial #1 proves the funnel; they need the
  operator (forecasts must be registered before real contracts resolve).
* **Phase 7 "Quarterly top-down memo #1"** — no template, no owner. Worker-sized once one
  quarter of verdicts exists.
* **D-183 choice 4 (a voided Kalshi market is a full refund)** is still an unverified assumption;
  it should be checked against Kalshi's published rules before T-0008 spends a trial.
* **A sample that could shrink silently:** T-0008's exact-bucket rule (D-183 choice 2) may drop
  many markets if the backfill has gaps. The D3 sweep runner (D-203) now *reports* settled,
  unresolved, void and no-fill counts per cell, but nothing in the funnel *enforces* the
  manifest's `settled_positions_below: 500` kill criterion (only `tools/kalshi_15m_calibration.py`
  mentions it). Whoever owns kill-criteria evaluation should wire it before T-0008 runs.
* **T-0008's sweep grid wastes trials.** The SPEC §8 step-6 ±50% grid perturbs `band_lo`
  (85 → 42/127) and `band_hi` (93 → 46/140); 18 of 27 cells are impossible prices and would be
  counted as failed trials. A methodological fix (clip to 1–99, or perturb centre/width) needs a
  DECISIONS entry before T-0008 is registered. Not changed by W18.

## Proposals for files other tracks own (written down, not touched)

* **Home-node gate action `mlflow-status`** (read-only: `launchctl print` + `check_mlflow.py`)
  and **`backfill <series> <days>`** (bounded, resumable, never `--force`). Both need an
  `ops/home-gate.sh` edit plus `tests/tools/test_home_gate.py` — the Foreman's file.
  Details in D-200 and D-201.
* **`deploy-kalshi` stays forbidden** until W14's D-187 merges (unchanged).
