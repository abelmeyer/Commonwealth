---
track: AM
owns: tests/property/, requirements-property.txt
spec_refs: [SPEC §3, SPEC §5, SPEC §7, SPEC §9, SPEC §11, SPEC §12]
rules_refs: [RULES §2, RULES §7]
---

# Property-based tests

## What this suite is for

An example-based test proves the cases somebody thought of. That is most of what
this repo has, and it is the right default — a synthetic case with a known
answer is the only way to check a Gamemaker statistic at all.

But several of the load-bearing claims in SPEC and in the code's own docstrings
are **universally quantified**, and a quantifier cannot be discharged by
examples:

| Claim | Where | Quantifier |
|---|---|---|
| the Graveyard is "never revived" | SPEC §9 | over all lifecycle *paths* |
| "any check that errors blocks the order, never passes it" | SPEC §12, D-030 | over all orders and all failures |
| "any mismatch alerts and halts new orders" | SPEC §12 | over all statement pairs |
| N "only grows" | SPEC §3 rule 2, RULES §7 | over all operation sequences |
| features compute on `known_ts`, never `event_ts` | SPEC §5 | over all recorded events |

`hypothesis` generates inputs, finds a counterexample if one exists, and shrinks
it to the smallest input that still fails. Where a claim says *any* or *never*,
that is the tool that matches the claim.

## Running it

```
pip install -r requirements-property.txt
python -m pytest tests/property -q
```

Roughly three minutes from cold (no `.hypothesis/` example database) on an
unloaded machine. Every test is marked `property`, so `-m property` selects
exactly this directory and `-m "not property"` excludes it.

`test_pod_optimizer.py` additionally needs cvxpy and skips without it, stating
so — it solves a real convex program per example, so it is the slowest module
after `test_factors.py`'s point-in-time sweep.

Note that `pytest.ini` already puts `-q` in `addopts`, so adding another `-q`
gives you `-qq` and silently drops the final "N passed" line.

To actually hunt for new counterexamples — 1000 examples per property,
randomized — run the deep profile deliberately:

```
HYPOTHESIS_PROFILE=hunt python -m pytest tests/property -q
```

Tens of minutes. `--hypothesis-profile=hunt` works too. One exception: the
`RuleBasedStateMachine` in `test_trial_counter.py` pins its own budget of 25
examples, because one of its examples is a 14-operation sequence rather than a
single call.

## Why the default profile is deterministic

`derandomize=True` in the `ci` profile: every run draws the same inputs from the
same seed. The trade is explicit and worth stating rather than burying.

* **What it buys.** This suite cannot go red on an unrelated pull request
  because hypothesis rolled a new input that day. A merge gate that fails at
  random gets ignored, and an ignored gate is worse than no gate.
* **What it costs.** A deterministic suite only ever finds what its seed finds.
  New counterexamples come from the `hunt` profile, which is why that profile
  exists and why it is worth running at each phase boundary.

`deadline=None` in both profiles: hypothesis's per-example deadline is
wall-clock, so on a loaded runner a slow example raises `DeadlineExceeded` and
reports as a **failed property** — indistinguishable at a glance from a real
counterexample, and triaged like one. These properties are about correctness,
never latency. Slowness is left to the CI job timeout, which cannot be mistaken
for a falsified invariant.

## CI status — action needed from an integrator

`tests/property` currently **skips in CI**, visibly:

```
SKIPPED [1] tests/property/test_lifecycle.py:14: hypothesis is not installed
           — pip install -r requirements-property.txt
```

`.github/workflows/ci.yml` installs `requirements-dev.txt`, which does not
include hypothesis, and Track AM owns neither that workflow nor that
requirements file — adding a dependency to the environment of the blocking
merge gate is not a worker's call to make. Each module therefore begins with
`pytest.importorskip("hypothesis", reason=...)` so the absence is *reported*
rather than silent; the `lookahead` job already runs `-rs`, which prints skip
reasons, and the same flag shows these.

To turn the suite on, an integrator adds `-r requirements-property.txt` to the
`tests` job's install step. Nothing else needs to change.

