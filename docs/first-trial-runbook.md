---
title: "The first trial — acceptance, then T-0002, step by step"
date: 2026-08-11
type: runbook
status: ready
related: [D-111, D-117, D-120, RULES §1, RULES §2, SPEC §18]
---

# The first trial

*Everything the operator does between the clock completing and the project's
first real verdict, in order, with one copy-pasteable block per step. Written
ahead of time on purpose: the actions below are irreversible, and 5am is the
wrong moment to be deciding what "purged CV" means.*

## Read this first — what makes this different from every other session

Registering T-0002 **spends trial #1**. The trial counter (MLflow) can only go
up: it is the denominator of the Deflated Sharpe Ratio, the statistic that
decides whether a strategy's result is real or is the best of many lucky
draws. Once a trial is spent, no result and no cleverness can un-spend it.
That is by design (RULES §2) and it is the single mechanism that keeps this
project honest, so the moment deserves the ceremony.

Two things must be true before you start, and the preflight below checks both:

1. **The 72-hour zero-gap clock has completed** (≈ 2026-08-12 04:55 UTC) —
   Phase 0 acceptance. Until then, do NOT restart `commonwealth-recorder`; a
   restart resets the window and costs three days.
2. **The holdout guard is merged** (D-120). It is, as of 2026-08-11. This is
   what makes RULES §1's "the holdout is never loaded" a wall in the code
   rather than a promise in a document, and it must exist *before* the first
   registration, because registration is the moment the boundary is
   crystallized.

---

## Step 1 — Preflight (home node, read-only, safe to run any time)

Answers "is the machine ready" in plain English and refuses to guess. Nothing
it does can change anything; run it as often as you like, including mid-clock.

```
cd ~/Commonwealth && git pull && source .venv/bin/activate && python tools/preflight_first_trial.py
```

Expected: a verdict line (READY / NOT READY / READY WITH CAVEATS), then one
line per check. A check that could not run says so in its own words — "could
not check, because X" is deliberately not the same as "checked and fine", and
you should treat the difference as load-bearing.

If it says NOT READY, it names the blocker and what to do. Stop there and
paste the output back rather than proceeding.

## Step 2 — Tick Phase 0 acceptance (VPS, read-only)

The QC report is the evidence instrument for acceptance: it is what proves the
72 hours had no unexplained gaps. One line, run on the **VPS**:

```
ssh root@64.225.31.215 'cd /opt/commonwealth && source .venv/bin/activate && python run_qc.py --once --window-hours 72 2>&1 | tail -30'
```

Expected: a report naming each feed, its expected coverage, and its gaps. What
you are looking for is **zero interior gaps** across the 72-hour window. Leading
and trailing edge notes are not failures — they are the window's own edges, and
D-103 exists so a restart is never miscounted as a gap.

Paste the tail back. Acceptance is a judgment call on evidence, not an
automatic tick, and it belongs in DECISIONS with the report's numbers.

## Step 3 — Apply the pending Supabase migrations (home node)

The system of record needs the tables the newer packages write to. Migrations
are versioned files, reviewed before they run — never ad-hoc DDL.

```
cd ~/Commonwealth && source .venv/bin/activate && ls supabase/migrations/
```

Paste the list back before applying anything. The apply step is a separate
block issued after we confirm which migrations are unapplied on your project —
applying a migration twice is the kind of avoidable mess that eats an evening.

## Step 4 — Register T-0002 (home node) — ⚠️ THIS SPENDS TRIAL #1

Do this only after Steps 1–3 are clean. It writes the tribute to the system of
record and **crystallizes its holdout dates at that instant** (RULES §1): every
observation recorded after this moment becomes T-0002's holdout, permanently,
and no later research run can read past it.

Rehearse it first — `--dry-run` writes nothing anywhere and needs no
credentials, so it is safe from any machine:

```
cd ~/Commonwealth && source .venv/bin/activate && python -m intake.register tributes/microstructure/T-0002-order-flow-imbalance.md --dry-run
```

