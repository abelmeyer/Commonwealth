-- 0003_tributes_id_not_null.sql
--
-- Found by the AO intake<->schema seam audit (tests/integration_schema/):
-- systematically checking "every NOT NULL column the schema demands is one
-- intake actually supplies" against the REAL migrated schema surfaced that
-- `tributes.id` was never actually enforced NOT NULL here, even though it
-- is the primary key.
--
-- Root cause is a dialect-translation gap, not an intake bug. The live
-- Postgres original (supabase/migrations/20260803120000_system_of_record_v1.sql)
-- declares `id text primary key check (id ~ '^T-[0-9]{4,}$')` — in Postgres,
-- a PRIMARY KEY constraint always implies NOT NULL, on any column type. In
-- SQLite, PRIMARY KEY only implies NOT NULL for the special case
-- `INTEGER PRIMARY KEY` (the rowid alias); a `TEXT PRIMARY KEY` column
-- accepts NULL unless NOT NULL is written explicitly. 0001's translation
-- (`migrations/README.md`'s documented "enum types -> TEXT + CHECK" etc.
-- dialect table did not call this one out) carried the Postgres text over
-- verbatim and lost the implicit constraint in the process — confirmed by
-- inserting a row with a NULL id into the migrated SQLite schema and
-- watching it succeed. The live Postgres project was never exposed to this;
-- this migration brings the SQLite mirror back into agreement with it.
--
-- Same SQLite limitation as 0002 applies (no ALTER TABLE ... to add a
-- column-level NOT NULL in place), so this is the same rebuild-and-swap
-- procedure: create the new shape, copy data across (a table containing a
-- NULL id could not survive the copy, which is the point), drop the old
-- table, rename the new one in.
PRAGMA foreign_keys = OFF;

create table tributes_new (
  id                    text not null primary key,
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
-- rename does not restore them, so both are recreated here (same as 0002).
create index tributes_status_idx on tributes (status);

create trigger tributes_set_updated_at
after update on tributes
for each row
begin
  update tributes set updated_at = current_timestamp where id = old.id;
end;

PRAGMA foreign_keys = ON;
