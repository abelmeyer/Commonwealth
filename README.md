# The Trading Games

**A statistically honest strategy tournament.** Trading strategies enter as *tributes*, face a
gauntlet of adversarial statistical tests designed to kill them, and only the survivors — judged
on data they have never seen — are trusted with real capital. Most die. That is the point.

> Most published trading strategies fail out of sample. The dominant cause is not fraud but
> *multiple testing*: try enough configurations and one will look brilliant by luck. This project
> is an end-to-end system built so that it is **structurally difficult to fool yourself** — every
> experiment is counted, every claim is deflated by the number of attempts behind it, and the
> final exam is locked away until judgment day.

## Why this is a research project, not a trading bot

The interesting question is methodological: *what does it take to make a backtest believable?*
This repo is one complete, working answer, built as a self-binding institution:

| Failure mode in the literature | Countermeasure here |
|---|---|
| Multiple testing / p-hacking | **The Sacred N** — every strategy configuration ever evaluated is logged to MLflow before it runs; the [Deflated Sharpe Ratio](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551) divides every result by the true trial count. If the tracking server is down, experiments do not run. |
| Backtest overfitting | **Probability of Backtest Overfitting** via CSCV, sensitivity-surface plateau checks, and regime-split evaluation — a strategy that only works in one corner of parameter space is killed. |
| Lookahead bias | **The two-timestamp rule**: every event carries `event_ts` (when it happened) and `known_ts` (when we could have known). Features may only read `known_ts`. A dedicated lookahead audit suite runs in CI and **blocks every merge** — including deliberately planted leaks that must be caught for the suite itself to be trusted. |
| Peeking at the holdout | The final evaluation window is **crystallized at registration and enforced at the read**: loader-level guards make the holdout unreadable before a tribute's final judgment. Not a convention — an exception. |
| Survivorship of ideas | **Pre-registration.** [`RULES.md`](RULES.md) binds the hypothesis slate, cost assumptions, and kill criteria *before* results exist; it is append-only, amended only by dated sections. Every death is recorded with its pre-committed cause. |
| Fantasy fill prices | A cost stack that walks recorded L2 order books: taker fills against displayed liquidity only, a FIFO maker queue model, square-root market impact, real fee schedules, and post-fill adverse-selection markouts. Unfilled remainders stay unfilled. |
| Silent scope creep | Every architectural or methodological choice is a dated entry in [`DECISIONS.md`](DECISIONS.md) (append-only, 120+ entries). The spec changes only with a changelog. |

LLM components exist (strategy mentors, an adversarial prosecutor, audit checklists) but have
**zero write access** to orders, allocations, or risk configuration. Only the allocator plus
explicit human approval moves capital — and live capital is $0 until the system passes its own
acceptance gauntlet.

## The universe

The platform is organized as a world, because names carry rules:

- **Cornucopia** — the data layer. A recorder captures Kraken spot L2 books + trades over
  websockets (two-timestamp rule enforced at the storage boundary, pandera-validated, ArcticDB),
  plus a Kalshi prediction-market poller. Nightly QC audits the tape for gaps; recording days
  only count when QC says they were clean.
- **The Arena** — an event-driven backtester where tributes trade the recorded tape under the
  full cost stack. One shared feature package serves both backtest and live: there is no
  "research version" of a signal.
- **The Gauntlet** — eight gates in sequence (schema audit, LLM checklist, purged K-fold CV with
  embargo, DSR, PBO, sensitivity plateau, regime splits, prosecutor/defense) ending in one
  verdict. A deliberately overfit tribute is planted periodically; the gauntlet must kill it.
- **The Bench / Cryochamber / Graveyard** — lifecycle for the judged: sound-but-out-of-season
  strategies shadow-trade on the Bench; frozen tributes carry machine-readable revival
  predicates evaluated nightly; every death gets a plaque naming its pre-committed cause.
- **Victors' Village** — live execution for survivors, behind four safety primitives: a signed
  mandate, a filesystem kill switch, a fail-closed pre-trade gate, and an append-only audit
  ledger. Feed staleness triggers automatic flattening.
- **The Observatory / The Ledger** — regime detection feeding allocation, and a cost ledger for
  the whole operation (which also gates hardware purchases by rule).
