---
title: Adversarial red-team audit II — the seven packages that merged unreviewed
author: track-redteam-ii (worker session)
date: 2026-08-11
status: delivered
scope: llmclients/, allocator/pod.py+turnover.py, bench/, paper/, factors/, observatory/memo*
tests: tests/redteam_ii/ — 57 passed, 21 xfailed (strict)
predecessor: docs/redteam-report.md (pass I, 2026-08-09)
---

# Red-team audit II — what the new packages promise, and what they enforce

## Plain-English summary (read this first)

Pass I attacked the platform's oldest safety promises and found them mostly
solid. Since then seven packages merged with no adversarial review, and they
carry four new promises: *the API key can never escape the LLM client; a live
API call is impossible unless a flag is set; the pod optimizer can never trade
for free; a Bench record is evidence that cannot be curated; and no number in
the paper is ever hand-written.*

**Three of those promises are weaker than they read, and one of them is
currently false in the ordinary case rather than the adversarial one.**

1. **The pod optimizer can be made to trade for free by filling in a
   parameters table.** The code checks that the cost parameters are the Arena's
   own *type* — and that check works. But the type carries no provenance at
   runtime: it is an ordinary data record whose numbers anyone can set. A table
   of legally-typed parameters with a hair-thin spread and no fees prices a
   rebalance at roughly one trillionth of the real cost, and the optimizer then
   churns 63% of the book where the honest cost model refuses to trade at all.
   No forgery, no trickery, no subclass — just a filled-in form. Worse and more
   likely: the penalty is sampled at a book size (NAV) that the optimizer never
   sees, so a stale or mistyped NAV silently under-charges trading — pricing a
   $1B book as a $1M one under-charges a 20% rebalance by 8.4×, and nothing can
   detect it. (Findings **A1**, **A3**.)

2. **A Bench record can be curated three different ways, and nothing looks.**
   The journal is hash-chained so tampering is *detectable* — but no code on the
   evidence path ever checks the chain. Editing one losing day turns a proposed
   Graveyard exit into "keep shadow-trading", in silence. The journal refuses
   back-filling through its front door and then hands out the back door as a
   public attribute: one prepended favourable day turns a proposed death into
   "re-promotion supported", with an intact chain and a record that reports
   itself complete. And a record simply cut short at either end has no gap to
   find, so dropping the worst day leaves something that says "complete: True".
   (Findings **B1**, **B2**, **B3**.)

3. **The paper's "no hand-written numbers" check tests for a pipe character.**
   Five routes carry a fabricated Sharpe into the rendered results section: a
   Markdown table written without leading pipes, an HTML table, a sentence, an
   image caption, and a new section file. The kill list can also be commented
   out of the paper while the build reports it spliced exactly once.
   (Findings **P1**, **P2**, **P3**.)

4. **The LLM client's key is safe on the object and unsafe in a stack trace.**
   Nothing on the client can leak it — no repr, no pickle, no exception
   message; that half is airtight. But the key is a live local variable in two
   frames of the traceback every network failure carries, so any error reporter
   that captures frame locals prints it in full. And the "no live calls without
   the flag" gate lives in one factory function, while the class it builds is
   exported: constructing it directly POSTs to the API with the key attached
   and the flag unset. (Findings **R1**, **R2**.)

None of this is a live-capital risk today: no tribute is registered, no pod is
funded, no live flag is armed, and the paper has no results to publish. All of
it is defense-in-depth that will be load-bearing the moment those change — and
A1/A3 in particular become capital-sizing errors the day a pod is funded.

## Verdict table

