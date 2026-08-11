-- Observatory regime readings: the history the allocator's hysteresis needs.
-- Drafted 2026-08-11 by the schema audit (docs/schema-audit.md, finding 15).
--
-- WHAT THIS ADDS, AND WHY.
--
-- `observatory.RegimeEngine` is stateless and computes a reading on demand;
-- **nothing anywhere in this repo persists one.** Three merged consumers need a
-- history rather than a single reading:
--
--   * `allocator.regime.resolve_regime` withholds a tilt until a candidate
--     regime has persisted >= 5 days and caps rotations at one per N days
--     (RULES §5). Both rules are computed over a sequence of
--     `RegimeObservation`s spanning days — a daily loop that recomputes only
--     today's reading can never satisfy them.
--   * `observatory.memo_generator.generate_memo` renders a QUARTER of regime
--     history for the SPEC §13 top-down memo.
--   * `mission_control.local_sources.latest_regime_gate` currently substitutes
--     the Gamemaker's regime-split gate for a live reading, and says so in its
--     docstring, because there is nothing else to read.
--
-- WHY THIS IS SYSTEM STATE AND NOT MARKET DATA. CLAUDE.md and SPEC §16 keep
-- market data out of this database; ArcticDB holds the tape. A row here is one
-- LABEL plus the handful of scalar feature values and thresholds that produced
-- it — the evidence for a decision the allocator makes, at most one per as-of
-- instant, not a series anyone could trade from or reconstruct a price series
-- out of. `unique (as_of)` is what keeps that true structurally: this table
-- cannot become a feed, and it cannot hold two competing readings for the same
-- instant with someone free to cite the flattering one.
--
-- WHAT IS DELIBERATELY NOT CONSTRAINED. The regime vocabulary
-- (`observatory.metrics.REGIME_LABELS`) is documented append-only, and
-- `allocator.regime` deliberately "treats the label as opaque — the Observatory
-- owns the vocabulary, and hard-coding a regime taxonomy here would mean two
-- places to change when it grows." Enumerating the labels in a CHECK would make
-- this file the third place. `label` is therefore constrained to be present and
-- non-empty, and no more.
--
-- SPEC §13 calls the model interpretable, and interpretable means the evidence
-- travels with the verdict: `features`, `thresholds` and `explanation` are NOT
-- NULL and non-empty, so a bare label with no reason cannot be stored.
--
-- Nothing writes this table yet. It is drafted because three merged modules
-- read a history that does not exist; the loop that fills it is Phase 5/7 work.
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

create table public.regime_readings (
  id          bigint generated always as identity primary key,
  -- The instant the reading is AS OF (observatory.RegimeReading.as_of), which
  -- is a known_ts: the engine labels using only data known by then (SPEC §5,
  -- two-timestamp rule).
  as_of       timestamptz not null,
  label       text not null check (length(trim(label)) > 0),
  confidence  numeric not null check (confidence >= 0 and confidence <= 1),
  -- observatory.metrics names -> values, for EVERY feature computed, not just
  -- the winning one.
  features    jsonb not null
                check (jsonb_typeof(features) = 'object' and features <> '{}'::jsonb),
  thresholds  jsonb not null
                check (jsonb_typeof(thresholds) = 'object' and thresholds <> '{}'::jsonb),
  explanation text not null check (length(trim(explanation)) > 0),
  -- Which EngineConfig produced it: a threshold change makes an old reading
  -- unreproducible, and a reading nobody can reproduce is not evidence.
  engine_config jsonb,
  created_at  timestamptz not null default now(),

  constraint regime_readings_one_per_instant unique (as_of)
);

comment on table public.regime_readings is
  'One Observatory reading per as-of instant (SPEC §13). Evidence for allocator tilts and Cryochamber revival predicates — never market data; the tape lives in ArcticDB.';

create index regime_readings_as_of_idx on public.regime_readings (as_of desc);

-- RLS: enabled, zero policies — service-role key only (D-041).
alter table public.regime_readings enable row level security;
