-- 0001_system_of_record.sql
--
-- Portable, SQLite-testable mirror of the system-of-record schema that is
-- actually LIVE on Supabase (Postgres) via
-- supabase/migrations/20260803120000_system_of_record_v1.sql (D-017, D-041).
--
-- Why this directory exists alongside supabase/migrations/: the Supabase
-- project is Postgres and reachable only from the operator's machine/the
-- Supabase MCP, so nothing in CI has ever been able to apply it and check
-- that its column set actually matches what intake/ writes and
-- mission_control/data.py reads — the only thing exercising those shapes in
-- tests is a hand-maintained fake client (tests/intake/fakes.py,
-- tests/mission_control/fakes.py), which can drift from the real schema
-- silently. SPEC §5 explicitly allows "Postgres (or SQLite v1) for system
-- state", so this schema targets SQLite: `tests/migrations/` applies it to
-- an in-memory database and asserts the result against the live consumers.
-- This is NOT a replacement for supabase/migrations/ and does not change
-- what is deployed to Postgres — that remains the operator-applied,
-- reviewed source for the live project. Forward-only: once a migration file
-- lands here it is never edited again; a later change is a new numbered
-- file (0002_...sql and up), matching the versioned-migrations rule in
-- CLAUDE.md / D-017.
--
-- Dialect translation from the Postgres original (semantics preserved):
--   * enum types                 -> TEXT + CHECK (col IN (...))
--   * jsonb                      -> TEXT (JSON-encoded by the write path;
--                                   SQLite JSON1 availability is not
--                                   guaranteed on every interpreter this
--                                   must run on, so validity is enforced by
--                                   the caller, not a json_valid() CHECK)
--   * bigint generated as identity -> INTEGER PRIMARY KEY AUTOINCREMENT
--   * timestamptz default now()  -> TEXT default CURRENT_TIMESTAMP (UTC)
--   * row level security         -> Postgres-only; not applicable to a local
--                                   SQLite file. Access control for that
--                                   deployment shape is an operator/ops
--                                   concern, not a schema concern.
--
-- Mirrors the ORIGINAL v1 Postgres migration exactly, including its
-- mechanism floor (40 chars) and free-text predicted_sign — 0002 then
-- mirrors the real D-057 amendment that tightened both, the same two-step
-- history as the live schema.

create table tributes (
  id                    text primary key,
  name                  text not null,
  district              text not null check (district in ('D1', 'D2', 'D3')),
  family                text not null check (family in
                          ('carry', 'momentum', 'reversal', 'microstructure', 'event', 'vol', 'calibration')),
  author                text not null,
  status                text not null default 'draft' check (status in
                          ('draft', 'in_arena', 'judged', 'victor', 'bench', 'cryo', 'graveyard')),
  -- "No mechanism, no entry" (SPEC §7, CLAUDE.md intake invariant).
  mechanism             text not null check (length(trim(mechanism)) >= 40),
  predicted_sign        text,
  horizon               text,
  universe              text,
  sizing                text,
  kill_criteria         text,   -- JSON-encoded list; pre-committed at entry (SPEC §7)
  trials_at_entry       integer,   -- MLflow global counter snapshot at registration
  capacity_estimate_usd real,      -- filled by the Arena
  manifest_path         text not null,   -- repo path of the source manifest
  frontmatter           text,            -- full parsed YAML (JSON-encoded), for lossless queries
  created_at            text not null default current_timestamp,
  updated_at            text not null default current_timestamp,
  check (id like 'T-%'),
  check (length(trim(name)) > 0)
);

-- trials — metadata mirror of MLflow-registered trials. NOT the counter:
-- the DSR denominator N is read from MLflow only (SPEC §3 hard rule 2).
create table trials (
  mlflow_run_id text primary key,
  tribute_id    text not null references tributes (id),
  family        text not null check (family in
                  ('carry', 'momentum', 'reversal', 'microstructure', 'event', 'vol', 'calibration')),
  district      text not null check (district in ('D1', 'D2', 'D3')),
  kind          text not null check (kind in ('backtest', 'sweep_cell', 'revival', 'mentor_submission')),
  git_sha       text not null,
  data_start    text not null,
  data_end      text not null,
  created_at    text not null default current_timestamp,
  check (data_end >= data_start)
);

