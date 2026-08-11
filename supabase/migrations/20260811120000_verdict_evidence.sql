-- Verdict evidence: what the Gamemaker actually judges, held where it can be read.
-- Drafted 2026-08-11 by the schema audit (docs/schema-audit.md, findings 1-3).
--
-- WHAT THIS ADDS, AND WHY.
--
-- 1. `outcome` admits 'judged'. `funnel.disposition.Destination` has four
--    values — judged | cryo | graveyard | blocked — and 'judged' is the one a
--    CLEAN run produces. v1's CHECK admitted only victor|bench|cryo|graveyard,
--    so `funnel.store._file_verdict` refuses to write the verdict of every
--    tribute that PASSES the gauntlet and reports the refusal on its receipt
--    (that module's `VERDICT_OUTCOMES` names this gap in its own docstring).
--    The result today is that the successful runs are the ones missing from
--    the system of record, which inverts RULES §7 ("every judged tribute is
--    reported, with its trial count"). 'draft'/'in_arena' stay out: they are
--    pre-judgment statuses and a verdict for one is not a verdict.
--
-- 2. The verdict's own evidence becomes queryable. `gamemaker.Verdict.to_dict()`
--    — which the funnel writes verbatim into `stats` — carries status,
--    disposition, holdout, graduation_blocked_by and the full per-gate list.
--    `chronicle.records.verdict_from_row` reads all five as TOP-LEVEL row keys
--    and gets NULL for every one of them, so `chronicle.render` prints
--    "Verdict status: UNKNOWN" and "_No Gamemaker gates on record for this
--    verdict._" on every page of the public paper (`paper/build.py
--    --from-supabase`). The data is present and unreachable. These are STORED
--    GENERATED columns over `stats`, not new columns for a writer to fill:
--    nothing in the write path changes, and the two sides stop disagreeing.
--
-- 3. Three invariants the code enforces in Python are enforced here too, so a
--    row that reaches this table by any other route cannot claim what the
--    pipeline structurally cannot produce:
--      * the locked holdout is NEVER recorded as run (RULES §1; the constant
--        `gamemaker.verdict.HOLDOUT_NOT_RUN` begins "not run —", and
--        `Verdict.__post_init__` rejects any other value);
--      * `graduation_blocked_by` is never empty (red-team H1 / D-115: a
--        blocker-free verdict is a forged "graduated" artifact);
--      * gate statuses come from `GateStatus`, and `gates` is an array.
--
-- Every CHECK lands NOT VALID: it binds every future insert and update from
-- the moment it is applied, and does not re-litigate rows written before it.
-- `alter table public.verdicts validate constraint <name>;` is a separate,
-- deliberate act once the existing rows have been looked at.
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

-- ---------------------------------------------------------------------------
-- 1. A clean run has somewhere to be reported
-- ---------------------------------------------------------------------------
alter table public.verdicts
  drop constraint verdicts_outcome_check;

alter table public.verdicts
  add constraint verdicts_outcome_check
  check (outcome in ('judged', 'victor', 'bench', 'cryo', 'graveyard'));

-- ---------------------------------------------------------------------------
-- 2. The evidence, promoted out of the blob (derived — never written directly)
-- ---------------------------------------------------------------------------
alter table public.verdicts
  add column status               text  generated always as (stats ->> 'status') stored,
  add column disposition          text  generated always as (stats ->> 'disposition') stored,
  add column holdout              text  generated always as (stats ->> 'holdout') stored,
  add column graduation_blocked_by jsonb generated always as (stats -> 'graduation_blocked_by') stored,
  add column gates                jsonb generated always as (stats -> 'gates') stored;

comment on column public.verdicts.status is
  'Worst gate status (PASS|CONDITIONAL|NOT_RUN|FAIL) — NOT the lifecycle outcome; that is public.verdicts.outcome.';
comment on column public.verdicts.gates is
  'Every SPEC §8 step 2-6 gate the Gamemaker ran, as gamemaker.verdict.GateResult.to_dict() wrote it. Derived from stats; write stats, never this.';

-- ---------------------------------------------------------------------------
-- 3. What a verdict may never say
-- ---------------------------------------------------------------------------

-- RULES §1: the locked holdout is read exactly once, at graduation. No verdict
-- this pipeline can produce has read it, and no row may claim otherwise.
alter table public.verdicts
  add constraint verdicts_holdout_never_read
  check (stats ->> 'holdout' is null or stats ->> 'holdout' like 'not run%')
  not valid;

-- Red-team H1 / D-115: nothing here has cleared the holdout, so a verdict with
-- an empty blocker list is not a judgment — it is a forged graduation.
alter table public.verdicts
  add constraint verdicts_graduation_blockers_nonempty
  check (
    stats -> 'graduation_blocked_by' is null
    or (
      jsonb_typeof(stats -> 'graduation_blocked_by') = 'array'
      and jsonb_array_length(stats -> 'graduation_blocked_by') > 0
    )
  )
  not valid;

alter table public.verdicts
  add constraint verdicts_gate_status_vocabulary
  check (
    stats ->> 'status' is null
    or stats ->> 'status' in ('PASS', 'CONDITIONAL', 'NOT_RUN', 'FAIL')
  )
  not valid;

-- `gamemaker.Verdict` cannot exist with zero gates ("a verdict with no gates is
-- not a verdict"), and `stats.gates` is the list form of them. Mission Control's
-- tribute-detail page reads this key as a MAP and would raise on the array the
-- Gamemaker writes; the array is the written shape, so it is the one pinned
-- here and the page is the side that is wrong (docs/schema-audit.md, finding 4).
alter table public.verdicts
  add constraint verdicts_gates_is_array
  check (
    stats -> 'gates' is null
    or (
      jsonb_typeof(stats -> 'gates') = 'array'
      and jsonb_array_length(stats -> 'gates') > 0
    )
  )
  not valid;

-- ---------------------------------------------------------------------------
-- Read path: Mission Control and the Chronicle both order verdicts by judged_at
-- ---------------------------------------------------------------------------
create index verdicts_judged_at_idx on public.verdicts (judged_at desc);
