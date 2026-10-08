---
title: Foreman board — Round 20
updated: 2026-10-08T06:10Z
---

# Foreman board (Round 20): branch `claude/foreman-board`, never merged

All Round 20 worker sessions are **archived** (by the planner), so no idle session is billing. The foreman
owns the branches now and merges them serially. Each fold appends to the end of DECISIONS.md, so each
branch is merged with main after the previous one lands, keeping main's block first.

Hosted GitHub Actions came back at about 2026-10-08 04:37Z after the billing fix. CI takes about 15 min per PR,
because pyarrow in core makes the tape and calibration tests run.

| Track | Branch | PR | State | Notes |
|---|---|---|---|---|
| Planner · D-206–D-208 | keen-gauss-qxi8pt | #184 | **merged** `1af6022` | decisions only |
| W18 · testing-dsr-row | w18-testing-dsr-row | #183 | **merged** `8f7006a` | D-202 |
| W19 · D-207 local returns | w19-d207-local-returns | #185 | **merged** `1300b8e` | D2 DSR returns stay on the home node |
| W13 · Parquet recording | w13-tape-format | #180 | **merged** `bb76836` | D-206 tolerance implemented |
| W18 · d3-sweep-runner | w18-d3-sweep-runner | #187 | **merged** `04737aa` | D-203 |
| W16 · options data | w16-options-data | #188 | CI running, head `b789b17` | D-195 folded |
| W17 · crypto data | w17-crypto-data | — | ready locally (`rv-w17`), next | D-196 folded; foreman fixed two bugs (below) |
| W18 · kalshi-backfill-resume | w18-kalshi-backfill-resume | — | ready locally (`rv-kalshi-backfill-resume`) | D-200 + D-208 fixes; folded |
| W20 · LSE 1-second crypto | w20-lse-1s-crypto | #186 | reviewed; merges after W17 | D-209; foreman masks the LSE key in a retry warning (`67a701d`, local) |
| Foreman · runner probes | — | — | after the queue | home-gate `venues-check` (Kraken/Bybit reachability) + W16's `optionmetrics-check` |
| Earlier | w12, w14, w15, objectives, mlflow-launchd, familywise | #175–#182 | **merged** | |

## Foreman fixes to W17, made at merge time

1. `ResearchCache.write` counted the new file twice against the 5 GB cap, because it measured the
   cache after writing the temp file into the same folder. That made the cap refuse writes that would fit.
   It now measures the cache first. Test: `test_cap_counts_the_new_file_once`.
2. Kraken's OHLC endpoint serves only about 720 recent bars, whatever `since` says. So "years of 1-minute bars"
   cannot be fetched that way, and the cache would have stepped its resume point over the gap for good.
   `fetch_bars` now refuses with `KrakenOHLCDepthExceeded` before writing anything. Older bars must come from
   trades or Kraken's archive files, which are not built yet.

## Runner results

(none dispatched yet. The tape export waits for the R2 secrets.)

## NEEDS PLANNER

- **T-0008 grid (D-203 note):** the ±50% grid has 27 cells, of which only 9 are valid prices. Registering it as-is
  spends 27 trials on 9 configurations, and the `settled_positions_below: 500` kill criterion is reported but not
  enforced. This waits for T-0008's registration, which is the operator's step.
- **R2 secrets** are still missing, so the tape export stays blocked (planner/operator).
- **W17/W20 follow-up:** Kraken 1-minute history older than about 12 hours needs a trades-to-bars builder or
  the OHLCVT archive loader. Neither is chartered yet.