-- verdicts — Gamemaker judgments. Every verdict reports its trial count
-- (RULES §7: every judged tribute is reported, with its trial count).
create table verdicts (
  id              integer primary key autoincrement,
  tribute_id      text not null references tributes (id),
  outcome         text not null check (outcome in ('victor', 'bench', 'cryo', 'graveyard')),
  dsr             real,
  pbo             real,
  n_trials        integer not null check (n_trials > 0),  -- MLflow N at judgment
  stats           text,    -- JSON-encoded: plateau check, regime slices, cost attribution refs
  prosecutor_memo text,    -- repo path / link to the memo
  judged_at       text not null default current_timestamp
);

-- lifecycle_events — append-only status transition log (Graveyard/
-- Cryochamber history, Warden revivals). The tribute row holds current
-- state; this holds how it got there.
create table lifecycle_events (
  id          integer primary key autoincrement,
  tribute_id  text not null references tributes (id),
  -- nullable (null = intake); a CHECK against a NULL column value is
  -- satisfied regardless of the list, so no explicit null branch is needed.
  from_status text check (from_status in
                ('draft', 'in_arena', 'judged', 'victor', 'bench', 'cryo', 'graveyard')),
  to_status   text not null check (to_status in
                ('draft', 'in_arena', 'judged', 'victor', 'bench', 'cryo', 'graveyard')),
  reason      text not null,
  actor       text not null,   -- human | gamemaker | warden | allocator
  occurred_at text not null default current_timestamp
);

-- allocations — capital assignments. Only the allocator + human approval
-- move capital (CLAUDE.md): the approving human and the DECISIONS.md entry
-- are part of the row, not an afterthought.
create table allocations (
  id             integer primary key autoincrement,
  tribute_id     text not null references tributes (id),
  weight         real not null check (weight >= 0 and weight <= 1),
  capital_usd    real not null check (capital_usd >= 0),
  approved_by    text not null check (length(trim(approved_by)) > 0),
  decision_ref   text not null,   -- DECISIONS.md entry recording the approval
  effective_from text not null,
  created_at     text not null default current_timestamp
);

-- fills — live executions, written asynchronously after the fact. Carries
-- the two-timestamp rule into the system of record: event_ts is the
-- venue's clock, known_ts is when OUR system knew (SPEC §5).
create table fills (
  id         integer primary key autoincrement,
  tribute_id text references tributes (id),  -- null = manual/untagged fill
  venue      text not null,
  symbol     text not null,
  side       text not null check (side in ('buy', 'sell')),
  qty        real not null check (qty > 0),
  price      real not null check (price > 0),
  fee        real,
  liquidity  text check (liquidity in ('maker', 'taker')),  -- nullable; see from_status note above
  order_ref  text,
  event_ts   text not null,
  known_ts   text not null,
  raw        text,   -- JSON-encoded
  created_at text not null default current_timestamp
);

-- ledger — running costs (LLM API, infra, data, fees). Feeds the D-012
-- hardware gate: no local-LLM box until LLM spend > $100/mo for 3 months.
create table ledger (
  id         integer primary key autoincrement,
  entry_date text not null,
  category   text not null check (category in ('llm_api', 'infra', 'market_data', 'fees', 'other')),
  amount_usd real not null,
  notes      text,
  created_at text not null default current_timestamp
);

-- Indexes on the read paths (Warden scans, Mission Control, attribution)
create index trials_tribute_idx on trials (tribute_id);
create index trials_scope_idx on trials (family, district);
create index verdicts_tribute_idx on verdicts (tribute_id);
create index lifecycle_tribute_idx on lifecycle_events (tribute_id, occurred_at);
create index allocations_tribute_idx on allocations (tribute_id, effective_from);
create index fills_event_ts_idx on fills (event_ts);
create index fills_tribute_idx on fills (tribute_id);
create index ledger_date_idx on ledger (entry_date);
create index tributes_status_idx on tributes (status);

-- updated_at maintenance for the one mutable table. SQLite triggers cannot
-- assign to NEW inside a BEFORE trigger (unlike Postgres), so the standard
-- idiom is an AFTER UPDATE trigger that re-writes the row; recursive
-- triggers are off by default in SQLite, so this does not loop.
create trigger tributes_set_updated_at
after update on tributes
for each row
begin
  update tributes set updated_at = current_timestamp where id = old.id;
end;
