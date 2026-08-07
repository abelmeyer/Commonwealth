---
title: What the systematic-trading ecosystem can do for us
date: 2026-08-07
status: living
related: [D-095, D-028, D-030, SPEC-6, SPEC-11, SPEC-14]
---

# What the systematic-trading ecosystem can do for us

Reviewed `wangzhe3224/awesome-systematic-trading` (2026-08-07) against this
project's actual open debts. This is a **use-it-as-a-reference** list, not a
dependency plan. SPEC §6 commits us to one shared feature/strategy package
imported by both Arena and live, and every adoption is a new way for those two
to diverge.

## The absence is the most important finding

The list contains ~120 libraries across backtesting, execution, TA, pricing,
risk and data. **Not one implements the Deflated Sharpe Ratio, PBO via CSCV,
purged K-fold CV with embargo, or a trial counter.** The entire ecosystem is
built to *find* strategies; almost none of it is built to *disbelieve* them.

That is worth knowing before we ever wonder whether the Gamemaker is
reinventing something. It is not. Roughly a hundred backtesting frameworks
exist and the thing this project is actually about has no off-the-shelf
equivalent. (The known implementation of the López de Prado methods is
`mlfinlab` from Hudson & Thames, which is not on this list; check its current
licence before reading it, and never copy code we cannot licence.)

## Three that map onto real open debts

Ranked by how much they help, soonest.

### 1. `empyrical` / `pyfolio` — a differential oracle for our own statistics

CLAUDE.md requires "tests for every Gamemaker statistic against synthetic cases
with known answers." Synthetic cases with known answers are the strongest test
we have, and they are also laborious, so coverage is thin at the edges
(annualisation conventions, ddof, zero-variance windows, short samples).

`empyrical` is Quantopian's metrics library — Sharpe, Sortino, max drawdown,
volatility, tail ratio. Running our implementations and theirs over the same
return series and asserting agreement is a cheap, strong test that catches the
convention bugs unit tests miss, **precisely because it was written by someone
else.** Where we deliberately differ (our Sharpe feeds DSR and uses a stated
ddof), the test documents the difference instead of hiding it.

**Dev-dependency only. Never in the hot path, never in `gamemaker/`.** The point
is to check our arithmetic, not to depend on theirs.

### 2. `hftbacktest` and `flashalpha-fill-simulator` — fill realism

Our largest standing debt is that **nothing has been validated against real
data**: every cost parameter is a documented guess and `costs.calibrate` has
never run. The fill simulator assumes fills; it does not model whether our order
would actually have been reached.

`hftbacktest` (Python/numba) models **order queue position**, **feed and order
latency** as separate effects, and reconstructs the book from L2/L3 feeds.
`flashalpha-fill-simulator` targets realistic limit-order fills directly. Both
attack exactly the gap between "the price traded through my limit" and "I got
filled."

**Read the queue model; do not adopt the library.** Our Arena is event-driven
over our own recorded book, and SPEC §6 forbids a second execution path. What we
want is their *answer* to queue position, implemented once in `arena/` and
shared with live.

### 3. `riskfolio-lib` + `cvxpy` — the mean-CVaR allocator

SPEC §11 (v1.3, D-028) already commits to "a mean-CVaR allocator variant +
MV-vs-CVaR counterfactual." `riskfolio-lib` implements mean-CVaR portfolio
optimisation over `cvxpy` today. CVaR optimisation is a solved convex problem
with standard formulations; writing our own solver would be rebuilding
mathematics, not building an edge.

**Blocked on the operator regardless**: allocation and capital logic is a D-037
carve-out and cannot be merged without explicit approval in-session. Raised here
so that when Phase 5 opens, the question is "which formulation" and not "how do
we write a CVaR optimiser."

## One trap, recorded before we walk into it

`optuna` and every other adaptive/Bayesian hyperparameter searcher is **actively
dangerous to this project's honesty**, and the danger is not obvious.

RULES §2 raises the DSR bar with N, the number of trials. Track J's sweep
harness registers every planned cell *before* the first one executes, so N is
right even if the sweep crashes (D-085). An adaptive searcher breaks that
property at the root: it decides what to try next based on what it has already
seen, so the trial count is not knowable up front, **and the search itself is a
form of overfitting that a naive N does not price.** A 40-trial Optuna study
that converged on a region is not equivalent to 40 pre-declared grid cells.

If adaptive search is ever wanted, it needs its own pre-registered accounting
rule in RULES.md before a single study runs — not after.

## Explicitly NOT adopting

- **Time-series databases** (`clickhouse`, `timescaledb`, `influxdb`). Tempting
  during the disk crisis; wrong. D-094 found the store was 98.5% retained-version
  bookkeeping from a missing `prune_previous_versions`. Migrating databases to
  fix a one-argument bug would have been an expensive way to learn that.
- **Backtesting engines** (`nautilus_trader`, `vectorbt`, `backtrader`, `zipline`,
  `lean`). The Arena exists, is tested, and shares its code with live by design.
- **`ccxt`** for recording — we use `cryptofeed` and it works.
- **The AI-agent trading platforms** at the top of the list. Whatever their merit,
  CLAUDE.md gives LLM components zero write access to orders, allocations or risk
  config, and that is not a constraint any of them are built around.

## Worth reading, not importing

- **`pysystemtrade`** (Rob Carver). The implementation behind *Systematic
  Trading*. Carver is one of the few practitioners who writes carefully about
  position sizing, forecast scaling and the limits of backtests — closer in
  spirit to this project than anything else on the list.
- **`QLib`** (Microsoft). Its data layer takes point-in-time correctness and
  rolling retraining seriously. Our two-timestamp rule is homegrown; comparing
  designs is cheap insurance against a blind spot.