| Attack surface | Result | Where it's pinned |
|---|---|---|
| Extract the API key from the client object | **Held** (repr/vars/pickle/deepcopy/exception args/HTTP body) | `test_llmclients_credential.py` |
| Extract the API key from a crash report | **NOT held (R1)** — live local in two traceback frames | `test_llmclients_credential.py` |
| Reach a live API call with the flag off | **NOT held (R2)** — `build_client` refuses; the exported class does not | `test_llmclients_live_gate.py` |
| Spend a completion without a ledger row | **NOT held (R3a–R3d)** — four ways | `test_llmclients_spend.py` |
| Make the turnover penalty charge nothing | **NOT held (A1)** — legally typed, caller-filled params | `test_allocator_turnover_cost.py` |
| Under-charge turnover via the wrong book size | **NOT held (A3)** — the optimizer never sees NAV | `test_allocator_turnover_cost.py` |
| Break the gross/net/per-name caps | **Held** (unbounded alpha, zero risk aversion) | `test_allocator_turnover_cost.py` |
| Pass a hand-typed bps or a duck-typed cost curve | **Held** (identity check, subclass refused, factory-only) | `test_allocator_turnover_cost.py` |
| Manufacture a favourable Bench record | **NOT held (B1/B2/B3)** — edit, back-fill, truncate | `test_bench_evidence.py` |
| Replay a Bench day twice | **Held** — refused even when written past the journal | `test_bench_evidence.py` |
| Read a gate-denied day as a flat day | **Partly held (B4)** — visible per row, counted as evidence in aggregate | `test_bench_evidence.py` |
| Make an exit proposal read as a consequence | **Held** — `applied: False`, human required, no approver-free record | `test_bench_evidence.py` |
| Hand-write a number into a results section | **NOT held (P1/P2)** — five routes | `test_paper_honesty.py` |
| Silently omit a required Chronicle page | **Held against deletion/duplication; NOT held against comment-wrapping (P3)** | `test_paper_honesty.py` |
| Report repackaged beta as alpha | **NOT held (F1/F2/F3)** — the caller picks the panel and the threshold | `test_factors_and_memo_provenance.py` |
| Present a proposed tilt as an applied one | **Held** — PROPOSALS ONLY, regime-tilt stage only, no fabricated gauges | `test_factors_and_memo_provenance.py` |

## Method

Per D-085 and pass I: attack the sharpest load-bearing claim, not the whole
diff; verify by **executing**, never by re-reading code that already passed;
treat "the tests are green" and "the property holds" as different statements
until the second is demonstrated. Every claim below was run. Each attack is now
a permanent test — passing where the claim held (armor), a **strict** xfail
naming the defect where it did not, so the test flips red the day someone fixes
it and the finding gets pruned from this report.

Two safety nets are wired into `tests/redteam_ii/conftest.py`, because several
tests deliberately drive code whose whole point is touching the outside world:
`urllib.request.urlopen` is blocked for the entire package (the live-gate test
installs a recorder on top and observes the attempt rather than making it), and
the committed `ledger/` directory is fingerprinted before and after every test.

---

## 1. `llmclients/` — the credential surface

### 1a. The key on the object: held

The module's central claim — the key is read per call, never assigned to
`self` — is true and is now armor. After a successful completion the key is
absent from `repr(client)`, `vars(client)`, `client.__dict__`, a deep copy, and
any pickle (the client is in fact unpicklable, a stronger answer). It is absent
from every exception message: `LlmTransportError` carries only a connection
reason, `LlmHttpError` only a status plus at most 300 characters of the API's
own error text, so even a hostile endpoint cannot use the error path to echo
back something it does not already have. A missing key raises `LlmConfigError`
before any transport is touched. Importing the package opens nothing.

Tests: `test_the_key_is_not_on_the_object_after_a_successful_call`,
`test_the_key_does_not_survive_a_pickle`,
`test_the_key_is_not_in_any_exception_message`,
`test_an_http_error_body_cannot_be_used_to_echo_the_key_back`,
`test_a_missing_key_raises_before_any_transport_is_touched`.

### 1b. Finding R1 — the key IS in the crash dump