Then, when the dry run reads correctly, the real thing:

```
cd ~/Commonwealth && source .venv/bin/activate && python -m intake.register tributes/microstructure/T-0002-order-flow-imbalance.md
```

Expected: a confirmation naming the tribute id, the registration timestamp, and
the crystallized forward boundary. Afterward, `git diff` will show the manifest
gained a `holdout_snapshot` block — written by intake, never by hand. Commit it:
the git-tracked manifest carrying its own holdout dates is what makes the
pre-registration checkable by an outside reader later.

If this block errors, **stop**. A half-registration is worth understanding
before retrying — paste the error rather than re-running.

## Step 5 — Run the gauntlet (home node)

The eight gates of SPEC §8, in order, on real recorded data. This is the run
the whole project exists to perform.

> **One decision is yours before this step can happen.** Every organ of the
> gauntlet is built, but SPEC §8's first gate is an LLM audit, and *which
> model runs it, with which credentials*, is deliberately not something the
> code decides for you (CLAUDE.md). The adapter exists and refuses to make a
> live call unless you turn it on. So this step needs, once: a model choice, an
> `ANTHROPIC_API_KEY` in `.env`, and `LLMCLIENTS_LIVE_ENABLED=true`. The cost
> is a few cents per audit and it lands in `ledger/` automatically.
> Until that is set, the run will refuse loudly rather than skip its own first
> gate — which is the behaviour you want.

Rehearse first. `--dry-run` resolves every dependency, reports exactly what
would run and over what data window, and **spends no trial**:

```
cd ~/Commonwealth && source .venv/bin/activate && python -m funnel.run T-0002 --dry-run
```

Then the real run, in the background so your terminal stays clean:

```
cd ~/Commonwealth && source .venv/bin/activate && nohup python -m funnel.run T-0002 > data/gauntlet-T-0002.log 2>&1 & echo started
```

Check on it with:

```
tail -20 ~/Commonwealth/data/gauntlet-T-0002.log
```

Expected end state: a verdict with each gate's status, a disposition (judged /
cryo / graveyard), and — always — the locked holdout among the graduation
blockers. **A verdict is not a graduation**: SPEC §8 stops at step 7, and the
one holdout read RULES §1 permits is a separate, later, deliberate act.

## Step 6 — What you will be looking at

In plain language, the gates ask:

- **purged CV** — does it still work when we test it on data the fitting never
  touched, with a gap around each test period so yesterday's information cannot
  leak into today's answer?
- **DSR (Deflated Sharpe Ratio)** — after accounting for how many strategies we
  have tried in total, is this result still better than luck? This is where the
  trial counter becomes the denominator, and it is why trial #1 matters.
- **PBO (probability of backtest overfitting)** — if we had picked the best
  variant on one half of history, how often would it have been below-average on
  the other half?
- **plateau** — is the result a broad hill (robust) or a single lucky spike
  (fragile)? Real edges do not disappear when a parameter moves 10%.
- **regime splits** — did it fail catastrophically in any single market regime?
- **sensitivity, prosecutor, holdout** — robustness, an adversarial written
  challenge, and the final locked test that only happens later.

**A death is a result.** RULES §7 commits us to publishing the kill list, and a
tribute that dies at PBO with a documented cause is a genuine finding — the
paper was designed so a kill-list-only outcome is still honest, publishable
work.

## Standing cautions

- The cost model currently ships **conservative guessed spreads for BTC/ETH**
  (RULES Amendment 5 / D-117) because the recorded book stream is depth-capped
  and the measured values could not be trusted. Even those guesses do not fully
  cover the measured optimism, so any verdict produced before the recorder
  book-depth fix carries that caveat — it is recorded in D-114/D-117 and
  belongs in the write-up of this first result.
- Do not restart the recorder to "pick up" any of the above. The book-depth fix
  deploys on a deliberate window after acceptance, never mid-clock.
- Every completed block gets one line in `ops/operator-log.md` the moment its
  result comes back — successes, failures, and hangs alike. Parallel sessions
  share nothing else.
