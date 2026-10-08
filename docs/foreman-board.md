---
title: Foreman board — Round 20
updated: 2026-10-08T10:03Z
---

# Foreman board (Round 20): branch `claude/foreman-board`, never merged

All Round 20 worker sessions are **archived** (by the planner), so no idle session is billing. The foreman
owns the branches now and merges them serially. **The Round 20 merge queue is empty as of 07:20Z.** Each fold appends to the end of DECISIONS.md, so each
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
| W16 · options data | w16-options-data | #188 | **merged** `f74806d` | D-195 |
| W17 · crypto data | w17-crypto-data | #189 | **merged** `f6e1f5e` | D-196; foreman fixed two bugs (below) |
| W18 · kalshi-backfill-resume | w18-kalshi-backfill-resume | #191 | **merged** `04249f8` | D-200 + D-208; foreman fixed a py3.9-only test collection error (`0313157`) |
| W20 · LSE 1-second crypto | w20-lse-1s-crypto | #186 | **merged** `7ad995d` | D-209; foreman masks the LSE key in a retry warning (`67a701d`) |
| Foreman · venues-check | foreman-venues-check | #190 | **merged** `40cde97` | read-only Kraken/Bybit/Deribit reachability; ran 07:38Z: Kraken OK, Deribit OK, **Bybit geo-blocked (403)** |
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

- 2026-10-08 home `pull` (run 37738447059): dispatched 06:35Z, ran 06:59Z after the runner came back. **OK**: the home node is now at `40cde97`.
- 2026-10-08 home `venues-check` (run 37742721826): ran 07:38Z.
  - Kraken time and OHLC: OK (HTTP 200, about 300 ms).
  - Deribit time: OK.
  - **Bybit time and funding: FAIL, HTTP 403.** The message: "The Amazon CloudFront distribution is configured to block access from your country".
  - Bybit blocks the US home node, the same way Binance did (D-032). W17's funding-rate source cannot run from here.
- 2026-10-08 home `pull` (run 37746863948): dispatched 08:00Z, ran 08:37Z. **OK**: the home node is now at `7ad995d`, current main.
- The tape export waits for the R2 secrets.

## NEEDS PLANNER

- **T-0008 grid (D-203 note):** the ±50% grid has 27 cells, of which only 9 are valid prices. Registering it as-is
  spends 27 trials on 9 configurations, and the `settled_positions_below: 500` kill criterion is reported but not
  enforced. This waits for T-0008's registration, which is the operator's step.
- **R2 secrets** are still missing, so the tape export stays blocked (planner/operator).
- **W17/W20 follow-up:** Kraken 1-minute history older than about 12 hours needs a trades-to-bars builder or
  the OHLCVT archive loader. Neither is chartered yet.
- **Runner actions that need a key from `.env`:** W16's `optionmetrics-check` (needs `WRDS_USERNAME`) and W20's LSE one-day smoke test (needs `LSE_API_KEY`). `ops/home-gate.sh` must never read `.env` (D-190, enforced by a test). How the runner gets these is the planner's call.
- **Funding-rate source for H1 (D-196 choice 2 falls through):** Bybit is geo-blocked from the home node (403, 2026-10-08), and Binance already was (D-032). W17's `funding_source.py` cannot pull from here. A candidate the planner could weigh: Deribit is reachable and publishes perpetual funding history. It is not built or chosen; it is research-only either way.