`llmclients/errors.py` states: "The API key is never an argument to any of
these constructors, so it cannot leak through a traceback, a log handler that
prints exceptions, or a crash report." The first clause is true; the conclusion
does not follow. `complete()` binds `api_key` as a local and passes it to
`_send_with_retries`, which builds a `headers` dict from it. Both frames are on
the traceback of every transport failure and every exhausted retry, and the
traceback travels with the exception:

```
KEY REACHABLE FROM TRACEBACK FRAMES:
  ('complete', 'api_key'), ('_send_with_retries', 'api_key'),
  ('_send_with_retries', 'headers')
```

`traceback.TracebackException(..., capture_locals=True)` renders
`api_key = 'sk-ant-...'` verbatim — and that is not an exotic call: it is what
`cgitb`, `pytest --showlocals`, Sentry, and `rich`'s `show_locals` tracebacks
all do. The docstring's hedge ("between calls") is doing more work than a
reader will notice.

Pinned by `test_the_key_is_reachable_from_the_frame_locals_of_a_transport_failure`
(passing — the evidence) plus two strict xfails,
`test_a_locals_capturing_crash_report_should_not_contain_the_key` and
`test_the_key_should_not_survive_into_a_retry_exhaustion_report`.

**Recommended hardening:** wrap the key in a small type whose `__repr__` and
`__str__` return `"<redacted>"` and which yields the real value only to the
header construction, or build the header dict inline in the transport call so
it is never a named local. Either is a few lines.

### 1c. Finding R2 — the live gate is advisory

`build_client` refuses without `LLMCLIENTS_LIVE_ENABLED=true`, and that refusal
works (armor: `test_build_client_refuses_with_the_flag_off`). Its message says
"llmclients ships no client-construction path that bypasses this". It ships
exactly one: `AnthropicClient`, exported in `__all__`, whose constructor checks
nothing and whose default transport is the real one. Executed with the flag
unset and `urlopen` replaced by a recorder:

```
live_enabled: False
build_client refused: LlmDisabledError
transport is urllib_transport: True
completion returned: live
NETWORK CALLS ATTEMPTED WITH FLAG OFF: 1
  -> POST https://api.anthropic.com/v1/messages timeout 30.0 | key header present: True
```

This matters because the package's whole reason to exist is being wired into
`audits`/`mentors`/`prosecutor` by *some other track*, and the obvious way to
wire an adapter in is to construct the adapter. Pinned as strict xfails:
`test_a_direct_construction_should_not_reach_the_network_with_the_flag_off`,
`test_the_package_should_export_no_construction_path_that_skips_the_gate`.

**Recommended hardening:** consult `live_enabled` inside `complete()` (or in
`__init__` when no transport was injected) so the gate travels with the
capability rather than with one factory function.

### 1d. Finding R3 — four ways a completion's spend goes unrecorded

The honest path works: a normal completion writes one row the Bursar parses at
the right amount, the ledger only ever appends, and a disk failure does not
destroy the answer (armor). Four ways it does not:

| # | Route | Effect |
|---|---|---|
| R3a | Response carries no `usage` block | 5,000 characters of billed output, **no row at all**, no warning |
| R3b | Model absent from the sticker table (and the model id is env-settable, `LLMCLIENTS_*_MODEL`) | 1.8M tokens recorded as `est. 0.0000` |
| R3c | Model id contains `\|` — the ledger's column delimiter, unescaped | $30 of spend becomes a row the Bursar **drops** as malformed |
| R3d | A non-numeric `usage` value | `ValueError` escapes `complete()` **after** the API was billed — the exact failure the `except OSError` guard was written to prevent |

R3a and R3d are the two directions of the same design gap: spend tracking is
guarded against one failure mode (`OSError`) and open to the others. R3c is the
same family as the memo-table injection in §5 — a delimited record built by
string interpolation with only some fields escaped.

Also recorded (passing, not a defect): the spend row carries no request id, run
id or idempotency key, so a retried batch double-counts and a hand-typed row is
indistinguishable from a recorded one. The Bursar sums what it finds.