- **The Capitol** ([`capitol/`](capitol/)) — the read-only visual layer: a zero-build static
  site rendered from provenance-stamped JSON snapshots. Read-only is *physical*: the site
  contains no database client, so there is nothing to write with. Its landing page is the
  **Arena Map** — the whole universe as one navigable constellation.

```mermaid
flowchart LR
    subgraph Cornucopia [Cornucopia — data]
        R[Recorder: Kraken L2 + trades] --> A[(ArcticDB)]
        K[Kalshi poller] --> A
        A --> QC[Nightly QC]
    end
    subgraph Funnel [The funnel]
        I[Intake: manifest + mechanism] --> G[Gauntlet: 8 gates]
        G -->|verdict| L{Lifecycle}
        L --> B[Bench]
        L --> C[Cryochamber]
        L --> D[Graveyard]
        L --> V[Victors' Village]
    end
    A --> AR[Arena + cost stack] --> G
    M[(MLflow: the Sacred N)] -.counts every trial.- G
    S[(Supabase: system of record)] -.verdicts, allocations, fills.- L
    V --> X[Live execution\nkill switch + fail-closed gate]
    CAP[The Capitol\nread-only snapshots] -.renders.- S
    CAP -.renders.- A
```

## Honesty rules the code enforces

These are not style preferences; each one has tests that fail when it is violated.

1. **`empty` ≠ `unavailable`.** "Nothing happened" and "we could not look" are different facts,
   stored differently and rendered differently. A missing number renders `—`, never `0`.
2. **Every number carries its age and provenance** (git SHA, source, as-of time). A stale green
   is worse than no green.
3. **No credentials, hostnames, or secrets** in any snapshot, log, or page — asserted by tests.
4. **Costs are guesses until measured.** Every cost parameter ships labeled as a documented
   guess; the calibration function that would fit them from data deliberately does not exist
   until live fills do.
5. **A tribute without a mechanism paragraph is rejected at intake.** No mechanism, no entry.

## Repository map

| Path | What lives there |
|---|---|
| [`SPEC.md`](SPEC.md) | The master plan (versioned, changelog-gated) |
| [`RULES.md`](RULES.md) | **Binding pre-registration**: holdout, hypothesis slate, costs, rotation |
| [`DECISIONS.md`](DECISIONS.md) | Append-only decision log — the project's paper trail |
| [`PROGRESS.md`](PROGRESS.md) | Ground-truth project state, updated every session |
| `cornucopia/` | Recorder, loaders, PIT universe (two-timestamp rule) |
| `arena/`, `costs/` | Event-driven backtester + the honest cost stack |
| `gamemaker/`, `funnel/`, `intake/` | The statistical gauntlet and registration |
| `holdout/` | Holdout crystallization and read-enforcement |
| `bench/`, `lifecycle/`, `village/` | Shadow trading, revival predicates, live safety |
| `capitol/` | The visual layer: exporter + static site |
| `tests/` | ~2,200 tests; `tests/lookahead/` blocks every merge |
| `docs/` | Runbooks, design plans, red-team reports, [reading guide](docs/reading-this-repo.md) |

## Running it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-core.txt -r requirements-dev.txt
python -m pytest            # the full CI-visible suite
```

The recorder, QC loop, and exporters each have runbooks in [`docs/`](docs/). The Capitol renders
locally with no server dependencies: `python -m capitol.export` then serve
[`capitol/site/`](capitol/site/) statically — or build the single-file bundle with
`python tools/bundle_capitol.py` and open it anywhere.

## Status

**Phase 0 (pre-registration + recorder) — acceptance pending.** A 72-hour zero-gap recording
window completed 2026-08-12; its QC evidence is being banked. The machinery of every later
phase — gauntlet, cost stack, sweep harness, lifecycle, visual layer — is built, tested, and has
run end-to-end against real recorded data. Live capital is locked at $0 until Phase 4
acceptance, by rule. The full phase plan with acceptance criteria is SPEC §18; current state is
always [`PROGRESS.md`](PROGRESS.md).

## Reading list that shaped the method

- Bailey & López de Prado — *The Deflated Sharpe Ratio* (2014); *The Probability of Backtest
  Overfitting* (2015)
- López de Prado — *Advances in Financial Machine Learning* (2018): purged K-fold CV, embargo
- Harvey, Liu & Zhu — *…and the Cross-Section of Expected Returns* (2016), on the multiple-testing
  crisis in factor research

---

*The Games are honest or they are nothing.*
