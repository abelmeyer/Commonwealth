-- Lifecycle integrity: the event log is the authority, and it cannot lie.
-- Drafted 2026-08-11 by the schema audit (docs/schema-audit.md, findings 5-7).
--
-- WHAT THIS ADDS, AND WHY.
--
-- 1. **`tributes.status` has no writer after intake.** `intake.registrar` writes
--    the row once, with the manifest's status ('draft'). `funnel.store` then
--    appends every transition to `lifecycle_events` and never touches the
--    tribute row again. So a tribute that the funnel sent to the Graveyard is
--    still 'draft' in the table Mission Control filters on, the Chronicle's
--    kill list (`chronicle.generator.select_kill_list`, which selects on
--    `tribute.status`) is empty by construction, and the Graveyard and
--    Cryochamber pages show nothing. The event log already holds the truth;
--    this migration makes the current-state column follow it, in the database,
--    so the two cannot drift no matter which caller writes next.
--
-- 2. **Any (from, to) pair is currently insertable**, including
--    graveyard -> victor. `lifecycle.states` derives the legal transition set
--    from the SPEC prose and refuses everything else — but it is a Python
--    module, and the database is what a second writer, a repair script or a
--    hand-typed row meets. SPEC §9's "never revived" is structural in
--    `lifecycle.states` (graveyard has zero outgoing transitions) and is now
--    structural here: no clause of this CHECK has `from_status = 'graveyard'`.
--
-- 3. **`actor` and `reason` were free text.** v1's own comment documents the
--    vocabulary (human | gamemaker | warden | allocator); an undocumented
--    fifth actor should be a reviewed migration, not a typo that lands. A
--    transition with a blank reason is a status change nobody has to justify.
--
-- The transition table below is a transcription of `lifecycle._TRANSITIONS`
-- (SPEC §7 status enum, SPEC §8-9 prose). It is duplicated knowledge, and that
-- is the deliberate trade: this is the same "the database is the last line of
-- the invariant, not the weaker of the two gates" argument D-057 made for the
-- mechanism floor. If the state machine ever gains a transition, this file's
-- successor is part of that change.
--
-- CHECKs land NOT VALID (bind every future write; leave prior rows to a
-- deliberate `validate constraint`). The trigger binds immediately.
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

-- ---------------------------------------------------------------------------
-- 1. Only the transitions the SPEC describes
-- ---------------------------------------------------------------------------
alter table public.lifecycle_events
  add constraint lifecycle_events_legal_transition
  check (
       (from_status is null       and to_status = 'draft')       -- intake
    or (from_status = 'draft'     and to_status = 'in_arena')
    or (from_status = 'in_arena'  and to_status in ('judged', 'cryo', 'graveyard'))
    or (from_status = 'judged'    and to_status in ('victor', 'cryo', 'graveyard'))
    or (from_status = 'victor'    and to_status = 'bench')
    or (from_status = 'bench'     and to_status in ('victor', 'cryo', 'graveyard'))
    or (from_status = 'cryo'      and to_status = 'in_arena')
    -- 'graveyard' appears nowhere on the left: permanent death (SPEC §9).
  )
  not valid;

alter table public.lifecycle_events
  add constraint lifecycle_events_actor_known
  check (actor in ('human', 'gamemaker', 'warden', 'allocator'))
  not valid;

alter table public.lifecycle_events
  add constraint lifecycle_events_reason_stated
  check (length(trim(reason)) > 0)
  not valid;

-- ---------------------------------------------------------------------------
-- 2. The event log advances the tribute's current status
-- ---------------------------------------------------------------------------
-- Two things happen on every append, in this order:
--   * the claimed `from_status` is checked against what the tribute actually
--     holds right now — an event that mis-states where the tribute was is a
--     lost or double-filed run, and it is refused rather than recorded;
--   * `tributes.status` is advanced to `to_status`.
-- The row lock serializes two writers appending to the same tribute, so the
-- pair cannot interleave into a status that neither event described.
create function public.apply_lifecycle_event() returns trigger
language plpgsql
set search_path = ''
as $$
declare
  held public.tribute_status;
begin
  select t.status into held
    from public.tributes t
   where t.id = new.tribute_id
     for update;

  if new.from_status is not null and new.from_status <> held then
    raise exception
      'lifecycle event % -> % for %, but % currently holds status %',
      new.from_status, new.to_status, new.tribute_id, new.tribute_id, held
      using hint =
        'The event log is the authority on how a tribute got where it is. '
        'A from_status that disagrees with the row is a re-filed or out-of-order '
        'run, not a transition — re-read the tribute before filing.';
  end if;

  update public.tributes
     set status = new.to_status
   where id = new.tribute_id;

  return null;  -- AFTER trigger: return value is ignored
end;
$$;

create trigger lifecycle_events_advance_status
  after insert on public.lifecycle_events
  for each row execute function public.apply_lifecycle_event();

comment on function public.apply_lifecycle_event() is
  'Keeps public.tributes.status equal to the last lifecycle_events row for that tribute (SPEC §7/§9). The append-only log is the authority; the column is its projection.';
