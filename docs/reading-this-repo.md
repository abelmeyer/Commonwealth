---
title: "Reading this repo — a guided path for a skeptical outsider"
date: 2026-08-11
type: guide
status: active
audience: [referee, quant reviewer, engineer]
---

# Reading this repo

There are 30 top-level Python packages here plus a test tree, a 397-line
specification, a binding pre-registration with five amendments, and 120 dated
decisions. Nothing about that arrangement tells you where to look. This document
is the path.

## What the project claims

The Trading Games is a tournament for trading strategies in which the scoring is
designed to defeat the person running it. The premise is that the normal failure
mode of quantitative research is not fraud but self-deception: you try many
things, one of them looks good, and the ordinary statistics have no idea how many
you tried. So every strategy entered here ("tribute") is registered as a counted
trial before it runs; the bar it must clear — a Deflated Sharpe Ratio, which is
the probability that an observed Sharpe beats what the *best of N random tries*
would have produced — rises with that count; the final out-of-sample window is
locked in a pre-registration document whose git timestamp predates the data; and
the promised deliverable is a kill list, not an equity curve. SPEC §1 states it
directly: "The product is the platform, not the alpha." Whether that claim is
honored is a question about code and commit timestamps, not about intentions, and
the rest of this page is about how to check it.

## The fastest path to disbelieving it

Do not start with the architecture. Start with the seven places the claim could be
a lie, in the order that a lie would be cheapest.

**1. Is the pre-registration real, or was it backfilled?** `RULES.md` says
"BINDING — holdout locked 2026-07-21," and its own §1 says the git timestamp is
the proof. Check it:

```
git log --format='%h %ad %s' --date=short -- RULES.md
```

The lock lands in `33b5ea0` on 2026-07-21, before the recorder had produced
anything, and every later touch is an appended dated Amendment rather than an
edit to the original text. Amendment 2 makes the repository public *as the
pre-registration
mechanism* — the history is the guarantee, so any rewrite of it would be visible.
Read Amendment 5 in particular: it *rescinds* part of Amendment 4 after a
measurement was found to be broken. A document that only ratchets in the
convenient direction would be the tell.

**2. Is the trial counter actually the DSR denominator, or a decorative number?**
`gamemaker/deflation.py` says N is never computed there — `deflated_sharpe_from_registry`
reads it from `cornucopia/trials.py`, which is MLflow-backed, exposes no delete or
archive API, and counts runs in every lifecycle state including failed and
soft-deleted ones. The attacks on it are in `tests/redteam/test_trial_counter.py`:
crash after registration and the trial still counts; soft-delete a run through the
UI and it still counts; the Supabase display mirror cannot inflate the count
because the gauntlet resolves N through the MLflow registry, never the mirror.
The honest floor is stated in the red-team report itself — the counter counts
what registers, and an `arena.Engine` run driven outside the sweep harness would
gain information without incrementing N.

**3. Can anything read the locked holdout?** Until 2026-08-11 the answer was
"only by convention" — that was red-team finding H2, and it is written up in full
in `docs/redteam-report.md` §1 before it was fixed. The fix is `holdout/boundary.py`:
a tribute's exact dates are crystallized into its manifest at registration, and
`PITLoader.for_tribute` / `D2District.for_tribute` refuse a window that ends past
the forward boundary or overlaps a locked interval *before the store is touched*.
`tests/holdout/test_enforcement.py` includes
`test_for_tribute_refuses_a_manifest_that_was_never_registered` and
`test_an_unclamped_loader_is_unchanged_for_qc_and_ops` — the second is the
residual honestly kept: the unclamped reader still exists for operations.

**4. Can an order escape the kill switch?** `village/killswitch.py` uses
`os.lstat`, not `os.path.exists`, because `exists()` returns False on a permission
error or a dead mount — "I could not read the switch" must mean engaged.
`village/gate.py` derives ALLOW rather than assigning it: a decision is allowed
only if every check in the required set ran and none objected, so every early
return denies by construction. `tests/redteam/test_village_gate.py` tries a switch
that raises on read, a directory at the switch path, and a NaN-quantity order.

**5. Can a record ever say "graduated"?** `funnel/record.py`'s docstring claims it
cannot. The red team broke that claim by hand-constructing the object and
bypassing the runner (finding H1); the fix added constructor guards, and the
strict xfails were converted into
`test_verdict_refuses_to_erase_its_graduation_blockers` and
`test_a_judged_record_with_no_blockers_is_unconstructible` in
`tests/redteam/test_funnel_graduation.py`.

**6. Does the backtester's cost model flatter itself?** This is the one worth your
time, because the platform found the problem in its own simulator and published
the number. `tests/fillsim_validation/REPORT.md`: replaying 677 recorded BTC-USD sweeps
through the project's own book reconstruction, the taker fill simulator filled
better than the venue actually did on 77.4% of orders, by a median of
+4.708 bps — 305× the entire modelled spread. On SOL-USD, where the reconstructed
book is coherent, the same function reproduces 248 genuine orders to
floating-point noise. The arithmetic is right; the recorded book it is fed is
depth-capped. That finding is what forced RULES Amendment 5.

