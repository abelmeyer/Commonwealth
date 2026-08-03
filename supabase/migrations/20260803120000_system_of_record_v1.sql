-- System-of-record v1 (SPEC §16, D-017; drafted under D-041).
--
-- Scope: system STATE only — tributes, trials metadata, verdicts, lifecycle
-- transitions, allocations, fills, Ledger entries.
--   * MLflow remains THE trial counter (SPEC §3 hard rule 2). public.trials is
--     a queryable MIRROR of registered runs; nothing reads N from here.
--   * No secrets, no API keys, no market data in this database (SPEC §16,
--     RULES Amendment 2 §2). Market data lives in ArcticDB.
--   * Hot-path execution state stays local in the live process (D-017): every
--     write to these tables is asynchronous, after the fact, and must never
--     sit on the order path or block a risk check.
--   * RLS is enabled on every table with NO policies: PostgREST roles
--     (anon/authenticated) can read nothing; only the service-role key —
--     server-side, in .env, never committed — touches this schema. Realtime
--     publication for Mission Control is added when Mission Control lands.
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

-- ---------------------------------------------------------------------------
-- Enums (mirror the SPEC §7 manifest vocabulary; membership is the contract)
-- ---------------------------------------------------------------------------
create type public.district as enum ('D1', 'D2', 'D3');

create type public.strategy_family as enum
  ('carry', 'momentum', 'reversal', 'microstructure', 'event', 'vol', 'calibration');

create type public.tribute_status as enum
  ('draft', 'in_arena', 'judged', 'victor', 'bench', 'cryo', 'graveyard');

create type public.trial_kind as enum
  ('backtest', 'sweep_cell', 'revival', 'mentor_submission');

create type public.fill_liquidity as enum ('maker', 'taker');

