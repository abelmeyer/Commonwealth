---
title: System-of-record schema audit
date: 2026-08-11
status: complete
scope: supabase/migrations/ vs every merged package that writes or reads a durable record
---

# System-of-record schema audit

**What this is.** The Supabase schema was written in one migration (D-041, 2026-08-03) and
amended once (D-057, 2026-08-05). Since then roughly two dozen packages have merged, several
of which produce records that are supposed to outlive the process that made them. Nobody had
checked whether the schema can actually hold them. This document checks, in both directions:
every table against the code that writes and reads it, and every durable record the merged
code produces against the table that is supposed to receive it.

**How it was verified.** Not by reading the plan twice.

* Every migration in `supabase/migrations/` was **applied to a real PostgreSQL 16** in this
  session, in order, and the resulting schema introspected (`\d`, `pg_constraint`).
* Every consumer was read on both sides — the exact `.table(...)` call and the exact column
  list — and, where possible, **executed**: a real manifest
  (`tributes/carry/T-0001-funding-carry-xs.md`) was pushed through
  `intake.registrar._row_from_validated` and inserted into the migrated schema; a real
  `gamemaker.Verdict.to_dict()` payload was inserted into `public.verdicts`; the resulting
  row was fed back through `chronicle.records.verdict_from_row` and
  `chronicle.render.render_verdict_block`. Finding 2 and finding 19 were both found this way
  and would not have been found by reading.
