"""The Capitol — the project's visual layer (``docs/visual-layer.md``, D-118).

Two halves, deliberately separated by a file boundary rather than a function
call: ``capitol/export/`` (Python, reads the repo and writes provenance-stamped
JSON snapshots) and ``capitol/site/`` (a zero-build static site that reads only
those snapshots). The site therefore has no database client, no credentials and
no server — read-only is *physical* here, not merely asserted (D-030).

Nothing under ``capitol/`` may import ``mission_control``: that package is
deleted the moment this lands (D-119), so the reader logic it owned was copied
into ``capitol/export/`` rather than imported. ``tests/capitol`` enforces this.
"""
