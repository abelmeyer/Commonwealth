"""Mission Control — Tier-1 Streamlit dashboard (SPEC §15, D-045 Tier B).

STRICTLY READ-ONLY. This package must never gain a write path: no insert,
update, delete, upsert, or RPC call against Supabase, and no UI control that
could move capital or change config (D-045 rejects write-capable UI; D-019
and D-030 are the invariants this surface must never cross). Only SELECT
queries appear anywhere below — that is the whole contract.

It reads system state (tributes, verdicts, lifecycle, ledger) from the
Supabase system-of-record (D-017) written by ``supabase/migrations/
20260803120000_system_of_record_v1.sql`` and
``20260805120000_mechanism_floor_and_sign.sql``. Market data and MLflow stay
out of scope — this package never touches ArcticDB or the trial counter.
"""
