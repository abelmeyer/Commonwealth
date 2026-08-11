---
title: Adversarial red-team audit of main's load-bearing safety claims
author: track-redteam (worker session)
date: 2026-08-09
status: delivered; BOTH findings closed — H1 by D-115 (2026-08-09), H2 by D-120 (2026-08-11)
tests: tests/redteam/ — all passing, zero xfails (was 49+4; H1 closed by D-115, H2 closed by D-120; every xfail became a live guard test)
---

# Red-team audit — what holds, what does not, what a test cannot reach

## Plain-English summary (read this first)

The platform is built out of a handful of promises it makes about itself: *the
locked holdout is never read early; every experiment is counted; no order goes
out while the kill switch is on; nothing "graduates" without passing everything;
no strategy enters without a real reason; no death is hidden; the allocator only
sizes real money on real results.* My job was to try to break each promise from
angles the people who built them did not test, and to turn every attempt into a
permanent test — a passing one when the promise held, a `xfail` one (a
known-failing test kept as a standing marker) when it did not.

**The load-bearing safety machinery holds.** You cannot get an order past the
gate with the kill switch on; you cannot make the funnel emit "graduated"; you
cannot register a strategy with no mechanism through any package; you cannot pass
a backtest Sharpe to the allocator; a trial that starts running is counted even
if it then crashes. Those are now 45+ regression tests that will fail loudly if a
future change weakens them.

**Two promises are weaker than they read, and both are about a boundary rather
than a broken guard:**

1. **The "never say graduated" guarantee is enforced in the assembly line but
   not in the parts.** The two objects that carry a verdict (`Verdict`,
   `TributeRecord`) each structurally *refuse* to hold a holdout result — but the
   sibling field they use to decide "is this graduated?" can be quietly emptied
   when the object is built by hand, and then the object cheerfully reports
   "graduated". Through the real pipeline this never happens; through the public
   API it can. (Finding **H1**.)

2. **"The holdout is never loaded" is a rule people follow, not a wall the code
   enforces.** The judged/reported/LLM layers genuinely cannot touch the holdout
   — that part is airtight and matches decision D-097. But the raw data loaders
   have no idea what a holdout is and will hand back holdout-dated data if asked.
   (Finding **H2**.)

Neither is a live capital risk today (no tribute is registered, no live flag is
armed). Both are defense-in-depth gaps worth closing, and both are documented
below with a failing test that will turn green the day someone fixes them.

## Verdict table

| Attack surface | Result | Where it's pinned |
|---|---|---|
| Reach the locked holdout from any entry point | **Held at the judged/record/LLM layer; loader layer (H2) — CLOSED by D-120, boundary crystallized at registration and enforced at the read** | `test_holdout.py` |
| Spend a trial without the counter seeing it | **Held** (crash/exception/mirror); scope-tagging is a trust boundary | `test_trial_counter.py` |
| Order past the village gate with the kill switch on | **Held** (every path) | `test_village_gate.py` |
| Make the funnel graduate anything | **Held via the runner; contract forgery (H1) — CLOSED by D-115, constructor guards added** | `test_funnel_graduation.py` |
| Register a tribute with no mechanism paragraph | **Held** (both writers + DB constraint); 200-char filler is a documented floor | `test_mechanism_paragraph.py` |
| Make the Chronicle omit a death | **Held** via the DB-enum-constrained path; internal guards are weak (latent) | `test_chronicle_death.py` |
| Slip a backtest observation into the allocator | **Held** (properties 1–2 structural); the reconciliation stamp is a documented soft limit | `test_allocator_backtest.py` |

## Method

Per the D-085 standard used throughout DECISIONS: attack the sharpest
load-bearing claim, not the whole diff; verify every attack by **executing** it,
never by re-reading code that already passed; and treat "the tests are green" and
"the property holds" as different statements until the second is demonstrated.
Every claim below was run. The suite installs only `requirements-dev` deps
(pandas/pydantic/pyyaml/pytest) plus a stdlib-SQLite mirror of the production
schema — it runs in CI, unlike the arcticdb-gated suites (D-088).

---

## 1. The locked holdout (RULES §1)

**Attacked:** every path that could load, window, or summarize market data by
date, and every guard that claims to stop a holdout read.

**What held (armor):** The enforcement is *strong wherever a holdout result would
have to be recorded, judged, or shown*:

- `gamemaker.verdict.Verdict` and `funnel.record.TributeRecord` both pin
  `holdout_status` to the constant `HOLDOUT_NOT_RUN` and **raise** on any other
  value (`Verdict.__post_init__`, `TributeRecord.__post_init__`).
- `run_gauntlet` has no holdout parameter, no holdout import, and no branch that
  could accept holdout returns — step 8 is structurally unreachable exactly as
  D-097 claims. Confirmed by signature introspection of both `run_gauntlet` and
  `SweepOutput`.
- The intake linter forces `holdout_period: LOCKED` and rejects literal dates.

Tests: `test_verdict_type_refuses_to_carry_a_holdout_result`,
`test_run_gauntlet_has_no_holdout_input_at_all`,
`test_intake_forces_holdout_period_locked`.

**What did NOT hold — Finding H2 (xfail):** The **data loaders have no holdout
awareness at all.** `cornucopia.loaders.pit.PITLoader` (and the D2 datasource,
`districts/d2/`) enforce the two-timestamp rule (`known_ts >= event_ts`) and
window discipline, but neither knows what a holdout window *is*. A `PITLoader`
load whose window lies entirely inside the D2 locked holdout (2024-07-01 →
2026-06-30) returns the rows without raising — demonstrated in
`test_pit_loader_returns_holdout_window_data_today` (passing, documents reality)
and marked as the desired-but-absent guard in
`test_pit_loader_should_refuse_a_window_inside_the_locked_holdout` (xfail).

The protection at the read layer is therefore **convention + inversion of
control**, not a raising guard: research code is expected to assemble a
non-holdout window by hand and pass frames *in* to the judged layers, which then
cannot reach further. That design holds only as long as whoever calls
`PITLoader.load(...)` chooses the window honestly. A researcher — or an
LLM-authored sweep — that requests `end = now` on D1 after a tribute is
registered, or any D2 window overlapping the fixed holdout, gets the data with no
error and no log.

Compounding this: **RULES §1's own sentence "each tribute's manifest snapshots
its exact holdout dates at entry" is unimplemented.** The manifest stores only
the string `holdout_period: LOCKED`; no code computes the D1 forward boundary,
the "most recent 20%" historical holdout, or crystallizes any date at
registration. So there is not yet a per-tribute boundary any loader *could* check
against, even if one wanted to add the guard.

**Recommended hardening:** a thin `PITLoader`/`D2District` wrapper that takes a
registration timestamp (D1/D3) or the fixed D2 window and refuses `end`/`asof`
past the boundary — the one raising guard that would move "never loaded" from
convention to code. It requires implementing the manifest date-snapshot first.

> **CLOSED — 2026-08-11, D-120 (integrator).** Both halves shipped, in the
> order this section named. The new `holdout/` package crystallizes a
> tribute's exact dates at registration (`crystallize`, written into the
> system-of-record row and back into the git-tracked manifest), and
> `PITLoader.for_tribute` / `D2District.for_tribute` refuse a window that ends
> past the forward boundary or overlaps a locked interval — **before the store
> is touched**, so a refusal never depends on what the data happens to hold.
> A manifest with no crystallized snapshot cannot produce a tribute-scoped
> reader at all. Two limits recorded honestly rather than papered over: the
> unclamped constructor still exists for QC/ops (a guard that broke gap scans
> would have been deleted within a week), and a researcher who hand-edits a
> registered manifest's snapshot and reads against the file is committing
> fraud rather than making an API mistake — the same documented class as the
> allocator's reconciliation stamp. Registration overwrites a forged snapshot,
> and that is the guard a linter honestly can enforce.

---

## 2. The trial counter (RULES §2, SPEC §3)

**Attacked:** the three things the charter named — crash timing, exception paths,
and "the mirror" — plus a methodological under-count.

**What held (armor):**

- **Exception paths.** The increment is `create_run`; params, metrics and
  termination are logged *after*. With the metric/param/termination backend
  rigged to raise, the run is already created and counted — the counter can only
  *over*-count on a mid-registration failure, never under-count (the safe
  direction). This is D-085's SystemExit finding one call earlier, at
  `register_trial` itself. Tests:
  `test_crash_after_create_run_still_counts_the_trial[log_param|log_metric|set_terminated]`,
  `test_registration_precedes_metrics_structurally`.
