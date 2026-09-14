# Inbox entry — W2, Round 16: T-0007 bound; the universe is resolved at run time

For the integrator to fold into DECISIONS.md as the next D-number. Branch
`claude/w2-t0007-binding`, commit `5e5c659`. Written as a decision entry, not a
changelog: the "what changed" is in the commit message.

---

**D-xxx · 2026-09-14 · T-0007 (H7) is bound. `TributeBinding` may resolve its
universe at run time from a point-in-time membership table instead of
declaring it; District 2's registry and file-backed store are threaded through
`funnel.assembly.plan` by the binding, not by the CLI.**

Context: D-160 pre-registered H7 as T-0007 and left it deliberately unbound for
exactly one reason — `TributeBinding.symbols` was a frozen tuple that
`funnel/assembly.py` iterated and printed, and District 2's universe is
point-in-time, thousands of names deep, and machine-local by licence (D-142).
Freezing a name list into the binding would have misstated the tribute (the
pre-registration says `crsp_common_shares`, not "these 500 tickers") and
defeated `districts/d2/universe_loader.py`, whose whole purpose is that the
name set is read from a survivorship-safe table rather than typed. This entry
records how that was resolved and the three smaller choices it forced.

**Choice 1 — the universe is a resolver, pinned to the run's data end, and
`symbols` is a cached property over it.** Options: (a) a zero-argument
`symbol_resolver` on the binding, called once and cached — the design the
round brief suggested; (b) the same, but the resolver takes the run's data end
and the binding is *pinned* to a date before it is resolved; (c) a `symbols()`
method taking a date, with every caller in `assembly.py` changed to pass one.
Chose (b). The reason over (a) is that "listed at which date?" is not a detail
the binding can settle for itself: the bar panel was pulled for the names open
at the pull's `--end`, and the run's `--data-end` is the operator's choice, so
the honest set is the names listed at the date the run actually reads to.
`TributeBinding.at(asof)` returns a *copy* with `universe_asof` set
(`dataclasses.replace`; the frozen dataclass is never mutated) and the
`functools.cached_property` starts empty on that copy, so the run's binding
resolves once and the shipped template is never resolved at all — the tests
pin both. Rejected (c) because it would have put a date argument on four call
sites for the benefit of one district and made `describe()` re-resolve. The
default when no date is pinned is `bars_loader.RESEARCH_END`, the last session
before D2's locked holdout, which is the default the pull itself uses.

**Choice 2 — a binding declares its symbols OR resolves them, never both,
never neither, and nothing about a binding reads `data/` at import.**
`__post_init__` refuses a binding with both `declared_symbols` and a resolver,
or with neither. `d2_universe_symbols` imports the D2 loaders *inside the
function*, so `funnel.bindings` — and therefore `python -m funnel.run --help`,
CI, and the home node — imports on a machine that has never held a CRSP row.
The first thing that can fail is resolution, at step 6 of `plan()`'s refusal
order, and it fails with `universe_loader.read_table`'s own message naming the
loader command; `plan()` re-raises it as `DataUnavailable` so the CLI reports
NO DATA rather than a traceback. The manifest-mismatch message in
`check_manifest` used to print the symbols; it now prints "resolved at run
time from the point-in-time universe" without resolving, because that error
can be raised on a machine with no table.

**Choice 3 — the binding names its registry and its store; the CLI no longer
builds the store before it knows the tribute.** `funnel/data.py` hard-coded
the recorder's registry through `PITLoader.for_tribute`'s default, and
`funnel/run.py` built the recorder's `LazyStore` before calling `plan()`, i.e.
before anything knew whether the tribute was a District 1 or a District 2 one.
Options: (a) a `--d2` flag or district switch in `run.py`; (b) register
`d2_daily_bars` in the recorder's registry (rejected in D-160: the nightly
audit would report an equities feed as permanently silent); (c) two optional
fields on the binding — `schemas` (the registry the loader validates against,
`None` = the recorder's) and `store_factory` (`() -> store`, called at run
time only) — and `plan()` chooses: injected store > the binding's own > the
recorder's store at `arctic_uri`, opened lazily as before. Chose (c): the
binding is already "the only place a tribute id maps onto Python", and *which
data this tribute reads* is exactly that kind of fact. `--arctic-uri` on a
tribute whose binding supplies its own store is refused, not ignored. T-0002
sets neither field and its path is byte-for-byte what it was; the assembly,
data, CLI and holdout tests that exercise it are unchanged and green.

**What the grid is, and that it is large.** Registered params quoted verbatim
from the manifest: `lookback 5`, `baseline_window 60`, `move_threshold 0.05`,
`volume_ratio_max 1.0`, `hold 5`. Integer axes `lookback`, `baseline_window`,
`hold`. The ±50% surface at three steps gives `lookback` and `hold` ∈ {2, 5,
8} (2.5 and 7.5 round to distinct integers; `lookback=2` clears the strategy's
`>= 2` floor), `baseline_window` ∈ {30, 60, 90}, `move_threshold` ∈ {0.025,
0.05, 0.075}, `volume_ratio_max` ∈ {0.5, 1.0, 1.5}: **243 distinct cells, so
243 trials against the `reversal`/`D2` counter the moment a real run
happens.** That is 3⁵, the pre-registered SPEC §8 step-6 surface applied to a
five-parameter manifest, and this module does not get to shrink it. It is
stated here so the number is a recorded fact before the run rather than a
surprise at the confirmation prompt. Nothing in this branch runs, registers,
or spends anything: `python -m funnel.run` and `python -m intake.register`
were never invoked, and the manifest still says `status: draft`.

**Printing.** `describe()` prints a resolved universe as a count plus the
first six names, summarises per-feed rows past six feeds, and reports symbols
without a reference price as one line rather than one per name; the
`resolve_feeds` refusal caps its three name lists at ten. Over a 300-name
synthetic panel the plan is under 80 lines.

**Left open, deliberately (not this binding's to decide):**

1. *Costs.* `RunPlan.cost_model()` prices fills from
   `costs.aggregate.DEFAULT_ASSET_PARAMS`, which holds Kraken's three spot
   pairs and no equity. A real T-0007 run therefore stops at
   `sweep_runner()` with the existing RULES §3 refusal ("no calibrated
   parameters … never measured or guessed") — after `plan()` and the dry
   run succeed, before any trial is registered. Wiring D2's cost model
   (`districts.d2.costs.D2CostModel`, borrow included) into the sweep is a
   RULES §3 decision for the integrator/operator, and reference prices for
   daily bars (median close?) are part of it.
2. *Which date the universe is listed at.* Chosen as the run's data end
   (Choice 1). A stricter reading — "every name listed at any point in the
   window" — would include names delisted mid-window, whose bars the panel
   does not hold unless it was pulled that way. The current choice matches
   what `bars_loader` pulls; changing both together is a D2 data decision.
3. The five-name illustrative fixture `config/d2_universe.yaml` is not used
   by the binding and never will be: `from_store` is the only path.

Tests: 531 passed / 1 skipped in `tests/funnel tests/tributes
tests/districts tests/lookahead` (506 before; 25 new — 12 in
`test_gauntlet_bindings.py`, 13 in the new `test_gauntlet_d2.py`), plus the
49 funnel-dependent tests under `tests/redteam` and `tests/tools`.
