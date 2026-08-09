"""Prefect flow definitions for the five standing loops (SPEC §16, §9; D-042 continues here).

Owned exclusively by this package (and ``tests/flows/``) — nothing here edits
``lifecycle/``, ``cornucopia/``, ``mentors/``, ``allocator/``, ``reconcile/``,
or any other existing package; it only imports them. As of this writing
``lifecycle/`` (Phase 6, SPEC §9) has not been built yet by whichever track
owns it, so every integration point this package needs from it — the
Cryochamber registry, single-predicate evaluation, and re-entry — is
expressed as a small duck-typed contract in ``flows.contracts`` and imported
lazily, at call time, exactly the way ``cornucopia/qc/flows.py`` already
imports ``prefect`` lazily so the rest of the package works without it
installed. Three loops are wired end-to-end today: ``flows/warden.py``, the
Mentor loop (``flows/mentor_flow.py``, rate-limited drafting via
``mentors/``), and the Allocator/Report loop (``flows/allocator_flow.py``,
proposal-only over ``allocator/``+``reconcile/``) — each still leans on a
duck-typed contract for whatever piece of its own infrastructure does not
exist yet (see each module's docstring). The remaining two
(``recorder_flow``, ``qc_flow``) are honest skeletons: real schedule +
dependency metadata, ``NotImplementedError`` bodies. Nothing in this package
is registered against a live Prefect server by importing it — that only
happens in ``flows.deploy.serve``.

Two hard invariants apply to every module in this package (CLAUDE.md,
SPEC §9/§16), enforced by convention and by ``tests/flows/test_invariants.py``:

1. The Warden (or any other loop here) never restarts, stops, or reconfigures
   the recorder. The data clock is not a thing a daemon touches. No module in
   this package imports ``run_recorder`` or any recorder process-control
   function, and none ever will.
2. Alerts are one-way. ``flows.contracts.Alerter`` exposes only ``send``; no
   module here reads a chat channel, polls for replies, or takes a trading
   action from a message.
"""
from __future__ import annotations