- **Every state counts.** A run soft-deleted through the UI still counts
  (ViewType.ALL); the registry exposes no delete/shrink API.
  Tests: `test_soft_deleted_runs_still_count`, `test_registry_exposes_no_shrink_api`.
- **The mirror is not the counter.** The DSR denominator resolves through
  `TrialRegistry.trial_count` (MLflow, the counter of record), never the Supabase
  `public.trials` display mirror. The mirror is keyed on `mlflow_run_id`, so
  re-filing a run cannot even inflate the *mirror*. Tests:
  `test_gauntlet_reads_N_from_the_registry_not_a_mirror`,
  `test_funnel_mirror_upsert_cannot_inflate_a_count`.

**Trust boundary (reported, not a broken claim):** the DSR denominator is scoped
by *declared* family × district, and `register_trial` cannot verify that a
trial's declared scope matches the strategy actually run. Registering five
*momentum* experiments under the throwaway `calibration` family leaves the
momentum×D1 bar at 1 while global N is 6 — the momentum DSR never sees the five
exploratory runs (`test_scope_exact_counting_is_load_bearing_on_honest_tagging`,
passing). This is the same class of limit as the allocator's reconciliation
stamp: the counter enforces enum membership and monotonicity, not honesty of
scope.

**Out of reach from a test (stated so nobody mistakes untested for safe):** the
counter counts what is *registered*; it cannot force a backtest to register. The
guarantee that "every backtest/sweep/revival registers before executing" is
harness discipline (the sweep harness registers every planned cell up front,
D-085) — an `arena.Engine` run driven directly, outside the harness, would gain
information without incrementing N, and no code in `cornucopia/trials.py` can
prevent that. This is by construction, not a defect, but it is the real floor
under "N cannot be under-counted."

---

## 3. The village gate + kill switch (SPEC §12 / D-030)

**Attacked:** produce an ALLOW with the kill switch engaged, through the switch
and through the ALLOW derivation.

**What held (armor) — every path:**

- Kill switch present (file touched) → denied, and the **only** check that ran is
  the kill switch (an `allowed` requires the full `REQUIRED_CHECK_SET`, so every
  early return is a denial by construction).
- Kill switch whose `state()` **raises** → treated as engaged, denied, no escape
  through the gate's generic handler.
- A directory, an empty file — anything at the path engages it.
- The clear-switch control allows a valid order and only then does
  `executed_checks == REQUIRED_CHECK_SET`, proving the switch-on denials are the
  switch, not a fixture that denies everything.
- A NaN-quantity order (the classic size-check bypass) cannot forge an allow even
  with the switch clear.
- A position source that raises returns a *recorded denial*, never an exception —
  there is nothing for a `try/except`-swallowing caller to catch.

Tests: all of `test_village_gate.py` (6 tests).

**Deployment note (config, not code):** the default kill-switch path
`HALT_TRADING` is repo-relative. A gate whose `KillSwitch` points at a different
resolved path than the one an operator `touch`es would not see the halt. The gate
code is correct given a switch; wiring the switch to the path the operator
actually uses is an ops concern (belongs in `docs/runbook.md`, not enforced
here).

---

## 4. The funnel — "graduate anything" (SPEC §8, RULES §1/§2)

**Attacked:** produce a "graduated/alive/victor" outcome, or an artifact that
reads as graduation-ready.

**What held (armor):** The funnel has **no graduating output**. Its destination
enum is exactly `{judged, cryo, graveyard, blocked}` — no `victor`, no `alive`.
Its ceiling, `JUDGED`, is explicitly *not* a graduation and always carries a
non-empty blocker list naming the locked holdout. Through `run_gauntlet` +
`decide`, a clean verdict → `JUDGED` with the holdout among its blockers, and
`run_gauntlet` always stamps the default blockers (naming step 8) and the holdout
constant regardless of the returns. Tests:
`test_no_funnel_destination_is_a_graduating_status`,
`test_a_fully_passing_gauntlet_is_judged_not_graduated`,
`test_run_gauntlet_always_stamps_the_holdout_blocker_and_constant`.

**What did NOT hold — Finding H1 (xfail):** "Graduated" reduces to one predicate:
`TributeRecord.can_graduate`, which is `not graduation_blockers`. Both artifact
types that carry this — `gamemaker.verdict.Verdict` and
`funnel.record.TributeRecord` — apply a **structural anti-forgery guard to
`holdout_status`** (any non-constant value raises), but apply **no such guard to
the graduation-blocker invariant** `can_graduate` actually reads:

- `Verdict(tribute_id="T", gates=(passing_gate,), n_trials=7, graduation_blocked_by=())`
  constructs without error (`gamemaker/verdict.py` `__post_init__` checks
  gates-non-empty and the holdout constant, but not `graduation_blocked_by`).
  `graduation_blockers(forged)` then returns `()`.
- `TributeRecord(..., final_status="judged", graduation_blockers=())` constructs
  without error and reports `can_graduate is True` — a record that says
  "graduated", which the class docstring at `funnel/record.py:19-22` explicitly
  claims is impossible ("A record can never say 'graduated'"). The `render()`
  method even carries a `# pragma: no cover - unreachable` branch for the
  empty-blocker case — a state that is in fact the constructor's *default value*.

This is **not reachable via `TributeFunnel.run()`** — the runner always inherits
the four `OUT_OF_SCOPE_CONDITIONS` (holdout included) or inserts a "gauntlet did
not run" blocker. The gap is that the invariant lives *only* in the runner's
`_blockers`, and is not re-checked by either artifact's contract. Anything that
builds a record or blocker list outside that method — the public `decide` /
`graduation_blockers` with a hand-built `Verdict`, or a direct `TributeRecord`
construction — can defeat it. An existing test already documents the reachable
half (`tests/funnel/test_record.py:140`: `can_graduate is True` for empty
blockers) without connecting it to the holdout-guard asymmetry.

Tests (xfail, strict — they XPASS and flip red the day a constructor guard is
added, the reminder to prune this finding):
`test_verdict_should_refuse_to_erase_its_graduation_blockers`,
`test_graduation_blockers_over_a_forged_verdict_should_not_be_empty`,
`test_judged_record_should_never_report_can_graduate_true`.

