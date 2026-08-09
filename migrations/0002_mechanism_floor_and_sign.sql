-- 0002_mechanism_floor_and_sign.sql
--
-- Portable mirror of
-- supabase/migrations/20260805120000_mechanism_floor_and_sign.sql (D-057,
-- ratified 2026-08-05): mechanism floor 40 -> 200 chars; predicted_sign
-- pinned to a binary enum. Forward-only: this ALTERS the shape 0001
-- created; 0001 itself is never edited.
--
-- v1's 40-character CHECK admitted "Momentum works because investors
-- underreact" (43 chars) — a belief that answers neither of SPEC §7's two
-- questions (who pays us, and why they keep doing it). The database is the
-- last line of the "no mechanism, no entry" invariant, so it must agree
-- with tools/lint_manifests.py's 200-char floor rather than being the
-- weaker of the two gates.
--
-- predicted_sign was free text in v1. It exists to PRE-REGISTER the
-- direction of the claim, which is the whole defence against post-hoc
-- sign-flipping (flip the sign after seeing results and you have silently
-- doubled your trials). A nullable free-text column cannot enforce that; a
-- binary enum can.
--
-- SQLite has no ALTER TABLE ... DROP CONSTRAINT and no way to widen or
-- replace a CHECK constraint in place; the standard SQLite migration idiom
-- (per the SQLite docs' "Making Other Kinds Of Table Schema Changes"
-- procedure) is rebuild-and-swap: create the new shape, copy data across,
-- drop the old table, rename the new one in. Foreign keys from trials/
-- verdicts/lifecycle_events/allocations/fills to tributes(id) require
-- foreign_keys to be OFF for the duration of the swap (SQLite refuses to
-- drop a table that is currently referenced), restored immediately after.
PRAGMA foreign_keys = OFF;

create table tributes_new (
  id                    text primary key,
  name                  text not null,
  district              text not null check (district in ('D1', 'D2', 'D3')),
  family                text not null check (family in
                          ('carry', 'momentum', 'reversal', 'microstructure', 'event', 'vol', 'calibration')),
  author                text not null,
  status                text not null default 'draft' check (status in
                          ('draft', 'in_arena', 'judged', 'victor', 'bench', 'cryo', 'graveyard')),
  mechanism             text not null check (length(trim(mechanism)) >= 200),
  predicted_sign        text check (predicted_sign in ('positive', 'negative')),
  horizon               text,
  universe              text,
  sizing                text,
  kill_criteria         text,
  trials_at_entry       integer,
  capacity_estimate_usd real,
  manifest_path         text not null,
  frontmatter           text,
  created_at            text not null default current_timestamp,
  updated_at            text not null default current_timestamp,
  check (id like 'T-%'),
  check (length(trim(name)) > 0)
);

insert into tributes_new (
  id, name, district, family, author, status, mechanism, predicted_sign,
  horizon, universe, sizing, kill_criteria, trials_at_entry,
  capacity_estimate_usd, manifest_path, frontmatter, created_at, updated_at
)
select
  id, name, district, family, author, status, mechanism, predicted_sign,
  horizon, universe, sizing, kill_criteria, trials_at_entry,
  capacity_estimate_usd, manifest_path, frontmatter, created_at, updated_at
from tributes;

drop table tributes;
alter table tributes_new rename to tributes;

-- DROP TABLE removes indexes/triggers bound to the dropped table; the
-- rename does not restore them, so both are recreated here.
create index tributes_status_idx on tributes (status);

create trigger tributes_set_updated_at
after update on tributes
for each row
begin
  update tributes set updated_at = current_timestamp where id = old.id;
end;

PRAGMA foreign_keys = ON;
