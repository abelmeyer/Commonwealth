-- Realtime: the tables Mission Control already subscribes to.
-- Drafted 2026-08-11 by the schema audit (docs/schema-audit.md, finding 14).
--
-- WHAT THIS ADDS, AND WHY.
--
-- The v1 migration deferred this in as many words: "Realtime publication for
-- Mission Control is added when Mission Control lands." Mission Control landed
-- (D-070), and `mission_control/realtime.py` opens a `postgres_changes` channel
-- per table in its `REALTIME_TABLES` — tributes, verdicts, lifecycle_events,
-- ledger. A table that is not in the `supabase_realtime` publication emits no
-- change events, so those subscriptions currently succeed and then stay silent
-- forever: the dashboard waits for a push that cannot arrive, and the failure
-- looks exactly like "nothing has happened yet".
--
-- RLS is unchanged and stays deny-all. Realtime authorizes `postgres_changes`
-- through RLS, so anon/authenticated subscribers still receive nothing;
-- Mission Control connects with the service-role key (server-side .env), which
-- is the only thing that reads this schema at all (D-041).
--
-- Replica identity is deliberately left at DEFAULT (primary key). The
-- subscriber only needs to know that a row changed so it can re-read through
-- `mission_control.data`; REPLICA IDENTITY FULL would put every column of
-- every update into the WAL to deliver an old-row image nothing consumes.
--
-- One statement per table so a failure names the table it failed on. If the
-- `supabase_realtime` publication does not exist on the project, this file
-- fails loudly and completely rather than half-subscribing.
--
-- Applied only via reviewed, versioned migrations (CLAUDE.md; never ad-hoc DDL).

alter publication supabase_realtime add table public.tributes;
alter publication supabase_realtime add table public.verdicts;
alter publication supabase_realtime add table public.lifecycle_events;
alter publication supabase_realtime add table public.ledger;
