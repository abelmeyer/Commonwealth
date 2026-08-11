-- The crystallized holdout boundary, held where RULES §1 can be enforced.
-- Drafted 2026-08-11 by the schema audit (docs/schema-audit.md, findings 8-9).
--
-- WHAT THIS ADDS, AND WHY.
--
-- D-120 (red-team H2, merged 2026-08-10) made `intake.registrar` crystallize
-- each tribute's exact holdout dates at the instant of registration and write
-- the snapshot into both the manifest file and the row. In the row it lands
-- inside the `frontmatter` jsonb blob and nowhere else, which leaves the single
-- most consequential fact in this database — where the locked data begins —
-- unqueryable, unconstrained, and, worse than either, **re-computable**.
--
-- 1. **Promoted, not moved.** `holdout_snapshot` is a STORED GENERATED column
--    over `frontmatter -> 'holdout_snapshot'`. `holdout.boundary.MANIFEST_KEY`
--    is that key; `HoldoutBoundary.from_snapshot()` reads exactly this shape.
--    No writer changes.
--
-- 2. **A registered tribute has a boundary.** `holdout.boundary` refuses to
--    proceed without one ("a holdout we cannot enforce"), and
--    `boundary_from_manifest` raises rather than inventing one. A row with no
--    snapshot is a tribute no reader can be checked against, so the row is
--    refused here as well.
--
-- 3. **The boundary locks something, and locks the right thing.**
--    `HoldoutBoundary.__post_init__` rejects a boundary with neither a forward
--    boundary nor a locked interval ("indistinguishable from having no holdout
--    at all"); the district in the snapshot must be the district on the row,
--    because a D1 boundary crystallized onto a D2 tribute locks the wrong two
--    years. Both are transcribed here.
--
-- 4. **THE ONE THAT CHANGES BEHAVIOUR — read this before applying.**
--    `TributeRegistrar.register()` is an upsert keyed on `id`, and
--    `_row_from_validated` calls `crystallize(..., now())` on every call. So
--    re-running intake on an already-registered manifest today recomputes the
--    boundary from the LATER instant and silently overwrites it — moving the
--    holdout forward and making data that was locked readable. That is exactly
--    the failure D-120's own docstring names ("recomputing it later would move
--    it, which is the whole failure mode RULES §1 exists to prevent"); the code
--    documents the danger and the upsert re-introduces it. The trigger below
--    refuses any UPDATE that changes a snapshot already on the row.
--
--    Consequence, plainly: after this migration, re-registering an existing
--    tribute RAISES instead of quietly succeeding. The intended fix on the code
--    side is to re-register with the ORIGINAL instant
--    (`register(validated, registered_at=<the stored registered_at>)`), which
--    reproduces the same snapshot and is allowed. Until that lands, a
--    re-registration is a loud failure rather than a silent boundary move —
--    which is the correct direction for the one rule this project cannot
--    recover from breaking.
--
-- CHECKs land NOT VALID: they bind every future insert and update and do not
-- re-litigate rows written before them (the tributes registered before D-120
-- carry no snapshot and cannot retroactively acquire an honest one — their
-- absence is a fact about them, not something a migration may paper over).
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

-- ---------------------------------------------------------------------------
-- 1. Promoted out of the blob (derived — never written directly)
-- ---------------------------------------------------------------------------
alter table public.tributes
  add column holdout_snapshot jsonb
    generated always as (frontmatter -> 'holdout_snapshot') stored;

comment on column public.tributes.holdout_snapshot is
  'The RULES §1 boundary crystallized at registration (holdout.boundary.HoldoutBoundary.to_snapshot). Derived from frontmatter; write frontmatter, never this.';

-- ---------------------------------------------------------------------------
-- 2. A registered tribute has an enforceable boundary
-- ---------------------------------------------------------------------------
alter table public.tributes
  add constraint tributes_holdout_snapshot_present
  check (
    jsonb_typeof(frontmatter -> 'holdout_snapshot') = 'object'
    and frontmatter -> 'holdout_snapshot' ->> 'district' is not null
    and frontmatter -> 'holdout_snapshot' ->> 'registered_at' is not null
  )
  not valid;

-- 3. It locks something (HoldoutBoundary.__post_init__) ...
alter table public.tributes
  add constraint tributes_holdout_snapshot_locks_something
  check (
    frontmatter -> 'holdout_snapshot' is null
    or frontmatter -> 'holdout_snapshot' ->> 'forward_boundary' is not null
    or jsonb_array_length(
         coalesce(frontmatter -> 'holdout_snapshot' -> 'locked_intervals', '[]'::jsonb)
       ) > 0
  )
  not valid;

-- ... and it locks THIS tribute's district.
alter table public.tributes
  add constraint tributes_holdout_snapshot_matches_district
  check (
    frontmatter -> 'holdout_snapshot' is null
    or frontmatter -> 'holdout_snapshot' ->> 'district' = district::text
  )
  not valid;

-- ---------------------------------------------------------------------------
-- 4. Crystallized means crystallized
-- ---------------------------------------------------------------------------
create function public.freeze_holdout_snapshot() returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if old.frontmatter -> 'holdout_snapshot' is not null
     and new.frontmatter -> 'holdout_snapshot'
         is distinct from old.frontmatter -> 'holdout_snapshot'
  then
    raise exception
      'tribute %: the holdout boundary was crystallized at registration and may not be recomputed (RULES §1, D-120)',
      old.id
      using
        detail = format(
          'stored: %s; attempted: %s',
          old.frontmatter -> 'holdout_snapshot',
          new.frontmatter -> 'holdout_snapshot'
        ),
        hint =
          'Re-register with the ORIGINAL instant — '
          'intake.registrar.register(validated, registered_at=<stored registered_at>) — '
          'which reproduces the same snapshot. Recomputing it from "now" moves the '
          'boundary forward and unlocks data that was locked.';
  end if;
  return new;
end;
$$;

create trigger tributes_freeze_holdout_snapshot
  before update on public.tributes
  for each row execute function public.freeze_holdout_snapshot();

comment on function public.freeze_holdout_snapshot() is
  'Refuses any update that alters an existing tributes.frontmatter->holdout_snapshot (RULES §1: the boundary is a function of when the tribute entered).';