**7. Read what did not hold.** `docs/redteam-report.md` is an adversarial audit
with a verdict table, a section headed "What was out of reach from a test process
(untested ≠ safe)," and documented soft limits — the mechanism-paragraph floor is
a 200-character count and nothing semantic; the allocator's reconciliation stamp
checks only that a string is non-empty; the Chronicle's completeness is a property
of its input, not of the Chronicle. A guide that pointed only at the armor would
be worthless; so would an audit.

## A tour of the organs

**Cornucopia** (`cornucopia/`) is the point-in-time data layer and the recorder
that fills it. Every record carries `event_ts` (when it happened) and `known_ts`
(when we could have known it), and features compute on the second. Read
`cornucopia/loaders/pit.py`; the proof is `tests/lookahead/test_future_nan.py` —
blank every value with `known_ts > t` and assert the features at `t` are unchanged.

**Arena** (`arena/`) is the event-driven backtester. Events reach the strategy in
strict `known_ts` order inside a sealed context object that holds no reference to
a future row. Read `arena/engine.py`; the proof is
`tests/lookahead/test_shuffle_arena.py`, where a deliberately leaky strategy is
run through the real engine and caught both at full peek and at a subtle 1-second
peek, while honest strategies show no IC on shuffled labels.

**Costs** (`costs/`) is the fill and cost stack — taker walk of the recorded book,
maker queue model, square-root impact, fees and funding. Read `costs/taker.py`;
the proof is the validation harness above, which is the rare case of a test
suite whose headline result is that the thing it tests is wrong.

**Gamemaker** (`gamemaker/`) is the validation gauntlet: purged K-fold CV with
embargo, DSR, PBO via CSCV, regime splits, plateau. Read `gamemaker/gauntlet.py`,
whose docstring names its three hard boundaries; the proof is
`tests/gamemaker/test_deflation.py`, especially
`test_pure_noise_deflates_to_approximately_zero` and
`test_best_of_n_noise_shines_undeflated_and_fails_deflated`.

**Funnel** (`funnel/`) walks one tribute from manifest to verdict, composing the
other packages and computing nothing itself. Read `funnel/README.md` for the
pipeline diagram; the proof is `tests/redteam/test_funnel_graduation.py` —
its destination enum is `{judged, cryo, graveyard, blocked}` and contains no
graduating state at all.

**Village gate** (`village/`) is the defensive half of live trading: a
human-written mandate file, the filesystem kill switch, a fail-closed pre-trade
gate, and a hash-chained audit ledger. It has no way to place an order. Read
`village/README.md`; the proof is `tests/village/test_no_execution_capability.py`,
which scans the package for anything that could delete the switch or send an order.

**Allocator** (`allocator/`) turns live performance into pod weights, with risk
parity, a CVaR variant, and the drawdown ladder. Its interesting property is
typed rather than documented: no exported function accepts any performance
statistic, and the return carrier is factory-only, non-subclassable, and checked
by `type(x) is LiveTrackRecord` rather than `isinstance`. Read
`allocator/performance.py`; the proof is
`tests/allocator/test_live_only_api.py::test_no_exported_function_accepts_a_performance_statistic`.

**Bench** (`bench/`) is where demoted strategies shadow-trade on paper against
live data, through the same gate a live order would face, producing daily
hash-chained records. Read `bench/README.md`; the proof is
`tests/bench/test_evidence_is_shadow_only.py`, which scans the evidence path for
any import of a backtest source and then plants one to show the scan bites.

**Chronicle** (`chronicle/`) generates the public research log — kill list with
causes of death, the global trial counter, raw Sharpe next to deflated Sharpe.
Read `chronicle/__init__.py`; the proof is `tests/chronicle/test_honesty.py`,
including `test_every_dead_or_frozen_tribute_appears_in_the_kill_list_with_its_cause`.

**Observatory** (`observatory/`) is the regime engine: named features, documented
thresholds, deterministic tie-breaks, and every label shipping with the values
that produced it. No fitted component. Read `observatory/engine.py`.

**Paper** (`paper/`) is the write-up skeleton. Methodology sections are static and
final; results sections are structurally empty and fill from the Chronicle at
build time. A hand-written table in a results section fails the build. Read
`paper/build.py`; the proof is `tests/paper/test_build.py`, which renders the
zero-tribute edition on every run — RULES §7 makes "everything died" a publishable
paper.

## The honest weaknesses

The project keeps its own register of these at `docs/turning-point.md`
§"honest-gaps register," ranked by how much they currently matter. Read it rather
than this summary; four items are worth flagging as you go.