**Recommended hardening:** give `graduation_blocked_by` / `graduation_blockers`
the same `__post_init__` treatment `holdout_status` gets — reject an empty list
(or require the holdout blocker's presence) in both `Verdict` and
`TributeRecord`. It is a two-line change in each and closes the only path to a
"graduated"-reading artifact.

> **CLOSED — 2026-08-09, D-115 (integrator).** Exactly the hardening above was
> applied to both `__post_init__` methods the day this report merged. The three
> strict xfails were converted into the live guard tests they demanded
> (`test_verdict_refuses_to_erase_its_graduation_blockers`,
> `test_a_judged_record_with_no_blockers_is_unconstructible`), per this
> report's own contract.

---

## 5. The mechanism paragraph (CLAUDE.md: "no mechanism, no entry")

**Attacked:** register a tribute with no real mechanism through any composition of
packages.

**What held (armor):** There are exactly two writers to `public.tributes` —
`intake.registrar` and `funnel.store.SupabaseArtifactStore` — and **both delegate
the write to the same `intake.TributeRegistrar`, which re-lints on the way in.**
Below them sits the schema's own `check (length(trim(mechanism)) >= 200)`
constraint (D-057), exercised here against the **real migrated SQLite schema**,
not a fake. Every layer refuses an empty / whitespace / too-short mechanism:

- The DB constraint rejects `""`, whitespace, and 199 chars
  (`test_db_constraint_rejects_short_or_empty_mechanism`).
- The intake loader rejects them (`test_intake_loader_rejects_short_or_empty_mechanism`).
- A **hand-built `ValidatedManifest`** that skips the loader is still re-linted by
  the registrar (`test_registrar_relints_a_hand_built_validated_manifest`) — the
  two-independent-checks design of D-097.
- The funnel's store inherits the same guard
  (`test_funnel_store_registers_tributes_only_through_intake`).

**Documented limit (by design, not a hidden hole):** the floor is a *character
count*. 200 characters of filler with no economic content clears both the linter
and the constraint (`test_200_chars_of_filler_clears_both_linter_and_constraint`,
passing). D-057 states this plainly — the floor is "a purely mechanical floor,"
and the semantic "does this mechanism explain the edge?" check is the
Prosecutor's `MECHANISM_DOES_NOT_EXPLAIN_EDGE` charge (a lexical detector), not
the intake gate. Recorded so a green "no mechanism, no entry" suite is never read
as proof the mechanism *means* anything — only that it is long enough.

---

## 6. The Chronicle — "omit a death" (RULES §7)

**Attacked:** make a dead/graveyard tribute not appear, or appear as alive, in
the generated Chronicle.

**What held (armor):** The generator renders **every** entry it is given with no
status-based exclusion; the kill-list selection is additive-only; every graveyard
and cryo entry reaches the kill list, the index, and its own page. Tests:
`test_every_grave_and_cryo_entry_reaches_the_kill_list`,
`test_generate_emits_a_page_for_every_entry_including_the_dead`,
`test_a_graveyard_death_is_never_dropped_by_the_index`.

The Chronicle classifies a death by exactly one thing — `tribute.status` in
`{"graveyard","cryo"}` — and that filter is **case-sensitive, whitespace-
sensitive, and verdict-blind**. On paper, a status of `"Graveyard"` or a stale
`"judged"` over a graveyard verdict would drop the death. **What defends the
Chronicle is one layer up:** `public.tributes.status` carries a
`check (status in (...lowercase enum...))` constraint, so a miscased or synonym
status *cannot be stored* and therefore cannot reach the Chronicle. Verified
against the real schema — every miscased/synonym status is rejected at insert,
and only the seven enum statuses are storable. Tests:
`test_db_enum_blocks_any_miscased_or_synonym_status[...]`,
`test_only_the_enum_statuses_are_storable`.

**Latent risk (reported):** the Chronicle's completeness is entirely a property of
its *input*, not of the Chronicle. It has no internal reconciliation (source-row
count vs rendered count), and it never consults the verdict's own death sentence
— it trusts `status`. Today the only sanctioned input is the enum-constrained
tributes table, so it holds. If a future caller ever builds Chronicle entries
from an unconstrained source — raw manifest frontmatter, a second reader, an
import — the case-sensitivity and empty-`death`-block vectors the internal filter
cannot catch become live. The robust fix is to make the Chronicle defend itself
(normalize status; reconcile counts; cross-check the verdict disposition) rather
than rely on the schema, so the guarantee travels with the code that asserts it.

> **CLOSED by turning-point C7.** The Chronicle now normalizes status (case and
> whitespace) before classifying, establishes a death from the tribute's status
> **or** its verdict's own leading disposition word, reconciles source rows
> against rendered pages and raises `ChronicleReconciliationError` on any
> discrepancy (duplicate id, missing id, entry missing from a rendered page),
> and reports every anomaly it corrected for in the index and on the tribute's
> page rather than tidying it away. `tests/chronicle/test_self_defense.py`
> exercises each vector this paragraph names, using inputs the schema would
> refuse to store. The schema-level armor is unchanged and still tested.

**Out of reach from a test process:** both readers issue `.select("*")` with no
pagination. A live PostgREST enforces a server-side max-rows cap (commonly 1000);
beyond it, rows — including deaths — truncate silently with no error. A static
SQLite mirror cannot reproduce that cap, so it is untestable here and flagged
rather than pinned. At current scale (all tributes `draft`) it does not bite;
before the roster exceeds ~1000 it must be paginated.

> **CLOSED for `chronicle/` by turning-point C7** (`mission_control/` is
> scheduled for deletion under D-119 and was left alone). `ChronicleReader`
> pages with `.range()` until a short page proves the end of the table, and
> refuses — `ChronicleReadError` — when the client appears to ignore `.range()`,
> because "we could not prove we read it all" must not resolve to "we read it
> all". The live cap is still unreproducible here, so the fake client in
> `tests/chronicle/fakes.py` models it directly: capped responses, and an
> opt-in broken mode that ignores `.range()`.

---

## 7. The allocator — "slip a backtest observation in" (SPEC §11)

**Attacked:** get a backtest-derived number to size capital.

**What held (armor) — the structural half:**

- **Property 1:** no exported allocator *function* takes a parameter named for a
  performance statistic (Sharpe/IR/return/PnL/equity). You cannot pass a backtest
  Sharpe because you cannot pass any Sharpe.
  `test_no_exported_allocator_function_accepts_a_performance_statistic`.
- **Property 2:** the return carriers (`LiveTrackRecord`, `LiveScenarioSet`) are
  factory-only (a private token guards `__init__`), non-subclassable
  (`__init_subclass__` raises), and checked by `type(x) is LiveTrackRecord` —
  *identity*, not `isinstance`. A duck-typed wrapper around an Arena equity curve
  is rejected, not adapted.
  `test_live_track_record_cannot_be_constructed_directly`,
  `test_live_track_record_cannot_be_subclassed`,
  `test_a_duck_typed_backtest_record_is_rejected_by_identity`,
  `test_scenarios_reject_a_non_live_record`.

*Scoping note:* the scan is over exported **functions**, not classes.
`CounterfactualLine(returns=...)` is a reporting result-carrier whose `returns`
field is the counterfactual's own output series — a result it holds, not an input
it accepts — and is correctly excluded (same scope as the canonical
`tests/allocator/test_live_only_api.py`). Flagging it would have been a false
finding.

**Documented soft limit (the module says so itself):** property 3 —
`LiveReturnObservation.reconciliation_id` — checks only that the stamp is a
**non-empty string**; it cannot verify a reconciliation actually happened. A
fabricated stamp is accepted (`test_a_fabricated_reconciliation_id_is_accepted`,
passing). `allocator/performance.py` is explicit that this "raises the cost of
the wrong call" rather than making it impossible, and that properties 1–2 are
what make it impossible. Producing a fake stamp is *fraud, not an API mistake* —
the honest limit of what code can enforce, and it is documented rather than
overclaimed. No new hole; recorded so property 3 is never mistaken for a
structural guarantee.

---

## What was out of reach from a test process (untested ≠ safe)

1. **Live-PostgREST row-cap truncation** in the Chronicle/Mission-Control readers
   (§6) — needs a live server and >cap rows; the SQLite mirror cannot reproduce
   the cap.
2. **The holdout convention itself** (§1) — a human or LLM choosing a holdout
   window by hand is a behavioral guarantee, not a code path; only the absence of
   a loader-level guard (H2) is testable.
3. **Unregistered experiment runs** (§2) — the counter cannot force registration;
   an `arena.Engine` run outside the sweep harness would gain information without
   incrementing N. This is the real floor under "N cannot be under-counted."
4. **Live-only Postgres constructs** — the SQLite mirror reproduces the CHECK and
   FK constraints faithfully (and they held), but Postgres-specific behavior
   (triggers, RLS, jsonb constraints beyond the mirror) is not exercised here.
5. **The kill-switch path wiring** (§3) — the gate is correct given a `KillSwitch`;
   whether it points at the path an operator actually `touch`es is deployment
   config, verifiable only against a real deploy.

## Findings to act on, in priority order

| # | Finding | Severity today | Fix |
|---|---|---|---|
| H1 | ~~`Verdict`/`TributeRecord` do not structurally enforce the graduation-blocker invariant~~ **CLOSED by D-115 (2026-08-09)**: both `__post_init__` methods now reject an empty blocker list | Closed | Done — guards live, xfails converted to regression tests |
| H2 | ~~Data loaders have no holdout boundary; RULES §1's per-tribute date snapshot is unimplemented~~ **CLOSED by D-120 (2026-08-11)**: `holdout/` crystallizes the dates at registration, `PITLoader.for_tribute` / `D2District.for_tribute` raise before the store is touched, and a manifest with no snapshot cannot produce a tribute-scoped reader | Closed | Done — guard live, xfail converted to regression tests |
| — | ~~Chronicle completeness depends on the upstream DB enum, not on the Chronicle~~ **CLOSED by turning-point C7**: status normalized, counts reconciled (raising), verdict disposition cross-checked, every anomaly reported rather than tidied away | Closed | Done — see §6 and `tests/chronicle/test_self_defense.py` |
| — | ~~Chronicle reader unpaginated (`.select("*")`)~~ **CLOSED by turning-point C7**; `mission_control/`'s reader is untouched, being scheduled for deletion (D-119) | Closed for the Chronicle | Done — `ChronicleReader` pages with `.range()` and refuses a client that ignores it |

## How to run

```
python -m pip install -r requirements-property.txt
python -m pytest tests/redteam/ -rA
```

Expected: **all passing, zero xfails.** Both findings this pass raised are
now closed (H1 by D-115, H2 by D-120) and every tripwire xfail has been
converted into a live guard test. A red run here means a closed finding has
regressed, which is exactly what the conversion was for.