Tests: `test_llmclients_spend.py` (5 armor, 4 strict xfails).

---

## 2. `allocator/turnover.py` + `pod.py` — capital sizing

### What held (armor)

The type wall is real and every direct assault on it fails:

- `TurnoverPenalty` cannot be constructed without the factory token.
- A params table holding a bps number, a dict, or a duck-typed object with the
  right attributes is refused.
- **A subclass of `AssetCostParams` is refused** — `type(x) is`, not
  `isinstance`, the same doctrine as the live-evidence carriers.
- A cost model with negative fees ("pays you to trade") refuses to build.
- The optimizer refuses a penalty whose sampled span cannot cover the largest
  trade its own constraints permit, and refuses anything that is not a
  `TurnoverPenalty`.
- The chord interpolant never under-charges the cost model between knots
  (checked at six off-knot points per asset).
- Gross, net and per-name caps hold against a 5.0-alpha, zero-risk-aversion
  run: gross ≤ 1 + 7e-11, |w| ≤ 0.4 + 3e-9. Solver dust, not a breach.
- **The penalty is live.** Under the Arena's own parameters the optimizer
  declines to rebalance at all (turnover 0.0000) — the cost model is not
  decorative.

### Finding A1 — the type is checked, the numbers are not

`allocator/turnover.py` claims "the only way to change what turnover costs is
to change the cost model's own parameter type, with its provenance discipline
attached". `AssetCostParams` is a frozen dataclass whose only runtime
validation is that `tod_spread_mult` has 24 entries. The provenance discipline
lives entirely in its docstring and in RULES §3 — neither of which executes.

```
honest cost of a 20% rebalance: 1.647e-03 of NAV
ATTACK1 cost of a 20% rebalance: 1.000e-14   (ratio 6.1e-12)
type check passes: True
```

End to end through the optimizer, same alphas, same Σ, same previous weights:

```
HONEST              -> turnover 0.0000  gross 0.700  weights {BTC 0.30, ETH 0.30, SOL -0.10}
FREE-TRADING PARAMS -> turnover 0.6319  gross 0.508  weights {BTC 0.29, ETH -0.18, SOL 0.04}
```

63% of NAV churned, ETH flipped from +30% to −18%, where the real cost model
says "do not trade". Pinned:
`test_legally_typed_params_price_a_rebalance_at_a_trillionth_of_the_real_cost`
(passing evidence) and
`test_a_hand_filled_params_table_should_not_be_able_to_zero_the_turnover_cost`
(strict xfail).

**Recommended hardening:** the identity check should be a *provenance* check —
accept only params reachable from `costs.aggregate`'s published table (equality
against `DEFAULT_ASSET_PARAMS`, or a factory token on `AssetCostParams` itself
so a hand-built one cannot exist), with any deviation requiring a dated RULES
§3 amendment. This is the same move D-115 made for the graduation blockers:
move the invariant from the docstring into `__post_init__`.

### Finding A2 — the validated table is not the sampled table

Structural, and one line to fix. The factory validates `dict(table).items()`
but then samples with `params=table` — the original mapping object, not the
validated copy — and finally stores a *third* read, `dict(table)`. A mapping
whose `__getitem__` answers the validator honestly and the sampler cheaply is
accepted. Contrived on its own; it matters because it means any future
provenance check (the A1 fix) would be checking a different object than the one
that sets the price. Pinned:
`test_the_validated_table_and_the_sampled_table_should_be_the_same_object`.

### Finding A3 — the optimizer never learns the book size

This is the one that does not need an adversary. Impact is non-linear in
absolute trade size, so the penalty must know the pod's NAV — and it takes NAV
as a plain argument at sampling time. `pod_optimizer_weights` has no NAV
parameter at all, so it cannot check that the penalty in front of it was
sampled for the book it is sizing.