## What each module covers

| Module | Invariant |
|---|---|
| `test_lifecycle.py` | Graveyard is terminal under **any** walk, not just any single step; `transition` and `is_legal_transition` never disagree; no status transitions to itself; any unknown status raises `UnknownStatusError` from either side; a `DeathRecord` rejects any off-taxonomy cause, any non-ISO date, any anonymous tribute |
| `test_village_gate.py` | With the kill switch engaged **no** order passes — including the canonical valid one, pinned with `@example` so the property cannot pass vacuously; the gate's malformed verdict matches an independent re-derivation of the rules in **both** directions; `evaluate` never raises and never allows against any of 11 sabotaged collaborators; an ALLOW implies every limit recomputed independently from the book; every decision lands in the ledger exactly once in a chain that verifies |
| `test_reconcile.py` | Every fill id is either clean or flagged, never neither; category counts sum to the discrepancy count; a statement reconciled against itself is clean; swapping the two sides mirrors the report exactly; netting conserves signed quantity under exact `Decimal` arithmetic |
| `test_trial_counter.py` | N never decreases under any interleaving of register / soft-delete / fail / read — driven by a `RuleBasedStateMachine` over generated operation sequences; family × district scopes partition the global count; a refused registration moves the counter in neither direction; pagination never truncates the count |
| `test_schemas.py` | A conforming frame survives validation unchanged; validation is idempotent; any extra column, any missing column, any out-of-bound value is rejected; an unknown channel raises rather than validating everything; and `normalize_* → validate` holds the two-timestamp rule on every emitted row — `known_ts` is always the receipt time and `event_ts_imputed` is true exactly when the venue gave no timestamp |
| `test_allocator.py` | The ladder is monotone in drawdown on **any pair** of inputs, and every multiplier matches SPEC §11's inclusive −5%/−8% rungs re-derived independently; the ladder conserves weight between the book and cash (`sum(weights) + cash_weight == 1`, *not* `sum(weights) == 1`); **deepening one pod's drawdown never levers up its neighbours**; risk-parity weights sum to 1, are never negative, and are scale-invariant; uncorrelated pods get the closed-form inverse-volatility weights; an allocation always accounts for the whole book; a reported rung always matches the weight the pod actually got; a backdated `as_of` is always refused |
| `test_costs.py` | The shipped parameter table never returns a negative cost at any asset × size × urgency × hour, and **no well-formed parameterisation does either** (was a strict xfail — see below); a larger order is never cheaper than a smaller one; urgency blends the two legs linearly at every point, not just at the endpoints; impact scales as *exactly* the square root of notional (`k²` size → `k` impact); the hour of day reaches cost only through the spread multiplier; the taker fee never falls below the maker fee at any volume tier; a NaN size or an out-of-range urgency is always refused |
| `test_turnover.py` | The chord penalty **never undercharges the Arena cost model anywhere in its sampled span** — the claim the pod optimizer's honesty reduces to, and the half `tests/allocator/test_turnover.py` cannot reach because a chord is exact at a knot by construction; exactness at every knot (so "never undercharges" is not satisfied by `+inf`); convexity on every chord of the domain, since cvxpy's epigraph lift is only equivalent to the penalty if it really is a max of lines; trading more never costs less; not trading is exactly free; any trade past the sampled span is refused rather than extrapolated (the one direction a chord falls *below* a convex curve), while `cost_model_value` deliberately keeps answering; no hand-typed cost curve can enter as a parameter table |
| `test_pod_optimizer.py` | Every solved program respects the gross cap, net band and per-name limit it declared — none of which is re-checked on the way out today, because `PodOptimization.gross` is *measured* from the solution rather than verified against the cap; the penalty charged always bounds the cost model at the same weights; reported turnover is the distance actually travelled; the objective re-adds from its own three terms; a factor band holds in exposure space (the one constraint whose breach is invisible in the weight vector); a penalty too short to price the permitted trades, an unpriced name, and anything that is not a factory-built `TurnoverPenalty` are all refused. **Skips twice — hypothesis and cvxpy (D-031/D-088).** |
| `test_rotation.py` | **No two rotations are ever closer than the pre-registered window, under any generated label/date/confidence sequence** — RULES §5's "≤ 1 structural rotation / 2 weeks" is a claim about paths, and a path is where a carried `last_rotation_on` fails to advance; a signal that never earns a rotation leaves the regime *and the rotation clock* exactly where they were; the book is only ever positioned for a label the signal actually carried; every rotation states a cause and a qualifying run; the walk is pure; a non-increasing history is refused. Plus the pipeline consequence no property covered before: `allocate` **with a rotation table attached** still satisfies `sum(weights) + cash == 1`, and the allocated total never exceeds the regime's absolute gross |
| `test_factors.py` | Ledoit-Wolf: the intensity is always a valid mixing weight in `[0, 1]`, the trace is preserved exactly, the result is symmetric PSD (an indefinite Σ makes the pod program unbounded along the negative eigendirection), `K=1` returns the exact closed form, and the intensity is scale-invariant. Attribution: a target built as an exact linear combination of the factors recovers its loadings with R² of 1; a target projected onto the orthogonal complement of `[1 | F]` attributes to none of them, *exactly*; the bookkeeping identity `total == alpha·n + Σ contributions + residual` holds on arbitrary inputs; a flat return is **never reported as repackaged beta** (was a strict xfail — see below); an underdetermined regression is refused rather than answered. And the lookahead tripwire: **appending rows with `known_ts > eval_ts` never moves any exposure, bit for bit** |
| `test_lifecycle_warden.py` | A predicate always answers what its manifest grammar says, checked against an independently written operator table; a missing reading always raises rather than answering; **a NaN reading does too** (was a strict xfail — see below); a verdict trips on ALL predicates, never ANY, and the satisfied/unsatisfied sets partition the record's own list; `tripped` is never vacuous; the nightly run is a pure function of one shared snapshot and ignores metrics the record never named; a freeze with no thaw condition can never be recorded; a revival window is accepted exactly when it contains the death period, re-derived independently; every revival spends exactly one trial with `kind="revival"`, and a refused one spends none; a `DeathRecord` can never be walked through the revival path |

