---
title: Foreman board — Round 20
updated: 2026-09-29T22:02Z
---

# Foreman board (Round 20) — branch `claude/foreman-board`, never merged

All Round 20 worker sessions are **archived** (by the planner) — nothing bills idle. The foreman
owns the branches now and merges them in order.

| Track | Branch | PR | State | Notes |
|---|---|---|---|---|
| W14 · D-187 + guards | w14-d187-guards | #175 | **merged** `8acd620` | D-187 folded |
| W15 · R2 guard | w15-r2-budget | #176 | **merged** (planner) | D-194 |
| W12 · historical export | w12-tape-export | #178 | **merged** `69109d8` | ported to BudgetedR2; D-192 folded |
| W13 · Parquet recording | w13-tape-format | #180 | D-206 implemented (`2324b4a`), waiting on hosted CI | planner chose tolerance (D-206, PR #184) |
| W18 · objectives | w18-objectives | #179 | **merged** `11f9dc5` | docs only |
| W18 · mlflow-launchd | w18-mlflow-launchd | #181 | **merged** `6ad7741` | D-201; foreman added `pkill` of a manual MLflow before bootstrap |
| W18 · familywise-on-dsr-returns | w18-familywise-on-dsr-returns | #182 | **merged** `535fb51` | D-198 + D-199; supersedes `w18-dsr-returns`, `w18-familywise-hook` (not merged) |
| W18 · testing-dsr-row | w18-testing-dsr-row | #183 | **BLOCKED — hosted CI will not start** | D-202; labels fixed to "DSR then/today" |
| W18 · d3-sweep-runner | w18-d3-sweep-runner | — | reviewed ✅, queued | D-203 |
| W16 · options data | w16-options-data | — | reviewed ✅, queued | D-195; inbox snippet no longer reads raw `.env` |
| W17 · crypto data | w17-crypto-data | — | reviewed ✅, queued | D-196; no live smoke possible from the sandbox |
| W18 · kalshi-backfill-resume | w18-kalshi-backfill-resume | — | D-208 fix pushed; PR after the queue | one Arctic per URI; resume retries failed markets w/o --force; exit 64 only if nothing ran |

## Runner results

(none dispatched yet — the tape export waits for W12+W13 merged and the R2 secrets confirmed)

## NEEDS PLANNER

- **D-207 has no implementer named.** D2 `dsr_returns` → gitignored home-node file, stripped from Supabase, must land before T-0007's verdict. `funnel/`/`gamemaker/` work — planner to charter (or assign to the foreman).

00. **Hosted GitHub Actions stopped starting jobs at 2026-09-27 20:22Z; still failing 2026-09-29 22:02Z after the operator's billing fix. Self-hosted home runner OK (21:00Z run succeeded) → hosted-runner billing specifically.** Queue: #184 → #185 (W19 D-207) → #183 → #180 → d3-sweep → W16 → W17 → backfill → W17 venue probe. Every job of #183's CI failed ~2 s after
    start with no steps, no logs (404), empty annotation — twice (one re-run spent). #182 was green on
    hosted runners at 20:20Z. Most likely the private repo's Actions minutes / spending limit is
    exhausted (Settings → Billing → Actions) — the operator's to check. Until CI runs, nothing merges.
    Self-hosted home-node runner is unaffected; droplet.yml / tape-* run on hosted runners and are too.

0. **#180 (W13) blocked on RULES Amendment 4 reproducibility tests.** Adding pyarrow to
   `requirements-core.txt` makes CI run `tests/calibration/` for the first time; two byte-identical
   tests fail on CI's CPU (SOL-USD `sigma_daily` 0.05916955170080133 vs shipped …071 — FP reduction
   order; same numpy/pandas/pyarrow versions pass locally). Options on the PR comment: (a) tolerance
   + DECISIONS entry, (b) order-independent reduction + re-ship defaults, (c) pyarrow out of core,
   installed only for tape/lookahead CI. Planner's call; everything else in W13 is green.

1. **w18-kalshi-backfill-resume held (D-200), two blocking defects:** (a) `cornucopia/kalshi/backfill.py:514/520`
   opens the same LMDB store twice in one process (`ArcticWriter` then `ArcticStore→ArcticReader`,
   each `arcticdb.Arctic(uri)`); arcticdb 6.26 warns this is unsupported — build the resume reader
   from the writer's Arctic instance. (b) `:467` ledgers a window even when markets failed and `:366`
   refuses any overlapping window without `--force`, so the 2,682 failed KXBTC15M markets cannot be
   resumed without `--force` — contradicts D-200. Minor: exit 64 if any one series refused. This is
   `cornucopia/` (main-thread territory) and arguably moot once W13 retires ArcticDB — planner's call
   whether to fix, re-scope onto the tape, or drop.
2. **D-198 licence question:** CRSP-derived strategy returns would be stored in `verdicts.stats`
   (Supabase) — confirm against D-142 before T-0007 is judged. Not a merge blocker (no D2 verdict
   can run before then). Also `gamemaker/verdict.py:242` / `gauntlet.py:931` add a non-statistical
   field (`dsr_returns`) — Gamemaker plumbing, no math changed; flagging per CLAUDE.md.
3. **T-0008 grid (D-203 note):** the ±50% grid has 27 cells of which 9 are valid prices — registering
   as-is spends 27 trials for 9 configurations; `settled_positions_below: 500` kill criterion is not
   enforced anywhere. Decide before T-0008 is registered.
4. **Concurrency:** tape-export / tape-ship now queue on group `r2` (D-194 §4), not `droplet`. The
   foreman will not dispatch droplet `pull` while one runs; watch the 01:15Z nightly tape-ship.
5. **W17:** Bybit/Kraken reachability was never smoke-tested (sandbox blocked). A home-node or
   runner check is needed before relying on D1 funding data.
