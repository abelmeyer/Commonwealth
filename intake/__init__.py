"""Tribute intake: manifest -> validated record -> Supabase system-of-record row.

SPEC §7 / CLAUDE.md hard invariant: "a tribute without a mechanism paragraph is
rejected at intake, no exceptions." This package is the only code path from a
markdown+YAML manifest to a row in ``public.tributes``, and every path through
it runs the manifest through ``tools.lint_manifests`` before anything is
written (see :mod:`intake.manifest`, :mod:`intake.registrar`).
"""
