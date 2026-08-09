# migrations/

Portable, SQLite-testable mirror of the system-of-record schema. Every file
here is a numbered, forward-only SQL migration (`NNNN_description.sql`,
applied strictly in ascending numeric order; a later change is always a new
file, never an edit to one already committed).

**This directory does not replace `supabase/migrations/`.** The live
system-of-record is Postgres on Supabase (D-017), applied by the operator
through reviewed migrations under `supabase/migrations/` — that remains the
deployed source of truth and nothing here changes it. The problem this
directory solves is narrower: `supabase/migrations/` is Postgres-only and
reachable only from the operator's machine or the Supabase MCP, so nothing
in CI has ever applied it and checked that its column set actually matches
what `intake/` writes and `mission_control/data.py` reads — the only thing
exercising those shapes in tests was a hand-maintained fake client
(`tests/intake/fakes.py`, `tests/mission_control/fakes.py`), which can drift
from the real schema silently. SPEC §5 explicitly allows "Postgres (or
SQLite v1) for system state", so this schema targets SQLite:
`tests/migrations/` applies every file here in order to an in-memory
database and asserts the result against the actual `intake`/
`mission_control` consumer code — not a copy of it — so a future change to
either consumer that this schema no longer supports fails a test instead of
surfacing as a runtime error against the real database.

Each file here mirrors one already-reviewed, FINAL schema decision from the
Postgres migrations (0001 mirrors D-041's `20260803120000_system_of_record_v1.sql`,
0002 mirrors D-057's `20260805120000_mechanism_floor_and_sign.sql`) —
translated to SQLite dialect, not redesigned. This track does not introduce
new schema methodology; see each file's header comment for the exact
Postgres -> SQLite translation made and why.

Applying these files to a real database is an operator action (never done
by a worker session, per CLAUDE.md): e.g. `sqlite3 data/local.db < migrations/0001_system_of_record.sql`,
then subsequent files in order. `tests/migrations/` is the only automated
consumer.
