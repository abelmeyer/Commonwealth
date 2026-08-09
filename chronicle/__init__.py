"""The Chronicle — the public research log generator (RULES §7, SPEC §15/§19).

RULES §7, verbatim: "Every judged tribute is reported — alive, cryo, or dead
— with its trial count. The Graveyard and Cryochamber are public pages of the
final write-up. Failed holdouts are published. No result is deleted, re-run
to a better seed, or quietly re-parameterized."

This package turns tribute records (SPEC §7 manifests) and Gamemaker verdicts
(``gamemaker.verdict.Verdict``) into that write-up: Markdown with Dataview-valid
YAML frontmatter (Obsidian reads the repo as a vault, SPEC §16), covering the
kill list with causes of death, the global trial counter, raw vs. deflated
Sharpe side by side, and one page per tribute.

The honesty property this package exists to guarantee: **a tribute that died
must appear with its cause, and there is no code path that can render a
verdict while omitting a failed gate or a graveyard entry.** Every renderer in
:mod:`chronicle.render` takes the *entire* set of entries handed to it and
iterates over *all* of them, and every gate on a verdict, unconditionally —
there is no filter step anywhere in this package that can silently drop a
record. ``tests/chronicle/test_honesty.py`` proves it against a mixed set of
victors, cryo, and graveyard tributes.

This package is read-only and has no write access to ``tributes``,
``verdicts``, or any other system-of-record table (SPEC §16: Supabase schema
changes go through versioned migrations only, never this package).
"""
from __future__ import annotations