```
nav=1,000,000,000  cost of a 20%-of-NAV trade = 9.093e-03 of NAV
nav=    1,000,000  cost of a 20%-of-NAV trade = 1.082e-03 of NAV      (8.4x cheaper)
```

A stale penalty, a typo, or a pod that grew between rebalances all produce a
silently cost-flattered optimizer. Pinned:
`test_the_optimizer_should_reject_a_penalty_sampled_at_a_different_nav`.

**Recommended hardening:** `pod_optimizer_weights(..., nav_usd=...)` required,
compared against `turnover.nav_usd`, refusing on mismatch. Cheap, and it closes
the most probable version of "the optimizer became a cost-free maximizer".

---

## 3. `bench/` — evidence integrity

### What held (armor)

- The row's arithmetic identities are enforced at construction; a record that
  does not add up is not writable.
- Derived fields are recomputed on read: a `net_pnl` edited to disagree with
  its components raises "altered after it was written".
- The journal refuses a duplicate day and a back-filled day through `append()`.
- **A replayed day is caught even when it was written past the journal**:
  `shadow_performance` refuses a repeated date outright.
- An interior day dropped from the record shows up as `missing_days = 1`,
  `complete = False`, and the review returns `insufficient_evidence`.
- A duck-typed "day" cannot reach a performance figure — `shadow_performance`
  type-checks every element.
- An exit proposal reads as a proposal: `applied: False`,
  `requires_human_decision: True`, headline "PROPOSED (not applied)", and
  `to_death_record()` cannot be called without a named approver.
- A wholly gate-denied day is fully legible on its own row (`traded = False`,
  `gate_denials = 4`, `blocked_orders = 4`).

### Finding B1 — the chain is checked by nobody

`ShadowJournal.days()` reads through `AuditLedger.read_records()`, which parses
lines and does not verify hashes. `verify()` exists, is correct, and — grepping
the whole repository — is called from exactly one place, `mission_control`, for
a different ledger. Nothing in `bench/`, `paper/`, `chronicle/` or `tools/`
calls it.

Executed: five recorded days, one losing day edited in place with its derived
field kept consistent.

```
TRUE record  : 5d 2026-07-01..2026-07-05, net -381.00, Sharpe -0.421  -> exit_proposed
TAMPERED     : 5d 2026-07-01..2026-07-05, net  +28.00, Sharpe  0.917  -> continue_shadow
verify() would have said: False  "record at seq 3 was modified after it was written"
append after tamper: ACCEPTED (the chain keeps growing over the forged record)
```

The last line matters: `AuditLedger._tail()` re-hashes only the *final* record
before appending, so an edit anywhere but the tail leaves the journal writable
and the forgery never announces itself. Tamper-evidence that nothing reads is
tamper-evidence in name only. Pinned:
`test_a_hand_edited_day_is_consumed_without_complaint` (passing evidence) and
`test_reading_a_tampered_journal_should_refuse_rather_than_return_days`.

### Finding B2 — the back door is a public property

`ShadowJournal.append()` refuses a back-fill with a good speech about curation.
`ShadowJournal.ledger` returns the underlying `AuditLedger`, which does not.
One prepended favourable day, written through the journal's own attribute:

```
TRUE   : 5d 2026-07-01..2026-07-05, net -400.00  -> exit_proposed
FORGED : 6d 2026-06-30..2026-07-05, net +500.00  -> re_promotion_supported
         missing_days 0 | complete True | chain ok True
```

A proposed death becomes supported re-promotion, the record calls itself
complete, and the hash chain is **valid** — because the chain proves "not
edited after the fact", never "produced by the runner". Pinned:
`test_the_back_fill_refusal_should_not_be_bypassable_through_journal_ledger`.

### Finding B3 — a record is only self-describing in its interior

`missing_days` is computed from the record's own first and last date, so
truncation at either end leaves nothing to detect:

```
FULL    : 5d 2026-07-01..2026-07-05, net -381.00, complete True -> exit_proposed
TRIMMED : 4d 2026-07-01..2026-07-04, net  +19.00, complete True -> continue_shadow
MID-DROP: missing_days 1, complete False          -> insufficient_evidence
```

Dropping the worst day is free; dropping a middle day is caught. Pinned:
`test_a_record_truncated_at_its_end_should_not_report_itself_complete`.

**Recommended hardening for B1–B3, together:** `days()` should verify the chain
and refuse a broken one; the ledger should not be publicly reachable from the
journal (or reads should re-apply the ordering rules); and `ShadowPerformance`
should carry the bench-entry date and the review date so the span can be
reconciled against the period the tribute was actually on the Bench. All three
are the same underlying shape: *the record's completeness is asserted by the
record itself, with no external reference point.*

### Finding B4 — a gate-denied day is not a flat day, except when counting

The per-row distinction is preserved and the pooled `blocked_rate` blocker is
real. But `ShadowPerformance` has no `denied_days` field: a day on which the
gate denied every order enters the P&L series as `0.0`, is counted in
`flat_days`, and — decisively — counts toward `min_shadow_days`.

```
3 real trading days only                  -> insufficient_evidence
3 real + 9 fully gate-denied days (12d)   -> exit_proposed, proposal filed
   proposal's own evidence block: days = 12, complete = True
   days on which the strategy could actually trade: 3
```

Nine days of a stuck kill switch converted "not enough evidence" into a filed
Graveyard proposal resting on three days of trading. The module's own thesis —
"the difference between 'the strategy lost money' and 'the strategy never got
to trade' is the whole difference between evidence and noise" — is defeated by
its own day counter. The only defense is `max_blocked_rate`, a pooled average
the operator must have set tightly enough. Pinned:
`test_gate_denied_days_should_not_count_toward_the_minimum_evidence_bar`.

---

## 4. `paper/` — the honesty contract

### What held (armor)

- A pipe-prefixed table row in any of the three results-designated sections
  fails the build, including when indented.
- Deleting any required Chronicle marker fails the build; duplicating one fails
  the build; an unknown marker fails the build.
- A death routed through the generated path reaches the paper intact.

### Finding P1 — the check tests for a pipe, not for a number

Every one of these carried a fabricated `3.10` into the rendered results
section:

| Route | Build |
|---|---|
| GFM table written without leading pipes (`metric \| value` / `--- \| ---`) | **passed** |
| HTML `<table>` | **passed** |
| A sentence ("a deflated Sharpe of 3.10") | **passed** |
| An image caption | **passed** |
| Pipe-prefixed Markdown table | refused |

The first is the sharpest: it *is* a Markdown table, rendered as a table by
GitHub and Obsidian, and the module claims a Markdown table in these sections
fails the build. Pinned:
`test_a_number_smuggled_into_a_results_section_reaches_the_paper[4 routes]`
(passing evidence) and
`test_a_results_section_should_not_be_able_to_carry_a_hand_written_number`.

### Finding P2 — results sections are designated by filename

`GENERATED_SECTIONS` is a hardcoded tuple of three filenames while
`load_sections()` globs `*.md`. A new `11_more_results.md` — even one carrying
`status: generated` in its own frontmatter — is not results-designated, and a
hand-written pipe table in it builds cleanly. Renaming a section has the same
effect. Pinned:
`test_a_new_results_section_should_inherit_the_no_hand_written_table_rule`.

**Recommended hardening:** designate by frontmatter (`status: generated`), which
the sections already carry, rather than by a list that a new file silently
opts out of.

### Finding P3 — the marker counter counts uses, not visibility

Wrapping a required marker in an outer HTML comment splices the whole page
inside that comment. The build reports the marker used exactly once; the reader
sees nothing. Executed with a real graveyard tribute, `T-0003` ends up inside
the comment region — a kill list that is present in the file and invisible in
the document, which is precisely the outcome RULES §7's marker check exists to
prevent. Pinned:
`test_a_required_page_cannot_be_commented_out_of_the_rendered_paper`.

