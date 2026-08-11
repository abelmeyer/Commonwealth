-- Manifest parity: the database stops being the weaker of the two intake gates.
-- Drafted 2026-08-11 by the schema audit (docs/schema-audit.md, findings 10-12).
--
-- WHAT THIS ADDS, AND WHY.
--
-- D-057 raised the mechanism floor here for one stated reason: "the database is
-- the last line of the 'no mechanism, no entry' invariant, so it must agree
-- with tools/lint_manifests.py rather than being the weaker of the two gates."
-- That argument was applied to exactly one field. Every OTHER rule the linter
-- enforces — a pre-committed non-empty kill-criteria list, a real author, a
-- trial-counter snapshot at entry, holdout_period LOCKED, a death block on a
-- dead tribute — is still enforced only in Python, on the one code path that
-- happens to call it. This file finishes the job field by field.
--
-- Faithful, not stricter. Each constraint below is a transcription of a check
-- in `tools.lint_manifests.validate_manifest`, at the same strength:
--   * where the linter demands a key be PRESENT but tolerates a null value
--     (`capacity_estimate_usd`, "null until filled by the Arena"), so does this;
--   * where the linter demands a value (`kill_criteria` a non-empty list,
--     `trials_at_entry` a non-negative int), so does this;
--   * `death`/`cryo` are checked against the manifest's OWN `status`, exactly
--     as `_check_death_block`/`_check_cryo_block` do — NOT against the row's
--     `status` column. Those two legitimately diverge: `frontmatter.status` is
--     the manifest as registered, the column is the tribute's current state
--     (advanced by `lifecycle_events`, migration 20260811121000). Checking the
--     column here would refuse the very transition that kills a tribute.
--
-- `death` and `cryo` become STORED GENERATED columns over `frontmatter`, which
-- is where SPEC §7 puts them and where `chronicle.records.tribute_from_row`
-- already falls back to reading them. Note what this does NOT fix: nothing in
-- the merged code writes a death block back to the row after a kill, so the
-- Prosecutor's cause of death still has no writer (docs/schema-audit.md,
-- finding 13). This gives that record a home and a shape; it does not invent
-- the writer.
--
-- CHECKs land NOT VALID: they bind every future insert and update, and leave
-- rows written before them for a deliberate `validate constraint`.
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

-- ---------------------------------------------------------------------------
-- Fields promoted to their own columns
-- ---------------------------------------------------------------------------

-- linter: author == 'human' or 'mentor:<model>' with a non-empty model.
-- RULES §7 reports Mentor-authored tributes as such; an author string that
-- says neither makes that report unwritable.
alter table public.tributes
  add constraint tributes_author_shape
  check (author = 'human' or author like 'mentor:_%')
  not valid;

-- linter: kill_criteria must be a non-empty list, pre-committed at entry
-- (SPEC §7). Pre-committed and absent is the same as not pre-committed.
alter table public.tributes
  add constraint tributes_kill_criteria_precommitted
  check (
    jsonb_typeof(kill_criteria) = 'array'
    and jsonb_array_length(kill_criteria) > 0
  )
  not valid;

-- D-057 (1): predicted_sign is binary and REQUIRED — the defence against
-- post-hoc sign-flipping. v1 made it an enum but left it nullable, so "no
-- direction registered" remained expressible.
alter table public.tributes
  add constraint tributes_predicted_sign_required
  check (predicted_sign is not null)
  not valid;

-- linter: a non-negative integer — the MLflow counter snapshot at entry, which
-- is the baseline every later N is read against (SPEC §3, RULES §7).
alter table public.tributes
  add constraint tributes_trials_at_entry_snapshotted
  check (trials_at_entry is not null and trials_at_entry >= 0)
  not valid;

-- linter: "null until filled by the Arena" — nullable, but never negative.
alter table public.tributes
  add constraint tributes_capacity_estimate_nonnegative
  check (capacity_estimate_usd is null or capacity_estimate_usd >= 0)
  not valid;

alter table public.tributes
  add constraint tributes_manifest_path_stated
  check (length(trim(manifest_path)) > 0)
  not valid;

-- ---------------------------------------------------------------------------
-- Fields that live only in the frontmatter blob
-- ---------------------------------------------------------------------------
alter table public.tributes
  add constraint tributes_frontmatter_required_fields
  check (
    frontmatter ->> 'created'     is not null
    and frontmatter ->> 'entry_rules' is not null
    and frontmatter ->> 'exit_rules'  is not null
    -- linter: holdout_period must be exactly 'LOCKED'.
    and frontmatter ->> 'holdout_period' = 'LOCKED'
  )
  not valid;

-- ---------------------------------------------------------------------------
-- Death and cryo: promoted, and shaped
-- ---------------------------------------------------------------------------
alter table public.tributes
  add column death jsonb generated always as (frontmatter -> 'death') stored,
  add column cryo  jsonb generated always as (frontmatter -> 'cryo')  stored;

comment on column public.tributes.death is
  'SPEC §7 death block (cause, date, prosecutor_memo link). Derived from frontmatter; write frontmatter, never this.';
comment on column public.tributes.cryo is
  'SPEC §7 cryo block (frozen, reasons, revival_predicates). Derived from frontmatter; write frontmatter, never this.';

-- linter `_check_death_block`: a manifest whose own status is graveyard carries
-- a death block, its cause is in the SPEC §9 taxonomy (lifecycle.taxonomy
-- .GRAVEYARD_CAUSES), and it links the Prosecutor's memo. "A death with no
-- statement of why is the one kind this project must never file"
-- (funnel.runner).
alter table public.tributes
  add constraint tributes_death_block_complete
  check (
    frontmatter ->> 'status' is distinct from 'graveyard'
    or (
      jsonb_typeof(frontmatter -> 'death') = 'object'
      and frontmatter -> 'death' ->> 'cause' in (
        'lookahead', 'leakage', 'no_mechanism', 'failed_holdout',
        'pbo', 'irreproducible', 'shadow_refuted', 'other'
      )
      and frontmatter -> 'death' ->> 'prosecutor_memo' is not null
    )
  )
  not valid;

-- linter: "death block present but status != graveyard".
alter table public.tributes
  add constraint tributes_death_block_only_when_dead
  check (
    frontmatter -> 'death' is null
    or frontmatter ->> 'status' = 'graveyard'
  )
  not valid;

-- linter `_check_cryo_block` + lifecycle.cryo.CryoRecord: a freeze states when,
-- why, and what would thaw it. "A freeze with no thaw condition can never
-- re-enter the Arena." Reasons are constrained by jsonb containment against
-- lifecycle.taxonomy.CRYOCHAMBER_CAUSES — every listed reason must be one of
-- them, and there must be at least one.
alter table public.tributes
  add constraint tributes_cryo_block_complete
  check (
    frontmatter ->> 'status' is distinct from 'cryo'
    or (
      jsonb_typeof(frontmatter -> 'cryo') = 'object'
      and frontmatter -> 'cryo' ->> 'frozen' is not null
      and jsonb_typeof(frontmatter -> 'cryo' -> 'reasons') = 'array'
      and jsonb_array_length(frontmatter -> 'cryo' -> 'reasons') > 0
      and frontmatter -> 'cryo' -> 'reasons' <@ '[
            "costs_exceed_edge", "wrong_regime", "capacity_below_minimum",
            "insufficient_data", "structural"
          ]'::jsonb
      and jsonb_typeof(frontmatter -> 'cryo' -> 'revival_predicates') = 'array'
      and jsonb_array_length(frontmatter -> 'cryo' -> 'revival_predicates') > 0
    )
  )
  not valid;
