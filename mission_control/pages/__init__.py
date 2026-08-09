"""Mission Control's SPEC §15 sub-pages (Track: pages, D-045 Tier B).

Every module here is STRICTLY READ-ONLY, same invariant as the rest of the
package: pages render data fetched via
:class:`mission_control.data.MissionControlReader` and nothing here ever
calls a write-capable Supabase method.
``tests/mission_control/test_readonly_guard.py`` globs this whole package,
so a module added here is covered by the guard the day it lands.
"""