* **Not verified against the live project.** The Supabase MCP connector is org-scoped to
  "CPT codes" (it lists `crossbeam-ats` and `CPT-codes` only); `commonwealth`
  (ref `zxtsuiolexdwiyazgqne`) lives in "lucien organization" and is invisible from here.
  This is D-044 recurring. See [What could not be verified](#what-could-not-be-verified).

---

## 1. Table-by-table: who writes, who reads

Modules are the merged production paths only; test doubles are noted where they are the
*only* thing exercising a shape.

| Table | Written by | Read by | State |
|---|---|---|---|
| `tributes` | `intake.registrar.TributeRegistrar.register` (upsert on `id`), re-exported by `funnel.store.SupabaseArtifactStore.register_tribute` — **nothing else, ever** | `mission_control.data.MissionControlReader.tributes/tribute/graveyard/cryochamber`; `chronicle.reader.ChronicleReader.tributes` → `chronicle.records.tribute_from_row`; every Mission Control page; `paper.build --from-supabase` | Live, but `status` is frozen at intake (finding 5) and the write path currently raises before it sends (finding 19) |
| `trials` | `funnel.store._file_trials` (upsert on `mlflow_run_id`) | `mission_control.data.trials`; `pages/system_map`, `pages/arena_leaderboard` (global count) | Consistent. Mirror only — MLflow stays the counter (SPEC §3) |
| `verdicts` | `funnel.store._file_verdict` | `mission_control.data.verdicts`; `chronicle.reader.verdicts` → `chronicle.records.verdict_from_row`; `pages/tribute_detail`, `pages/arena_leaderboard`, `pages/chronicle_view`; `local_sources.latest_regime_gate` | **Broken both ways** — findings 1–4 |
| `lifecycle_events` | `funnel.store._file_lifecycle_events` | `mission_control.data.lifecycle_events` | Writes fine; nothing acts on it (finding 5) and any (from,to) pair was insertable (finding 6) |
| `allocations` | **nothing** | **nothing** | Dead table today. Correct as a design (approved capital moves need a human), but see finding 16 — it is keyed by `tribute_id` while every live-side number is keyed by `pod_id` |
| `fills` | **nothing** | **nothing** | Dead table today. Deliberate: `execution/` + `village.ledger` keep fills in a local hash-chained JSONL, and D-017 keeps hot-path state local. Left alone |
| `ledger` | **nothing** | `mission_control.data.ledger()` → `app.render_ledger` (the dashboard's "The Ledger" view) | Dead table with a *live duplicate*: the real Ledger is `ledger/*.md` parsed by `bursar`, surfaced by `pages/bursar_ledger` via `local_sources.bursar_summary`. Two Ledger views, two sources, one permanently empty. Finding 20 |

**Realtime.** `mission_control/realtime.py` opens a `postgres_changes` channel per table in
`REALTIME_TABLES = (tributes, verdicts, lifecycle_events, ledger)`. None of them were in the
`supabase_realtime` publication — v1 deferred it in as many words ("added when Mission
Control lands"). Finding 14.

**RLS.** Enabled on all seven tables, zero policies, exactly as D-041 designed. Verified on
the applied schema (`pg_policies` returns 0 rows). Unchanged by this audit; every new table
matches it.

---

## 2. Record-by-record: does a table exist to hold it?

Every durable record the merged code produces, and where it currently lands.

| Record | Producer | Home today | Verdict |
|---|---|---|---|
| Tribute manifest row | `intake.registrar` | `public.tributes` | Yes |
| Crystallized holdout boundary (D-120) | `holdout.crystallize` via the registrar | inside `tributes.frontmatter` jsonb only | Present but unqueryable and **re-computable** — findings 8–9 |
| Registered trial metadata | `funnel.store` | `public.trials` | Yes |
| Gamemaker verdict (status, disposition, gates, blockers) | `gamemaker.Verdict.to_dict()` → `funnel.store` | `verdicts.stats` blob; readers look elsewhere | Findings 1–4 |
| Lifecycle transition | `funnel.store` | `public.lifecycle_events` | Yes, but inert — finding 5 |
| Cause of death (`lifecycle.DeathRecord`) | `funnel.runner` builds it onto `TributeRecord` | **nowhere** — `funnel.store` never writes it | Finding 13 |
| Cryo record + revival predicates | same | **nowhere** (readers expect it in `frontmatter`) | Finding 13 |
| Prosecutor filing / kill memo / verdict JSON | `funnel.runner` `Artifact`s | **nowhere** — nothing writes `artifacts/…`; `verdicts.prosecutor_memo` stores a path to a file no code creates | Finding 12 |
| Funnel run that ended BLOCKED | `funnel.disposition.Destination.BLOCKED` | **nowhere** — no verdict, no transition, no event | Finding 11 |
| Bench daily shadow P&L (`ShadowDay`) | `bench.shadow`/`bench.journal` | `village.ledger` hash-chained JSONL | **Correct as a file.** Deliberate (D-030 primitive 4): "evidence that can be edited after the fact is not evidence". No table drafted |
| Bench exit proposal | `bench.exit` → `bench.journal` | same chain, same reason | Correct as a file |
| Pre-trade gate decisions | `village.gate` → `village.ledger` | JSONL | Correct as a file |
| MiroFish forecasts/resolutions | `mirofish.record` | O_APPEND hash-chained JSONL | Correct as a file — and it embeds `MarketQuote`s, which must not enter this database anyway |
| Cost ledger entries | hand-written `ledger/*.md`, parsed by `bursar` | markdown files | Correct as files; but `public.ledger` shadows them — finding 20 |
| Pod mandates / risk limits | `village.mandate`, `risk.yaml` | human-committed YAML | **Must stay files.** A limit in a table is a limit an automated writer can move |
| Reconciliation report (SPEC §12) | `reconcile.reconcile` | **nowhere** — a value object that dies with the process | Finding 17; `flows.allocator_flow` names this gap itself |
| Settled live pod returns (`LiveReturnObservation`) | nothing yet; required by `allocator.allocate` | **nowhere** | Finding 18; same |
| Observatory regime reading | `observatory.RegimeEngine.label` | **nowhere** — engine is stateless | Finding 15 |
| Allocator proposal / regime tilt | `flows.allocator_flow` → `MorningReport` | rendered to markdown, sent to Slack, discarded | Finding 15 (the quarterly memo needs the history) |
| Morning report itself | `flows.allocator_flow` | Slack message | **No table drafted.** It is a rendering of two persisted inputs plus a proposal; once those persist it is reproducible |
| Chronicle pages / the paper | `chronicle.generator.write`, `paper.build` | markdown files in the public repo | Correct as files (RULES Amendment 2: the public repo *is* the pre-registration mechanism) |
| Recorded market data | `cornucopia` | ArcticDB | Correct — **never** Supabase |
| Secrets, webhook URLs, API keys | — | `.env` only | Verified: no code path writes a credential to Supabase. `intake/config.py`, `mission_control/config.py`, `chronicle/config.py` all read env and pass the key to the client; none stores one |

---

## 3. The mismatch list

Ranked by how badly it bites, worst first. "Fixed by" names a drafted migration; "code fix"
means the correction is outside this audit's territory.

### 1. `verdicts.outcome` rejects the outcome a clean run produces — HIGH
`funnel.disposition.Destination` is `judged | cryo | graveyard | blocked`. The v1 CHECK
admits `victor | bench | cryo | graveyard`. So `funnel.store._file_verdict` refuses to write
the verdict of **every tribute that passes the gauntlet** — it reports the refusal on its
receipt and moves on (`funnel/store.py`'s own module docstring calls this out and declines to
coerce the outcome, correctly). Net effect: the failures are recorded and the successes are
not, which is RULES §7 inverted. *Fixed by `20260811120000_verdict_evidence.sql`.*

### 2. The Chronicle and the public paper read five verdict fields that do not exist — HIGH
`chronicle.records.verdict_from_row` reads `row["gates"]`, `row["status"]`,
`row["disposition"]`, `row["holdout"]`, `row["graduation_blocked_by"]` as top-level columns.
`public.verdicts` has none of them; it has `outcome`, `dsr`, `pbo`, `n_trials`, `stats`. The
reader degrades silently, so `paper/build.py --from-supabase` — the public deliverable RULES §7
governs — renders **"Verdict status: UNKNOWN"**, **"Disposition: not established"** and
**"_No Gamemaker gates on record for this verdict._"** for every tribute, forever, and never
shows DSR or PBO at all (it does not read those columns either). The data exists: the funnel
writes `verdict.to_dict()` into `stats`, which carries all five keys. It is simply unreachable
from the shape the reader asks for. *Fixed by `20260811120000_verdict_evidence.sql`, which
promotes all five out of `stats` as stored generated columns — verified end-to-end: after the
migration the same row renders the real status, the real disposition, the gate table and the
blocker list.*

### 3. Mission Control's tribute-detail page will raise on the first judged tribute — HIGH
`pages/tribute_detail.gate_rows` does `gates_map = (verdict.get("stats") or {}).get("gates")
or {}` and then `gates_map.get(key)`. `stats.gates` is a **list** (`[g.to_dict() for g in
self.gates]`), not a map, so this is `AttributeError: 'list' object has no attribute 'get'` —
a crash, not a blank cell. The same page's gate keys (`regime_splits`, `sensitivity`) also do
not match the Gamemaker's (`regimes`, `plateau`), so two rows would render "—" even after the
type is fixed. *Code fix.* The migration pins the array shape as the contract
(`verdicts_gates_is_array`), which settles which side is wrong: the writer is right, the page
is wrong.

### 4. `local_sources.latest_regime_gate` reads `row["gates"]` too — MEDIUM
Same non-existent column; it iterates `row.get("gates") or ()` looking for
`gate == "regimes"`, so the System Map's regime panel is permanently empty. *Fixed for the
column by migration 1; the function should read `stats.gates` or the new promoted column —
code fix.*

### 5. `tributes.status` has no writer after intake — HIGH
`intake.registrar` writes the row once with the manifest's status (`draft`). `funnel.store`
then appends transitions to `lifecycle_events` and **never touches the tribute row again**.
Consequences: Mission Control's roster filter, the Graveyard page, the Cryochamber page and
`chronicle.generator.select_kill_list` (which selects on `tribute.status`) all see every
tribute as `draft` forever. The kill list — the page whose entire purpose is that dead is as
visible as alive — is empty by construction. *Fixed by
`20260811121000_lifecycle_integrity.sql`: the append-only event log advances the column, in
the database, so no writer can forget.*

### 6. Any lifecycle transition was insertable, including out of the Graveyard — MEDIUM
`lifecycle.states._TRANSITIONS` is enforced only in Python. `graveyard → victor`,
`draft → victor`, and self-transitions were all accepted by the schema. SPEC §9's "never
revived" was structural in one module and absent in the store. *Fixed by migration
`…_lifecycle_integrity.sql` (CHECK transcribing the transition table; `graveyard` appears
nowhere on the left).*

### 7. `lifecycle_events.actor` and `.reason` were unconstrained free text — LOW
v1's comment documents `human | gamemaker | warden | allocator`; the column accepted anything,
including `''`. *Fixed by the same migration.*

### 8. The crystallized holdout boundary lives only inside a jsonb blob — HIGH
D-120 made intake crystallize each tribute's exact holdout dates at registration. In the
database that snapshot lands inside `tributes.frontmatter` and nowhere else: not a column, not
indexed, not required, not shape-checked. A row can be written with no boundary at all, and
nothing in the schema would notice — for the one rule (RULES §1) this project cannot recover
from breaking. *Fixed by `20260811122000_holdout_crystallization.sql` (promoted column +
presence, district-agreement and "locks something" CHECKs mirroring
`HoldoutBoundary.__post_init__`).*

### 9. Re-running intake silently MOVES the holdout boundary — HIGH
`TributeRegistrar.register()` is an upsert keyed on `id`, and `_row_from_validated` calls
`crystallize(..., now())` on **every** call. So re-registering an already-registered manifest
recomputes the boundary from the later instant and overwrites both the row and the manifest
file — moving the forward boundary later and making previously-locked data readable. D-120's
own docstring names this exact failure ("recomputing it later would move it, which is the whole
failure mode RULES §1 exists to prevent") and then the upsert reintroduces it. Confirmed by
execution: two consecutive `_row_from_validated` calls on the same manifest produce different
snapshots. *Fixed by a trigger in `…_holdout_crystallization.sql` that refuses any update
altering an existing snapshot.* **This is the one drafted migration that changes the behaviour
of merged code** — see §5.

### 10. The database is the weaker gate for every SPEC §7 field except the mechanism — MEDIUM
D-057 raised the mechanism floor here on the argument that "the database is the last line of
the invariant … rather than being the weaker of the two gates". That argument was applied to
one field. `predicted_sign` is nullable (D-057 §1 says binary and *required*);
`kill_criteria` is nullable and unshaped (the linter demands a non-empty list, pre-committed
at entry); `trials_at_entry` is nullable (the linter demands a non-negative int — it is the
baseline every later N is read against); `author` accepts anything (the linter demands
`human` or `mentor:<model>`); `holdout_period: LOCKED` is not checked at all. *Fixed by
`20260811123000_manifest_parity.sql`, transcribing `tools.lint_manifests` field by field at
the same strength — no stricter (`capacity_estimate_usd` stays nullable, "null until filled
by the Arena").*

### 11. A funnel run that ends BLOCKED leaves no trace — MEDIUM
`Destination.BLOCKED` applies no transition and files no verdict, and `blocked` is not a
`tribute_status`, so it cannot be stored in `verdicts.outcome` (typed as that enum) even if
the CHECK allowed it. The only durable trace is the trials rows. *Not drafted.* The honest
home is a `funnel_runs` table holding the `TributeRecord`, but nothing writes one and the
record is an artifact, not a row; drafting it would be guessing. Recommended as a follow-up
with the writer.

### 12. `verdicts.prosecutor_memo` stores a path to a file nothing writes — MEDIUM
`funnel.record.Artifact.ref` returns `artifacts/<tribute>/<key>.md`, and
`funnel.store` stores that string. No code in the repo writes anything under `artifacts/`.
So the system of record will hold dangling references to the Prosecutor's memo and the kill
memo — the documents RULES §7 requires to be reportable — while the payloads themselves die
with the process. *Not drafted.* The right home is a file committed to the public repo (that
is what makes the record checkable by a third party, RULES Amendment 2), not a jsonb blob; the
gap is a missing writer, not a missing table.

### 13. Cause of death and cryo predicates have no writer — MEDIUM
`funnel.runner` builds `DeathRecord`/`CryoRecord` onto the `TributeRecord`; `funnel.store`
writes neither. Readers are already in place on both shapes:
`chronicle.records.tribute_from_row` reads `row["death"]` then `frontmatter["death"]`;
`pages/graveyard.cause_of_death` and `pages/cryochamber.revival_predicates` read the
frontmatter path. `pages/cryochamber.current_value` additionally reads
`frontmatter.cryo.current_values`, a Warden-written map that nothing writes at all
(`lifecycle.warden` does no I/O by design). *Partly fixed by `…_manifest_parity.sql`:
`death`/`cryo` become promoted columns over `frontmatter` with the linter's own completeness
CHECKs (a graveyard manifest carries a cause from `lifecycle.taxonomy` and a memo link; a cryo
manifest carries at least one reason and at least one revival predicate). The writer is still
missing.*

### 14. Realtime was never enabled for the tables Mission Control subscribes to — MEDIUM
`mission_control/realtime.py` subscribes to `postgres_changes` on four tables, none of which
were in the `supabase_realtime` publication, so the subscriptions succeed and stay silent
forever — indistinguishable from "nothing has happened". *Fixed by
`20260811124000_realtime_publication.sql`.*

### 15. No regime history exists, and three merged consumers need one — MEDIUM
`observatory.RegimeEngine` is stateless and nothing persists a `RegimeReading`.
`allocator.regime.resolve_regime` cannot apply a tilt until a regime has persisted ≥ 5 days
(RULES §5) and caps rotations by days-since-last — both are functions of a multi-day history.
`observatory.memo_generator` renders a quarter of it. `local_sources.latest_regime_gate`
substitutes a Gamemaker gate and says so. *Fixed by `20260811125000_regime_readings.sql`
(table drafted; writer is Phase 5/7).*

### 16. Pods and tributes are never joined — MEDIUM
`public.allocations` is keyed by `tribute_id`. Everything on the live side is keyed by
`pod_id`: `village.mandate`, `execution.messages`, `bench.records.ShadowDay`, the allocator's
own weights. Nothing anywhere maps one to the other, so a pod's live performance cannot be
attributed to the tribute whose mechanism it is testing. *Fixed by
`20260811126000_village_persistence.sql` (`public.pods`).*

### 17. Reconciliation reports are not persisted — MEDIUM
`reconcile.ReconciliationReport` is a value object. `flows.allocator_flow
.default_dependencies()` refuses to run and names the gap itself. Nothing survives to tell
the morning report which pods were halted. *Fixed by `…_village_persistence.sql`
(`reconciliation_runs`, with the SPEC §12 rule encoded as CHECKs: a row cannot claim clean
while carrying discrepancies, or carry discrepancies while trading on).*

### 18. Settled live pod returns are not persisted — MEDIUM
Same source, same function, same reason: the allocator is the only thing allowed to size
capital and it needs a series of settled, reconciled daily returns. *Fixed by
`…_village_persistence.sql` (`pod_returns`), which turns
`LiveReturnObservation.reconciliation_id` — documented as "the honest limit of what code can
enforce", since a caller could fabricate the string — into a composite FOREIGN KEY, so the
identifier cannot be fabricated and cannot belong to another pod.*

### 19. Intake cannot write to the live database at all — HIGH (found by execution)
`_row_from_validated` puts the parsed frontmatter into the row, and YAML parses
`created: 2026-08-09` into a `datetime.date`. `supabase-py` → `postgrest` → `httpx` serializes
the body with the stdlib encoder, which raises `TypeError: Object of type date is not JSON
serializable` **before the request is sent**. Reproduced here in three lines against the real
manifest and against `httpx` directly. The test suite is green because every fixture uses
`"created": "2026-08-14"` — a *string* — while every real manifest parses to a date; the
SQLite mirror harness does `json.dumps` on jsonb columns and would have caught it with a
realistic fixture.

**This blocks the next operator action in the repo.** `docs/first-trial-runbook.md` Step 4 is
`python -m intake.register tributes/microstructure/T-0002-order-flow-imbalance.md`, and that
manifest carries `created: 2026-08-09`. The `--dry-run` path will look clean (it builds no
client); the real run will raise before it writes. *Code fix (`intake.registrar`, or a
JSON-safe frontmatter coercion). No migration can fix a client-side serialization error.*

### 20. `public.ledger` is a dead table shadowing a live markdown ledger — LOW
Nothing writes it; the real cost ledger is `ledger/*.md`, parsed by `bursar` and rendered by
`pages/bursar_ledger`. But `mission_control/app.py` also has a "The Ledger" view that reads
`MissionControlReader.ledger()` — the empty table — and computes a total spend from it. Two
Ledger views in one dashboard, over two sources, one of which will always report $0 against
the D-012 hardware gate. *Not drafted.* Dropping a table is destructive and belongs to the
operator: either wire `bursar` to mirror into it, or drop it in a later reviewed migration.
Flagged, not decided.

### 21. Documentation drift, no code impact — LOW
* `pages/graveyard`'s docstring quotes the manifest cause enum
  (`lookahead|no_mechanism|failed_holdout|pbo|leakage|other`), which is missing
  `irreproducible` and `shadow_refuted` from `lifecycle.taxonomy.GRAVEYARD_CAUSES`. The
  drafted CHECK uses the full taxonomy.
* The v1 migration header cites "RULES Amendment 2 §2" for the no-market-data rule; Amendment 2
  §2 is about secrets. The market-data rule is CLAUDE.md / SPEC §16.
* `migrations/` (the SQLite mirror that CI actually applies) is now **seven files behind**
  `supabase/migrations/`; it carries none of the constraints drafted here, and
  `tests/migrations/test_apply.py` asserts an exact seven-table set, so mirroring them is a
  change to that suite as well. It is a separate task with its own tests and is not in this
  audit's territory — but note the consequence: **nothing in CI exercises anything drafted
  here.** The validation behind this document is the local PostgreSQL 16 run described at the
  top, not a test that will keep running.

---

## 4. What was drafted

Nine files now exist under `supabase/migrations/`; the two at the top are the pre-existing
ones. Every new file was applied, in order, to a real PostgreSQL 16 from an empty database
during this audit — all nine apply cleanly, twelve tables result, RLS is enabled on all
twelve and `pg_policies` returns zero rows.

| # | File | Adds | Fixes |
|---|---|---|---|
| 3 | `20260811120000_verdict_evidence.sql` | `outcome` admits `judged`; `status`/`disposition`/`holdout`/`graduation_blocked_by`/`gates` promoted out of `stats` as stored generated columns; CHECKs: holdout never recorded as read, blocker list never empty, gate-status vocabulary, `gates` is a non-empty array; `judged_at` index | 1, 2, 3, 4 |
| 4 | `20260811121000_lifecycle_integrity.sql` | CHECK transcribing `lifecycle.states._TRANSITIONS`; actor vocabulary; non-empty reason; trigger that verifies `from_status` against the row and advances `tributes.status` | 5, 6, 7 |
| 5 | `20260811122000_holdout_crystallization.sql` | `holdout_snapshot` promoted column; presence / district-agreement / "locks something" CHECKs; **trigger freezing the boundary once crystallized** | 8, 9 |
| 6 | `20260811123000_manifest_parity.sql` | `tools.lint_manifests` transcribed: author shape, kill-criteria non-empty list, `predicted_sign` required, `trials_at_entry` snapshotted, capacity non-negative, frontmatter required keys + `holdout_period = LOCKED`; `death`/`cryo` promoted columns with the linter's completeness CHECKs | 10, 13 (partly) |
| 7 | `20260811124000_realtime_publication.sql` | The four `REALTIME_TABLES` added to `supabase_realtime` | 14 |
| 8 | `20260811125000_regime_readings.sql` | `regime_readings` (one per as-of instant; label + confidence + full feature/threshold evidence) | 15 |
| 9 | `20260811126000_village_persistence.sql` | `pods`, `reconciliation_runs`, `pod_returns`, `allocation_proposals` | 16, 17, 18 |

Conventions followed from the existing files: timestamped filenames in sequence, a header
comment saying what the file adds and why, RLS enabled with no policies on every new table,
CHECK constraints that encode the invariant rather than trusting the caller (D-057's mechanism
floor is the model), and no edits to any migration already applied.

**Apply order and route.** Files 3–9 are independent of each other and can be applied in any
order or one at a time; all of them assume v1. The route is the one D-048 chose and
`docs/first-trial-runbook.md` Step 3 describes — the Supabase CLI with a project-scoped token
on the home node, after establishing which migrations are already applied. Nothing in this
audit was applied anywhere; these are files for review.

**Every CHECK on an existing table lands `NOT VALID`.** That binds every future insert and
update from the moment it is applied and does not re-litigate rows written before it —
important because this audit could not see what those rows are. `alter table … validate
constraint …` is a separate, deliberate act once the existing rows have been looked at.

### What was deliberately NOT drafted

* **No table for bench shadow days, gate decisions, MiroFish forecasts, or the cost ledger.**
  All four are already hash-chained or human-committed files, for stated reasons that a
  database would defeat (an editable second copy of the evidence a tribute is killed on is not
  evidence).
* **No table for orders, positions, or in-flight execution state.** D-017: hot path stays local.
* **No risk limits, no mandate contents, no live-trading flag anywhere.** `pods` records where
  a mandate file lives, never what it says. A limit in a table is a limit an automated writer
  could move; a `live` boolean would be a second, quieter authority than the human approval
  CLAUDE.md requires.
* **No secrets, no API keys, no market data.** `regime_readings` is the closest call and the
  reasoning is written into that file: one label plus the scalar evidence for one decision, at
  most one row per as-of instant (enforced by a UNIQUE), which is what structurally prevents it
  becoming a feed. The tape stays in ArcticDB.
* **No `artifacts` table, no `funnel_runs` table, no drop of `public.ledger`** — findings 11,
  12 and 20 are real, but each needs a decision (or a writer) that is not this audit's to make.

---

## 5. Before applying: the one behaviour change

`20260811122000_holdout_crystallization.sql` refuses any UPDATE that alters a
`holdout_snapshot` already on a tribute row. Because `TributeRegistrar.register()` recomputes
the boundary from `now()` on every call, **re-registering an already-registered manifest will
raise instead of quietly succeeding** once this is applied.

That is the intended direction. Today the same action silently moves the holdout later; after
this it fails loudly. The code-side fix is to re-register with the original instant —
`register(validated, registered_at=<the stored registered_at>)` — which reproduces the same
snapshot and is accepted (verified). Until that lands, the operator should expect a
re-registration to error.

Two smaller consequences of the drafted set, both intended:

* Migration 4's trigger rejects a lifecycle event whose `from_status` disagrees with the
  tribute's current status. A re-filed funnel run now errors instead of appending a second
  copy of its transitions.
* `tributes.frontmatter.status` (the manifest as registered) and `tributes.status` (current
  state, advanced by the event log) will legitimately diverge once a tribute moves. Do not
  "fix" one to match the other; the death/cryo CHECKs deliberately read the frontmatter's own
  status, exactly as the linter does, so they cannot refuse the very transition that kills a
  tribute.

A caveat that applies to every promoted column: generated columns cannot be written. Any
future writer that fetches a row with `select("*")` and echoes it back through `upsert` must
strip `status`, `disposition`, `holdout`, `graduation_blocked_by`, `gates`,
`holdout_snapshot`, `death` and `cryo` first. No merged code does this today.

---

## What could not be verified

Honestly and specifically:

1. **The live schema.** The Supabase MCP connector visible from this session is org-scoped to
   "CPT codes" (it lists `crossbeam-ats` and `CPT-codes`); `commonwealth` is in "lucien
   organization" and cannot be listed, let alone introspected. That is expected rather than
   broken — D-048 parked the connector on the work org deliberately and routes migrations
   through the Supabase CLI with a project-scoped token on the home node — but it means
   everything above is verified against the migration *files* applied to a local PostgreSQL
   16, which is the same thing *if and only if* the live project's schema is exactly those
   files and nothing has been changed by hand.
   **What is actually on record:** PROGRESS.md logs v1 applied and verified on 2026-08-04 (7
   tables, RLS on, deny-all advisories only). No entry anywhere records
   `20260805120000_mechanism_floor_and_sign.sql` being applied; PROGRESS's header says
   "migrations for the newer tables still to apply", and `docs/first-trial-runbook.md` Step 3
   is written as "confirm which migrations are unapplied on your project" before applying
   anything. `ops/operator-log.md` has no Supabase line at all. **So the live mechanism floor
   may still be 40 characters and `predicted_sign` may still be free text.** Nothing drafted
   here depends on that file (the new constraints hold against either shape), but the applied
   set must be established before anything is applied on top — an already-applied migration
   re-run will fail on a duplicate constraint, which is noisy rather than dangerous, and the
   runbook's Step 3 already asks the right question.
2. **Existing row counts and contents.** Whether `tributes` has rows, and whether any of them
   would violate the new CHECKs, is unknown — which is exactly why every CHECK on an existing
   table is `NOT VALID`. If the tables are in fact empty, the operator can `VALIDATE
   CONSTRAINT` each one immediately and lose nothing.
3. **The `supabase_realtime` publication.** Supabase creates it on every project, but its
   existence and current membership on `commonwealth` were not observed. Migration 7 fails
   loudly and completely if it is absent.
4. **PostgreSQL version behaviour.** The live project reports Postgres 17; validation here was
   on 16. Nothing drafted uses a version-sensitive feature (stored generated columns are 12+,
   jsonb containment and `NOT VALID` far older), but the difference is unobserved rather than
   ruled out.
5. **Anything about live trading.** No fills, no allocations, no pods exist anywhere yet; the
   tables drafted for them are shaped from the merged dataclasses, not from data.
6. **Whether the Realtime payloads actually reach Mission Control** once published — that needs
   a running dashboard against the live project, not a schema.