-- ---------------------------------------------------------------------------
-- tributes — one row per tribute, mirroring the git manifest (SPEC §7).
-- The markdown manifest in the repo stays the human/git artifact of record for
-- content; this row is the queryable state Mission Control and the Warden read.
-- ---------------------------------------------------------------------------
create table public.tributes (
  id                    text primary key check (id ~ '^T-[0-9]{4,}$'),
  name                  text not null check (length(trim(name)) > 0),
  district              public.district not null,
  family                public.strategy_family not null,
  author                text not null,  -- human | mentor:<model> | mentor:mirofish
  status                public.tribute_status not null default 'draft',
  -- "No mechanism, no entry" (SPEC §7, CLAUDE.md intake invariant): a
  -- mechanism must be a paragraph, not a placeholder.
  mechanism             text not null check (length(trim(mechanism)) >= 40),
  predicted_sign        text,
  horizon               text,
  universe              text,
  sizing                text,
  kill_criteria         jsonb,           -- pre-committed at entry (SPEC §7)
  trials_at_entry       integer,         -- MLflow global counter snapshot at registration
  capacity_estimate_usd numeric,         -- filled by the Arena
  manifest_path         text not null,   -- repo path of the source manifest
  frontmatter           jsonb,           -- full parsed YAML, for lossless queries
  created_at            timestamptz not null default now(),
  updated_at            timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- trials — metadata mirror of MLflow-registered trials. NOT the counter.
-- ---------------------------------------------------------------------------
create table public.trials (
  mlflow_run_id text primary key,
  tribute_id    text not null references public.tributes (id),
  family        public.strategy_family not null,
  district      public.district not null,
  kind          public.trial_kind not null,
  git_sha       text not null,
  data_start    date not null,
  data_end      date not null check (data_end >= data_start),
  created_at    timestamptz not null default now()
);

comment on table public.trials is
  'Mirror of MLflow runs for joins/Realtime. The DSR denominator N is read from MLflow, never from this table (SPEC §3).';

-- ---------------------------------------------------------------------------
-- verdicts — Gamemaker judgments. Every verdict reports its trial count
-- (RULES §7: every judged tribute is reported, with its trial count).
-- ---------------------------------------------------------------------------
create table public.verdicts (
  id              bigint generated always as identity primary key,
  tribute_id      text not null references public.tributes (id),
  outcome         public.tribute_status not null
                    check (outcome in ('victor', 'bench', 'cryo', 'graveyard')),
  dsr             numeric,
  pbo             numeric,
  n_trials        integer not null check (n_trials > 0),  -- MLflow N at judgment
  stats           jsonb,   -- plateau check, regime slices, cost attribution refs
  prosecutor_memo text,    -- repo path / link to the memo
  judged_at       timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- lifecycle_events — append-only status transition log (Graveyard/Cryochamber
-- history, Warden revivals). The tribute row holds current state; this holds
-- how it got there.
-- ---------------------------------------------------------------------------
create table public.lifecycle_events (
  id          bigint generated always as identity primary key,
  tribute_id  text not null references public.tributes (id),
  from_status public.tribute_status,           -- null = intake
  to_status   public.tribute_status not null,
  reason      text not null,
  actor       text not null,                   -- human | gamemaker | warden | allocator
  occurred_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- allocations — capital assignments. Only the allocator + human approval move
-- capital (CLAUDE.md): the approving human and the DECISIONS.md entry are
-- part of the row, not an afterthought.
-- ---------------------------------------------------------------------------
create table public.allocations (
  id             bigint generated always as identity primary key,
  tribute_id     text not null references public.tributes (id),
  weight         numeric not null check (weight >= 0 and weight <= 1),
  capital_usd    numeric not null check (capital_usd >= 0),
  approved_by    text not null check (length(trim(approved_by)) > 0),
  decision_ref   text not null,  -- DECISIONS.md entry recording the approval
  effective_from timestamptz not null,
  created_at     timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- fills — live executions, written asynchronously after the fact. Carries the
-- two-timestamp rule into the system of record: event_ts is the venue's clock,
-- known_ts is when OUR system knew (SPEC §5).
-- ---------------------------------------------------------------------------
create table public.fills (
  id         bigint generated always as identity primary key,
  tribute_id text references public.tributes (id),  -- null = manual/untagged fill
  venue      text not null,
  symbol     text not null,
  side       text not null check (side in ('buy', 'sell')),
  qty        numeric not null check (qty > 0),
  price      numeric not null check (price > 0),
  fee        numeric,
  liquidity  public.fill_liquidity,
  order_ref  text,
  event_ts   timestamptz not null,
  known_ts   timestamptz not null,
  raw        jsonb,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- ledger — running costs (LLM API, infra, data, fees). Feeds the D-012
-- hardware gate: no local-LLM box until LLM spend > $100/mo for 3 months.
-- ---------------------------------------------------------------------------
create table public.ledger (
  id         bigint generated always as identity primary key,
  entry_date date not null,
  category   text not null check (category in ('llm_api', 'infra', 'market_data', 'fees', 'other')),
  amount_usd numeric not null,
  notes      text,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Indexes on the read paths (Warden scans, Mission Control, attribution)
-- ---------------------------------------------------------------------------
create index trials_tribute_idx on public.trials (tribute_id);
create index trials_scope_idx on public.trials (family, district);
create index verdicts_tribute_idx on public.verdicts (tribute_id);
create index lifecycle_tribute_idx on public.lifecycle_events (tribute_id, occurred_at);
create index allocations_tribute_idx on public.allocations (tribute_id, effective_from);
create index fills_event_ts_idx on public.fills (event_ts);
create index fills_tribute_idx on public.fills (tribute_id);
create index ledger_date_idx on public.ledger (entry_date);
create index tributes_status_idx on public.tributes (status);

-- ---------------------------------------------------------------------------
-- updated_at maintenance for the one mutable table
-- ---------------------------------------------------------------------------
create function public.set_updated_at() returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

create trigger tributes_set_updated_at
  before update on public.tributes
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- RLS: enabled everywhere, zero policies. anon/authenticated see nothing;
-- only the service-role key (server-side .env) reads or writes.
-- ---------------------------------------------------------------------------
alter table public.tributes enable row level security;
alter table public.trials enable row level security;
alter table public.verdicts enable row level security;
alter table public.lifecycle_events enable row level security;
alter table public.allocations enable row level security;
alter table public.fills enable row level security;
alter table public.ledger enable row level security;