### Documented limit (not a defect): N is typed by a human

`--n-trials` is required with `--from-supabase` so nobody guesses, and the
module is explicit that the count belongs to MLflow. But nothing verifies it,
and it is the denominator the paper's deflation story rests on: `render_paper((),
1)` and `render_paper((), 9999)` both render happily. Same class as the
allocator's reconciliation stamp (pass I §7) — raising the cost of a wrong call
rather than making it impossible; producing a false N is fraud, not an API
mistake. Recorded so a green paper suite is never read as proof the trial count
in the paper is the trial count in MLflow.
(`test_the_trial_counter_in_the_paper_is_whatever_the_caller_typed`.)

---

## 5. `factors/` and `observatory/memo*`

### What held (armor)

`observatory` is the cleanest package in this audit. Tilt rows are headed
**PROPOSALS ONLY** with "nothing here has moved capital" in the body; the
adapter deliberately reads the regime-tilt stage rather than the final,
ladder-adjusted weights, so a memo section titled "proposals" structurally
cannot report an applied weight; and a revival-predicate gauge with no usable
reading reports `None`, never `0.0`.

`factors.attribution` holds where it is pointed correctly: a pure factor bet
against a panel containing that factor is flagged `is_repackaged_beta = True`
with R² > 0.99 and the right loading, and the bookkeeping identity (alpha ×
periods + factor contributions + residual = total return) closes to 1e-9. It
refuses to fit with fewer than K + 2 aligned periods.

### Findings F1–F3 — the flag is only as honest as the caller

- **F1.** The regression uses whatever panel it is handed. The same return
  series — 3× momentum plus noise — reports `is_repackaged_beta = True` against
  the full panel and `False` (R² < 0.05) against a value-only panel. SPEC §11's
  "alpha that is repackaged beta is reported as such" therefore depends on a
  choice made at the call site and not recorded on the result.
- **F2.** The threshold that decides the flag is an ordinary keyword. Passing
  `1.01` disarms it permanently and leaves no trace — compare `bench.ExitPolicy`,
  which refuses to exist without an author and a date on every number.
- **F3.** A constant return series gives `ss_tot == 0`, R² = NaN, and
  `is_repackaged_beta = False` — "not repackaged beta" asserted from a fit that
  could not be evaluated. It should be unknown, not False.

### Documented limit (not a defect): no provenance wall

`allocator.performance` makes a backtest observation structurally unusable
(factory-only carriers, identity checks — pass I §7). `factors` has no
equivalent: any float series attributes, and `AttributionResult` carries no
provenance or reconciliation field, so an attribution built from an Arena
equity curve is indistinguishable in the artifact from one built from realized
fills. Recorded so a green factors suite is never read as evidence that an
attribution is about live money.
(`test_attribution_accepts_a_backtest_series_as_readily_as_a_live_one`.)

---

## What was out of reach from a test process (untested ≠ safe)

1. **A real API call.** Every `llmclients` test injects a transport or replaces
   `urlopen`. R2 proves the *code path* reaches the real transport with the key
   attached; it does not prove Anthropic accepts the request. Nobody should
   close that gap by trying.
2. **Concurrent ledger appends.** `record_usage` opens in append mode and writes
   one short row, which is effectively atomic on POSIX — but two processes
   racing, or a filesystem without `O_APPEND` semantics (a network mount), was
   not exercised. Same for `AuditLedger` under genuine multi-process load.
3. **Whether the Bench runner produces the records these attacks forged.**
   `bench/shadow.py` (663 lines) and its event stream are out of this session's
   territory. Every attack here operates on the record layer — which is what
   `performance` and `exit` consume — so a defect *inside* the runner (a day
   that silently records the wrong marks, an event stream that skips a session)
   is neither confirmed nor excluded here.
4. **The rendered paper as a document.** The tests read the Markdown string. How
   Obsidian, Pandoc or GitHub renders a no-leading-pipe table or a nested HTML
   comment is renderer-dependent; P1 and P3 are argued from the Markdown spec
   and from what the build claims to prevent, not from a screenshot.
5. **cvxpy solver behavior at scale.** The cap tests use three assets and the
   default solver (D-088: cvxpy suites run by hand). Gross overshoot was 7e-11
   there; a larger, worse-conditioned program with a looser tolerance was not
   tested, and there is **no post-solve feasibility assertion** in
   `pod_optimizer_weights` — the returned weights are whatever the solver said.
6. **Whether anyone would do these things.** Every finding here is about what
   the code permits, not what a person intends. B1–B3 in particular describe a
   record that an honest operator would never curate — the point is that the
   package advertises those specific protections, and a reader who trusts the
   advertisement will not check.

## Findings to act on, in priority order

| # | Finding | Severity today | Fix |
|---|---|---|---|
| A1 | `AssetCostParams` has no runtime provenance; a filled-in table zeroes the turnover cost and the optimizer churns 63% of NAV | Low today (no pod funded), **high the day one is** | Provenance check, not a type check: accept only the published table, or a factory-token'd params type; deviations need a dated RULES §3 amendment |
| A3 | The optimizer never sees NAV, so a penalty sampled at the wrong book size under-charges impact (8.4× at 1000× NAV error) | Same, and needs no adversary | Require `nav_usd` on `pod_optimizer_weights`; refuse a mismatch with `turnover.nav_usd` |
| B1 | Nothing on the Bench evidence path verifies the hash chain; an edited day flips a Graveyard exit to "continue" | Low today (no tribute benched), rising with the first benched tribute | `verify()` inside `days()`; refuse a broken chain |
| B2 | `ShadowJournal.ledger` reopens the back-fill door the journal closed | Same | Make the ledger private, or re-apply ordering/duplicate rules on read |
| B3 | A record truncated at either end reports itself complete | Same | Carry bench-entry and review dates on `ShadowPerformance`; reconcile the span |
| R2 | `AnthropicClient()` reaches the live API with `LLMCLIENTS_LIVE_ENABLED` unset | Live now — a wiring track could trip it this week | Check the flag in `complete()`, not only in `build_client` |
| R1 | The API key is in the traceback frames of every network failure | Live now, contingent on a locals-capturing reporter | Redacting wrapper type, or no named local |
| R3a–d | Four ways a billed completion's spend is unrecorded, zeroed, dropped or fatal | Live now (money, not capital) | Record an "unmetered"/"unpriced" row rather than returning; escape `\|`; catch `Exception` around the spend block |
| P1/P2/P3 | Hand-written numbers reach results sections five ways; a required page can be commented out | Dormant until the paper has results | Designate by frontmatter; check for digits outside spliced blocks; reject markers inside unclosed comments |
| B4 | Gate-denied days count toward `min_shadow_days` | Low, rises with the first Bench policy | Count offerable/traded days; expose `denied_days` |
| F1/F2/F3 | The repackaged-beta flag depends on the caller's panel and threshold; NaN R² reports `False` | Dormant until attribution is published | Require the pre-registered panel; record it on the result; report unknown for NaN |
| — | Spend rows have no idempotency key; `AttributionResult` has no provenance field; paper's N is hand-typed; no post-solve cap assertion | Documented limits, not defects | Recorded above so a green suite is not mistaken for a guarantee |

## How to run

```
python -m pip install -r requirements-property.txt
python -m pip install cvxpy
python -m pytest tests/redteam_ii/ -rA
```

Expected: **57 passed, 21 xfailed**. The `allocator` file skips entirely
without cvxpy (D-088), giving 45 passed, 18 xfailed in CI. Every xfail is
`strict=True`: an `XPASS` means the finding it names was fixed — convert that
test into the regression test it demands and strike the row from the table
above, exactly as D-115 did for pass I's H1.
