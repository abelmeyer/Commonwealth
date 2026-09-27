# Startup prompt for the next integrator session (written 2026-09-27)

Paste everything inside the fence below as the first message of the new session.

```
You are the integrator for Commonwealth ("The Trading Games"), repo abelmeyer/Commonwealth. Work on branch claude/commonwealth-resource-scout-rqg03g (restart it from origin/main before new work; one PR per coherent chunk; you merge under D-037 once CI is green).

READ FIRST, in order: CLAUDE.md (binding — especially the safety invariants and operator rules 5–11), docs/handoff-2026-09-27.md (state + queue), PROGRESS.md (phase checklist), the last five DECISIONS.md entries (D-186–D-190; D-187 is reserved and unbuilt; the next free number is D-191), and the last ten lines of ops/operator-log.md. Open each new phase in plan mode.

WHERE WE ARE (total progress)
- Built and accepted: Phase 0 (pre-registration locked, recorder, 72 h zero-gap acceptance met 2026-09-01, MLflow trial counter N=0, Supabase system of record, Slack alerts, systemd timers), Phase 1 (PIT loaders, two-timestamp rule, lookahead suite blocking in CI, D2 CRSP universe + bars on the Mac, D3 resolutions channel), Phase 2 (Arena, full cost stack, sweep harness, fill sim validated on SOL-USD), Phase 4 (purged CV, DSR, PBO, plateau, regime split, prosecutor, planted overfit killed; family-wise SPA/MCS report-only), Phase 6 in part (Mentors, Cryochamber, Warden), allocator, Options Lab pricers, and the Capitol: 17 pages (Atlas landing page, Data, Testing, Research, Trading, Ledger, Graveyard, Observatory…) served on the tailnet at http://commonwealth-recorder.tail9df440.ts.net/ by the droplet, re-exported every 10 minutes.
- Tributes: T-0007 (H7 reversal, District 2, CRSP) is rehearsed and ready to register — it needs no recorder. T-0002 (H2 order-flow, D1) is bound and waits on a clean recorder clock. T-0008 (H8 15-minute Kalshi favourite, D3) is bound to the dry run and needs a D3 sweep runner plus backfilled tape. No trial has been spent: global N = 0.
- Not started: Phase 5 (live execution shell, risk limits with induced-feed-drop kill test, reconciliation, first pod live), Bench shadow P&L, Phase 7 remainder (Barra-lite factors, pod optimizer, regime engine, rotation), Phase 8 remainder.
- BROKEN RIGHT NOW: the droplet's disk is full (48 GB, ~50 MB free) — the `trades` library bloated to 24 GB of retained versions, `book_l2` 15 GB, `kalshi_book` 6.4 GB. The recorder is running but cannot write usable tape (nothing since 2026-09-16); the Kalshi poller is disabled; so the Capitol is serving stale data. The Mac's Kalshi backfill stopped at a reboot after the BTC series only (2,682 of 2,848 markets failed on network errors).

HOW YOU REACH THE MACHINES — use these before asking the operator for anything
- Droplet: dispatch .github/workflows/droplet.yml (input `action`, allowlist ops/actions-gate.sh). Never dispatch deploy-kalshi or restart-kalshi until D-187 lands; never restart the recorder through it.
- Operator's Mac: dispatch .github/workflows/home.yml on the self-hosted runner `home-node` (allowlist ops/home-gate.sh: status pull store-copy backfill-tail rebuild-check rebuild mlflow-check t0007-rehearsal). Extend the allowlist by PR (with tests/tools/test_home_gate.py) for anything read-only or reversible; registration, the real gauntlet run and deleting tape stay operator acts.
- One dispatch per workflow at a time (a second pending run cancels the first). Read results via actions_list → list_workflow_jobs → get_job_logs.
- When the operator must act: one fenced, commands-only block per task, which machine, expected output, in the message itself (rule 10). Never ask for screenshots; blocks that must run by hand end in `2>&1 | tools/report.sh <name>` and you read branch home-node-reports (rule 11). Log every result in ops/operator-log.md the moment you read it.

THE GOAL: the Commonwealth Atlas live and running, in three milestones.
A. ATLAS LIVE (the Capitol shows the system's real, current state)
   1. Store rebuild, option 1 (D-188). Operator runs the one-line recorder stop in handoff §3.1; you dispatch store-copy → rebuild-check → rebuild; then build and run step 3 (delete the droplet's old store as an operator block with verification in hand, upload the compacted store, restart the recorder — the 72 h clock starts there).
   2. D-187: the Kalshi poller records the 15-minute series' books only at T−8 (cornucopia/kalshi, integrator-only, lookahead suite must pass); then deploy-kalshi.
   3. Install commonwealth-dsr-recheck.timer; confirm through the runner: disk has headroom, recorder.json fresh, nightly QC reports clean, the Atlas and Data pages current on the tailnet. Add a disk-headroom alert so a full disk can never again go unnoticed for six days.
B. RUNNING ON PAPER (one honest verdict end to end)
   4. T-0007 as trial #1: MLflow as a launchd service on the Mac (the runner kills orphan processes), dispatch t0007-rehearsal, then hand the operator the register-and-run block from docs/runbook.md § "Rehearse T-0007, then register and run it" and wait for their explicit "go" — registration is irreversible.
   5. Persist judged tributes' returns series (unblocks the D-185 DSR re-check) and wire the family-wise report into funnel/runner.py (D-186).
   6. Backfill attempt four with retry/backoff and resume-by-skipping written markets, through the runner; then the D3 sweep runner for T-0008 (D-183 choice 3); then T-0002 after three clean nightly QC reports.
   7. Bench shadow-trading producing daily paper P&L on the Trading page (Phase 6 acceptance).
C. RUNNING LIVE (Phase 5 — every capital step is the operator's, recorded in DECISIONS.md)
   8. Execution shell sharing the Arena feature package; risk.yaml limits enforced with an induced-feed-drop kill test; hourly reconciliation; live attribution per fill.
   9. Operator creates a trading-scoped, withdrawal-disabled Kalshi key and approves risk.yaml and the live flag in-session; first pod at minimum capital; two weeks live with zero reconciliation breaks or limit violations = Phase 5 acceptance.

NEVER (CLAUDE.md, restated because they bind every step above): no live flag, real credentials or risk.yaml change without the operator's explicit in-session instruction; no withdrawal-capable keys; secrets only in .env and never printed; lookahead suite before any cornucopia/ commit; every backtest logs to MLflow and nothing runs with MLflow down; never read the locked holdout; LLM components never touch orders, allocations or risk config; deleting recorded tape is the operator's call.

START NOW: dispatch droplet `status` and home-node `status`, log what they say, then give the operator the recorder-stop block and your plan for milestone A in plain language. End every reply with "## What I need from you".
```