## Findings — all four fixed, all four kept as armour

This suite found four real defects and carried three of them as strict xfails
(`strict=True` means the moment somebody fixes it the test XPASSes and **fails
the suite**, which is the reminder to come back). All four are now fixed and
every one of the properties is a **live regression test**, kept rather than
deleted: three of the four were invisible to the example-based suites that
covered the same functions, and a defect found by a quantifier is one that only
a quantifier will catch again.

### 1. `test_reconcile.py::test_a_side_or_symbol_flip_is_reported` — FIXED, kept as armour

`reconcile_fills` compared only `qty` and `price`. A fill booked as a BUY on our
side and a SELL on the venue's — same `venue_fill_id`, same quantity, same price
— reconciled clean. A side flip is a 2× position error. Fixed in D-110 with
`SIDE_MISMATCH`/`SYMBOL_MISMATCH` categories; the property is kept as permanent
regression armour rather than deleted, and is no longer an xfail.

### 2. `test_factors.py::test_a_flat_return_is_never_reported_as_repackaged_beta` — FIXED

A return series that **never moved** is reported as repackaged beta, with an R²
computed entirely from floating-point dust.

`attribute_returns` guards the degenerate case with `ss_tot == 0.0` — an *exact*
float test. For a constant series whose mean does not round-trip exactly (most
constants do not), `sum((y - y.mean())**2)` is of order `1e-30` rather than
`0.0`, the guard misses, and `r_squared` becomes the ratio of two noise terms.

Minimal case, pinned as an `@example`: 7 periods, one factor equal to
`[0.00, 0.01, …, 0.06]`, target a flat `1.1` → **`r_squared == 1.0` exactly and
`is_repackaged_beta is True`**, with a fitted loading of `1.2e-15`. A random
search over flat targets flags roughly a third of them.