The **recorded book stream is depth-capped at three levels with no removal
events**, so long reconstructions accumulate stale price levels and cross. That
is the root cause of the fill-simulator optimism above, and it is still open —
the fix is Lane B4 in the turning-point document, gated on an operator-approved
recorder change window. Until then BTC-USD and ETH-USD carry the conservative
pre-registered spread guesses rather than measurements (Amendment 5), because the
measurement survived only 9 of 200 sampled states on BTC and 3 of 200 on ETH.

**Fixture coverage is thin.** `fixtures/real/` is six parquet files totaling
7.2 MB — three Kraken spot symbols, trades stamped 2026-08-05 to 2026-08-09 and
books from 2026-08-07, and the turning-point register puts the actual coverage at
roughly 54 minutes per symbol in bursts, because a 50.6-hour recorder gap sits
inside the window (D-099). Three symbols is below the factor model's own minimum
universe, and the register notes it correctly refuses to run. Hypotheses H1 and
H4–H7 of the pre-registered slate wait on funding, derivatives, second-venue or
equities data that is not yet recorded.

**Some SPEC organs are stubs.** The §10 grammar *sampler* does not exist — Mentors
validate candidates against the grammar, they do not generate them. Tribute-id
minting is manual. MiroFish runs on placeholder forecasts, and Kronos (H10) is
deferred. The operational tail is likewise incomplete: Supabase migrations for the
newer tables are unapplied and the `deploy/` systemd units are not installed.

**Some guarantees are convention, not code**, and the project says so where they
live: the mechanism-paragraph floor is a character count (`docs/redteam-report.md`
§5); the trial counter cannot force an experiment to register (§2); a fabricated
reconciliation stamp is accepted (§7); a researcher who hand-edits a registered
manifest's crystallized holdout dates is committing fraud rather than making an
API mistake (§1). None of those is defended as safe. They are recorded so that a
green test suite is never mistaken for a proof it does not carry.

**Nothing has run end to end on real data yet.** `PROGRESS.md` reports the MLflow
trial counter at N=0; no tribute is registered, no live flag is armed, no capital
is at risk, and the machine has produced no verdicts. That is the honest state,
and it is the first paragraph of `docs/turning-point.md`: "What the machine has
never done is run end to end on its own real data."

## Verifying any of it in about ten minutes

A clean checkout, no credentials, no market data, no accounts. From the repo root:

```
python -m pip install -r requirements-dev.txt
```

That is the whole dependency surface CI uses — no arcticdb, no cryptofeed. The
adversarial audit, which is the highest information per second:

```
python -m pytest tests/redteam -rs
```

Expect `53 passed` in under 10 seconds. Then the blocking merge gate — the four
lookahead audits (future-NaN, shuffle, PIT universe including delisted names,
pandera schema contracts):

```
python -m pytest tests/lookahead -rs
```

Expect `41 passed`, about 100 seconds. Then the statistical and safety core:

```
python -m pytest tests/gamemaker tests/holdout tests/village tests/funnel -rs
```

Expect `533 passed`, about 105 seconds. The intake gate, which rejects a manifest
with no mechanism paragraph:

```
python tools/lint_manifests.py
```

Expect `Checked 4 manifest(s): 4 OK, 0 failed.` And the paper, in its
zero-tribute edition:

```
python -m paper.build --empty
```

Expect `wrote .../paper/rendered/paper.md — 0 tribute(s), N=0`. Read the result:
the methodology is finished and the results sections are empty, which is the
correct state for a project that has judged nothing.

If you would rather run everything at once, the whole suite fits inside the same
ten minutes on the dev-only dependency set:

```
python -m pytest -rs
```

Expect `4202 passed, 63 skipped` in about five and a half minutes. Read the skip
list `-rs` prints: every one names the dependency it wants and the decision that
put it in a separate requirements file — cvxpy for the optimizer tests, pyarrow
for the real-data fixtures, arcticdb for the storage tests, empyrical as a
third-party oracle for the differential suite. A silent all-skip would be the one
outcome that reads as a clean pass, which is why the reasons are printed rather
than swallowed. Counting what is there is cheap:

```
python -m pytest --collect-only -o addopts="" -q
```

On `requirements-dev.txt` this reports **4,238 tests**; with every optional
dependency set installed, **7,307**.

The fill-simulation validation is the piece worth extra time, and it needs one
more package:

```
python -m pip install pyarrow && python -m pytest tests/fillsim_validation -rs
```

Expect `31 passed` in roughly six and a half minutes. Without pyarrow the two
real-data tests skip with a stated reason rather than passing quietly.

## Where to go after that

`docs/turning-point.md` for the current state and the next four stations.
`docs/redteam-report.md` for the adversarial audit in full. `RULES.md` for the
pre-registration and its five amendments — read the amendments in order; they are
the clearest record of the project arguing with itself. `SPEC.md` for the design.
`DECISIONS.md` is append-only and 120 entries long; do not read it front to back,
grep it for the D-number cited wherever you have a question, since every claim in
this repository is supposed to carry one.
