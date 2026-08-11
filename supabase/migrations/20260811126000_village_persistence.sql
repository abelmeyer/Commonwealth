-- Victors' Village persistence: the two stores the Allocator/Report loop names
-- as missing, plus the pod identity they both hang off.
-- Drafted 2026-08-11 by the schema audit (docs/schema-audit.md, findings 16-18).
--
-- WHAT THIS ADDS, AND WHY.
--
-- `flows.allocator_flow.default_dependencies()` refuses to run and names its
-- own gap: "a place that persists settled LiveReturnObservations per pod, and a
-- place that persists reconcile.ReconciliationReport runs per pod ... do not
-- exist in this repo yet." Both are read once a day (SPEC §16 loop 5) or once
-- an hour (SPEC §12), by a reporting loop, off the order path — which is
-- exactly the shape CLAUDE.md permits in this database. Neither is drafted from
-- imagination: the columns are the fields of the merged dataclasses
-- (`allocator.performance.LiveReturnObservation`, `reconcile.report
-- .ReconciliationReport`).
--
-- WHAT IS DELIBERATELY NOT HERE.
--
--   * **No risk limits and no mandates.** A pod's boundary
--     (`village.mandate.Mandate`: order size, position, gross/net notional,
--     daily loss) stays a human-committed YAML file passed to `PreTradeGate` by
--     path. CLAUDE.md forbids modifying risk limits without explicit human
--     instruction; a limit that lives in a table is a limit an automated writer
--     could move. `mandate_path` records WHERE the mandate is, never what it says.
--   * **No live-trading flag.** There is no `live` boolean on `pods`. Enabling
--     live trading is a human act recorded in DECISIONS.md and enforced at the
--     API-key level (SPEC §5 hard rule); a column that flips it would be a
--     second, quieter authority.
--   * **No orders, no positions, no fills-in-flight.** Hot-path execution state
--     stays local in the live process (D-017). `execution/` and the paper
--     adapter write their own append-only audit ledger (`village.ledger`), and
--     that stays a file.
--   * **No daily shadow P&L.** `bench.journal` writes `ShadowDay` records into
--     the hash-chained `village.ledger` on purpose ("evidence that can be
--     edited after the fact is not evidence"); a Postgres mirror would be an
--     editable second copy of the record a tribute gets killed on. It stays a file.
--
-- Nothing writes these tables yet — the Village execution shell is Phase 5/7.
-- They are drafted now because the merged loop above cannot be wired without
-- them, and because the invariants below are much easier to install before the
-- first row than after.
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

-- ---------------------------------------------------------------------------
-- pods — the missing join between a tribute and the capital trading its edge.
-- Everything live is keyed by pod_id (village.mandate, execution.messages,
-- bench.records.ShadowDay, allocator weights); everything judged is keyed by
-- tribute_id (public.allocations included). Nothing in the repo maps between
-- them, so a pod's live performance cannot currently be attributed to the
-- tribute whose mechanism it is testing.
-- ---------------------------------------------------------------------------
create table public.pods (
  pod_id        text primary key check (length(trim(pod_id)) > 0),
  tribute_id    text not null references public.tributes (id),
  venue         text not null check (length(trim(venue)) > 0),
  -- Repo path of the human-committed village.mandate YAML. The path, never the
  -- limits (see the header).
  mandate_path  text not null check (length(trim(mandate_path)) > 0),
  opened_at     timestamptz not null default now(),
  closed_at     timestamptz,
  created_at    timestamptz not null default now(),

  constraint pods_closed_after_opened check (closed_at is null or closed_at >= opened_at)
);

comment on table public.pods is
  'One live/paper pod and the tribute it trades for. Identity and provenance only — no risk limits, no live flag (both are human-owned, outside this database).';

create index pods_tribute_idx on public.pods (tribute_id);

-- ---------------------------------------------------------------------------
-- reconciliation_runs — SPEC §12: "any mismatch alerts and halts new orders."
-- The report is a value object today (reconcile.report.ReconciliationReport)
-- and evaporates when the process ends, so the morning report cannot say which
-- pods were halted, and `halt_trading` survives nowhere.
--
-- The CHECKs make the SPEC §12 rule unrepresentable-if-false rather than
-- merely computed: a row cannot claim it is clean while carrying discrepancies,
-- cannot claim discrepancies while trading on, and cannot under-report the
-- count relative to the detail it stores.
-- ---------------------------------------------------------------------------
create table public.reconciliation_runs (
  id            bigint generated always as identity primary key,
  pod_id        text not null references public.pods (pod_id),
  -- When the reconciliation ran (SPEC §12 cadence: hourly).
  ran_at        timestamptz not null,
  clean         boolean not null,
  halt_trading  boolean not null,
  fill_discrepancy_count     integer not null default 0 check (fill_discrepancy_count >= 0),
  position_discrepancy_count integer not null default 0 check (position_discrepancy_count >= 0),
  -- Discrepancy.to_dict() per element: category, symbol, key, detail. The
  -- report "must never say only 'mismatch' without saying what the numbers were."
  discrepancies jsonb not null default '[]'::jsonb
                  check (jsonb_typeof(discrepancies) = 'array'),
  created_at    timestamptz not null default now(),

  constraint reconciliation_runs_clean_means_no_discrepancies
    check (clean = (fill_discrepancy_count + position_discrepancy_count = 0)),
  -- SPEC §12, verbatim: any mismatch halts new orders.
  constraint reconciliation_runs_mismatch_halts
    check (halt_trading = (not clean)),
  constraint reconciliation_runs_detail_matches_counts
    check (jsonb_array_length(discrepancies)
           = fill_discrepancy_count + position_discrepancy_count),
  -- Target for the composite foreign key on pod_returns below.
  constraint reconciliation_runs_id_pod unique (id, pod_id)
);

create index reconciliation_runs_pod_idx on public.reconciliation_runs (pod_id, ran_at desc);

-- ---------------------------------------------------------------------------
-- pod_returns — settled, reconciled daily net returns: the ONLY evidence
-- SPEC §11 lets size capital ("scales with live (never backtest) performance").
--
-- `allocator.performance.LiveReturnObservation` requires a non-empty
-- `reconciliation_id` precisely so that producing one from a backtest means
-- fabricating an identifier — the package's own docstring calls that "the
-- honest limit of what code can enforce". A database can enforce more: here the
-- stamp is a FOREIGN KEY, so the identifier cannot be fabricated at all, and it
-- is a COMPOSITE key on (id, pod_id), so a pod cannot cite another pod's
-- reconciliation.
-- ---------------------------------------------------------------------------
create table public.pod_returns (
  id                bigint generated always as identity primary key,
  pod_id            text not null,
  -- Daily mark, stamped with when the settled return became KNOWABLE, never
  -- with an event time (SPEC §5, and allocator.performance's own rule).
  known_ts          date not null,
  -- Net of fees, slippage and funding — the SPEC §12 attribution table's Net
  -- row. A return at or below -100% is a reconciliation failure, not an input.
  net_return        numeric not null check (net_return > -1),
  reconciliation_id bigint not null,
  created_at        timestamptz not null default now(),

  -- One settled return per pod per day: a second row for the same day would
  -- double-count it in every statistic downstream (same rule bench.journal
  -- enforces for shadow days).
  constraint pod_returns_one_per_day unique (pod_id, known_ts),
  constraint pod_returns_reconciled
    foreign key (reconciliation_id, pod_id)
    references public.reconciliation_runs (id, pod_id)
);

comment on table public.pod_returns is
  'Settled, reconciled daily net returns per pod (SPEC §11). Every row cites the reconciliation run that settled it; a backtest cannot produce one because it cannot produce that row.';

create index pod_returns_pod_idx on public.pod_returns (pod_id, known_ts desc);

-- ---------------------------------------------------------------------------
-- allocation_proposals — what the Allocator/Report loop PROPOSED, never applied.
--
-- `public.allocations` is the approved capital move: it requires an
-- `approved_by` and a DECISIONS.md reference, because "only the allocator +
-- human approval move capital". A proposal has neither and must not be stored
-- there. `observatory.memo_records.TiltProposal` reads a history of these for
-- the quarterly memo and there is nowhere to read it from.
--
-- `applied` exists and is pinned FALSE by a CHECK. That is not decoration: it
-- means no writer, however confused, can record through this table that capital
-- moved. Capital moves are rows in `public.allocations`, with a human's name on
-- them. (Same construction as `bench.exit`'s filed proposals: "applied is False
-- in the payload and this package has no code that sets it True.")
-- ---------------------------------------------------------------------------
create table public.allocation_proposals (
  id                  bigint generated always as identity primary key,
  as_of               date not null,
  -- pod_id -> weight, as allocator.AllocationResult produced them.
  weights             jsonb not null
                        check (jsonb_typeof(weights) = 'object' and weights <> '{}'::jsonb),
  effective_regime    text,
  candidate_regime    text,
  rotated             boolean not null default false,
  -- Why this proposal is what it is (AllocationResult.explain / the rotation
  -- decision's reason). A proposal with no stated reason is a number nobody
  -- can argue with.
  reason              text not null check (length(trim(reason)) > 0),
  -- RULES §5 pre-registration the tilt table cites.
  preregistration_ref text not null check (length(trim(preregistration_ref)) > 0),
  applied             boolean not null default false check (applied = false),
  created_at          timestamptz not null default now(),

  -- One proposal per day. A second proposal for the same date is a re-run, and
  -- keeping both would let a reader pick the flattering one after the fact.
  constraint allocation_proposals_one_per_day unique (as_of)
);

comment on table public.allocation_proposals is
  'Proposed pod weights from the SPEC §16 loop 5 report. PROPOSALS ONLY — applied is CHECK-pinned false; approved capital moves are rows in public.allocations.';

-- ---------------------------------------------------------------------------
-- RLS: enabled, zero policies — service-role key only (D-041).
-- ---------------------------------------------------------------------------
alter table public.pods enable row level security;
alter table public.reconciliation_runs enable row level security;
alter table public.pod_returns enable row level security;
alter table public.allocation_proposals enable row level security;