`is_repackaged_beta` is a SPEC §11 verdict input ("'alpha' that is repackaged
beta is reported as such"). A tribute that was flat over the attribution window —
fully hedged, benched, or simply not filled — is convicted of disguised beta on
no evidence at all, and a reported R² of 1.00 makes the conviction look
unanswerable.

Fixed 2026-08-12 by the owner of `factors/`: degeneracy is now tested against a
floor derived from the target's own scale — `n³·ε²·max|y|²`, the most squared
deviation a constant series can accumulate through the rounding of its own mean
— instead of an exact `ss_tot == 0.0`. A degenerate target reports `r_squared`
NaN and `is_repackaged_beta` False. Whether a NaN R² should read as *unknown*
rather than *not repackaged* is a separate open finding (`tests/redteam_ii` F3)
and was deliberately left alone.

### 3. `test_lifecycle_warden.py::test_an_unmeasurable_reading_is_never_silently_answered` — FIXED

A NaN reading is answered silently instead of raising, and for `!=` it answers
**True**.

`lifecycle.predicates` guards a *missing* key with `MissingReadingError`, on the
stated ground that an incomplete snapshot must never look like a genuinely
untripped predicate. But NaN is how this repo's own analytics spell "cannot be
computed" — `factors.exposures` returns NaN for insufficient history by
documented design, `factors.covariance.idiosyncratic_variance` returns NaN for an
under-observed asset, `costs.adverse.markout_summary` returns NaN for a fill it
cannot price. Feed one of those in and every comparison is False except `!=`,
which is True.

Both directions are the failure the module's own docstring refuses: five
operators answer False (silently "stalling a revival that should have happened"),
and `!=` answers True — so a record whose predicates are all `!=` **auto-trips on
missing data**, and SPEC §9's trip path is automatic re-entry to the Arena, which
increments the RULES §7 trial counter irreversibly.

Fixed 2026-08-12 by the owner of `lifecycle/`: a reading that is not a finite
number now raises `UnmeasurableReadingError`, alongside the `MissingReadingError`
an absent one already raised; both derive from a new `UnusableReadingError` base
so a caller can treat "the snapshot could not answer" as one case. A non-finite
*threshold* is refused at construction for the same reason, one step earlier —
it is authored, not measured, so no outage excuses it.
`observatory.memo_records.predicate_gauges` — the one caller that must answer
rather than raise — already screened `None`/NaN into an explicit "no data"
gauge before calling here, and its screen was widened in the same commit to
match the new refusal exactly (±inf, non-numbers, bools), so a memo render
still cannot raise.

### 4. `test_costs.py::test_no_wellformed_cost_parameterisation_ever_pays_you_to_trade` — FIXED

`costs.aggregate.cost` returns a **negative** `bps_expected` for well-formed,
non-negative parameters.

The maker leg is `maker_fee - half_spread + adverse + impact`. Whenever a
*measured* `maker_adverse_bps` is smaller than the half-spread and the maker fee
is small — Kraken spot charges 0.0 bps maker at the ≥$10M/30d tier, which
`costs.fees.kraken_spot_fee_bps` returns today — the leg goes below zero, and any
urgency near 0 carries it into the blend.

The shipped table is safe only by accident: `maker_adverse_bps` is `None` on all
three D1 symbols, which *defines* adverse as exactly the half-spread so the two
cancel. Populating it from measured markouts is the documented plan
(`costs.adverse`, SPEC §12), and it removes the accident. The example suite's one
measured-adverse case happens to use `7.0` bps against a `2.0` bps half-spread —
the fixture that "happens to agree", D-110's exact shape.

Consequence: `arena.fills.build_market_fill` prices a taking fill at
`ref_price * (1 + side.sign * bps_expected/1e4)`, so a negative bps fills a buy
*below* reference — the Arena pays the strategy to trade — while the same fill's
`cost_usd` takes `abs(bps_expected)` and reports a positive cost.

Fixed 2026-08-12 by the owner of `costs/`, and deliberately not with a clamp on
the result. The maker leg's earned half-spread is netted against adverse
selection down to zero and no further (`maker_fee + max(0, adverse −
half_spread) + impact`): the aggregate prices execution of an alpha-driven
order with no fill-probability term, so crediting net spread capture asserts a
market-making P&L it has not measured — and one blended scalar consumed as both
a signed price adjustment on a *taking* fill and an `abs()` cost cannot express
a genuine rebate anyway. Where the floor binds, `cost` warns
(`ModelledRebateWarning`) rather than correcting silently; a negative value
surviving to the return (reachable only from a signed fee override or a
non-finite parameter) raises `NegativeCostError`. The shipped table is
bit-for-bit unchanged, `allocator.turnover` translates the new refusal into its
own "pays you to trade" `PolicyError`, and the direction is conservative, so
RULES §3 permits it without an amendment.

## The one invariant worth reading twice

After the drawdown ladder the weights **do not sum to 1**. They sum to
`1 − cash_weight`.

Stages 2 and 3 of the pipeline renormalise, because they are *relative* — they
decide who gets more of the book. Stage 4, the ladder, does not, because it is
*absolute* — it decides how much book there is. Capital cut from a drawn-down
pod is released to cash and is **not** redistributed.

This matters because the obvious "fix" is the bug. If the ladder renormalised,
a pod hitting −8% would make every surviving pod larger and total portfolio risk
would be unchanged — by a rule whose entire purpose is to cut risk after losses.
So `test_the_ladder_conserves_weight_between_the_book_and_cash` asserts
`sum(weights) + cash_weight == pre_ladder_total`, and
`test_deepening_one_pods_drawdown_never_levers_up_its_neighbours` asserts the
semantic directly: bench any one pod and every other pod's weight is unchanged.

A suite that naively asserted `sum(weights) == 1` here would push whoever next
touched the allocator into introducing exactly that bug to make the tests pass.

## Proving a property can fail

"A property that cannot fail is worse than no property, because it buys false
confidence." Before adding one, perturb the implementation in memory and check
that the property goes red. The 2026-08-11 additions were each checked this way,
by loading a mutation as a pytest plugin (`-p _mut1`) so no production file was
touched:

| Mutation | Caught by |
|---|---|
| `TurnoverPenalty.evaluate` returns the **min** over the chord lines instead of the max | `test_turnover.py::test_the_penalty_never_undercharges_the_cost_model_anywhere_in_its_span` |
| `factors.timeseries.trailing_window` drops the `known_ts <= eval_ts` filter | `test_factors.py::test_data_that_arrives_after_eval_ts_can_never_change_an_exposure` |
| Ledoit-Wolf without the `b2 = min(b_bar2, d2)` clamp | `test_factors.py::test_the_shrunk_covariance_is_symmetric_and_positive_semidefinite` |
| `simulate_rotation` resets the rotation clock when a candidate is refused | `test_rotation.py::test_no_two_rotations_are_ever_closer_than_the_pre_registered_window` |
| `evaluate_cryo_record` trips on **any** predicate rather than all | `test_lifecycle_warden.py::test_a_verdict_trips_exactly_when_every_predicate_holds` |

One result is worth recording rather than tidying away: the unclamped
Ledoit-Wolf mutation was **not** caught by
`test_the_shrinkage_intensity_is_always_a_valid_weight` under the deterministic
`ci` seed — on every panel it drew, `b̄² <= d²` held anyway, so the clamp never
bound. Only the PSD property saw it. That is the `ci`/`hunt` trade in miniature
(a deterministic suite only ever finds what its seed finds), and it is the reason
the same claim is worth asserting from two directions.

## Adding a property

Two rules, both learned the hard way in this suite:

1. **Write the oracle independently.** A property that checks a function against
   itself checks nothing. `test_village_gate.py` re-derives the well-formedness
   rules and recomputes the projected book from the fixture snapshot; if the
   re-derivation and the gate ever disagree, one of them is wrong and the test
   says which inputs separate them.
2. **Pair every "nothing passes" property with a "something passes" one.** A
   gate that denied unconditionally would satisfy every safety property in
   `test_village_gate.py`. `test_an_order_inside_every_limit_is_allowed` is what
   stops the whole file from being vacuously true.
