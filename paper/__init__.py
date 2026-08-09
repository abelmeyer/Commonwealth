"""The final write-up skeleton (SPEC §18 Phase 8; RULES §7).

This package holds the paper's static methodology sections (``paper/sections/``,
written from the binding documents BEFORE any tribute was judged — see D-096:
no tribute was registered when this skeleton was committed) and the assembler
(``paper.build``) that splices Chronicle output (``chronicle/``, RULES §7's
public research log) into the structurally empty results sections.

The invariant this package exists to enforce: **no performance number in the
rendered paper is ever hand-written.** Every result table is generated at
build time from ``public.tributes`` / ``public.verdicts`` via ``chronicle``
(read-only by ``tests/chronicle/test_readonly_guard.py``), and the assembler
fails closed if a results-designated section carries a hand-written table or
omits a Chronicle page. ``paper/tests/test_build.py`` proves both, and proves
the zero-tribute edition — the "everything died" paper — renders cleanly.
"""
from __future__ import annotations
