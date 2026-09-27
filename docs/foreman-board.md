---
title: Foreman board — Round 20
updated: 2026-09-27T19:20Z
---

# Foreman board (Round 20) — branch `claude/foreman-board`, never merged

| Session / track | Branch | PR | State | Disposition |
|---|---|---|---|---|
| W14 · D-187 + guards | claude/w14-d187-guards | #175 | merged `8acd620` (D-187 folded) | archived (by planner) |
| W15 · R2 guard | claude/w15-r2-budget | #176 | merged (planner) | archived |
| W12 · historical export | claude/w12-tape-export | — | reviewing: ported to BudgetedR2, suites running | archived; foreman owns the branch |
| W13 · Parquet recording | claude/w13-tape-format | — | reviewing: ported to BudgetedR2, suites running | archived; foreman owns the branch |
| W16 · options data | claude/w16-options-data | — | reviewing (agent) | archived |
| W17 · crypto data | claude/w17-crypto-data | — | reviewing (agent) | archived |
| W18 · objectives + 6 branches | claude/w18-* | — | reviewing (agent); `familywise-on-dsr-returns` supersedes `dsr-returns` + `familywise-hook` | archived |

All worker sessions are archived — nothing is billing idle.

## Runner results

(none yet)

## NEEDS PLANNER

- W12/W13 workflows now queue on concurrency group `r2` (D-194 §4 requires it), so they no longer
  share droplet.yml's `droplet` queue. The foreman will not dispatch droplet.yml `pull` while a
  tape-export / tape-ship run is live; the 01:15Z nightly tape-ship is the one to watch.
