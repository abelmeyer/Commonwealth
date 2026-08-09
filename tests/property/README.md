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

Roughly 40 seconds from cold (no `.hypothesis/` example database). Every test is
marked `property`, so `-m property` selects exactly this directory and
`-m "not property"` excludes it.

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

## Open finding

`test_reconcile.py::test_a_side_or_symbol_flip_is_reported` is a **strict
xfail** — a real defect this suite found, left unfixed on purpose.

`reconcile_fills` compares only `qty` and `price`. A fill booked as a BUY on our
side and a SELL on the venue's — same `venue_fill_id`, same quantity, same price
— reconciles clean, as does one booked against a different symbol. Both
`reconcile/fills.py` and `reconcile/records.py` document the opposite
("symbol/side/qty/price are compared, never used for matching").

A side flip is a 2× position error, and there is no `DiscrepancyCategory` to
report it under, so the fix is a design call for the owner of `reconcile/`.
Track AM owns `tests/property/` and does not edit packages. `strict=True` means
the moment somebody fixes it this test XPASSes and **fails the suite**, which is
the reminder to delete it.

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
