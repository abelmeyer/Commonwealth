"""Prefect flow definitions for the five standing loops (SPEC §16, §9; D-042 continues here).

Owned exclusively by this package (and ``tests/flows/``) — nothing here edits
``lifecycle/``, ``cornucopia/``, or any other existing package; it only
imports them. As of this writing ``lifecycle/`` (Phase 6, SPEC §9) has not
been built yet by whichever track owns it, so every integration point this
package needs from it — the Cryochamber registry, single-predicate
evaluation, and re-entry — is expressed as a small duck-typed contract in
``flows.contracts`` and imported lazily, at call time, exactly the way
``cornucopia/qc/flows.py`` already imports ``prefect`` lazily so the rest of
the package works without it installed. ``flows/warden.py`` is wired
end-to-end natively; ``recorder_flow`` and ``qc_flow`` are wired too, but by
delegation — they import and call the existing, working
``cornucopia.qc.flows`` machinery (``check_health`` / ``run_once``) rather
than reimplementing it, with schedules read from
``cornucopia.qc.config.QCConfig`` so they can never drift from the real
config. ``mentor_flow`` and ``allocator_flow`` remain honest skeletons: real
schedule + dependency metadata, ``NotImplementedError`` bodies — Phase 6/7
work that does not exist yet. Nothing in this package is registered against a
live Prefect server by importing it — that only happens in
``flows.deploy.serve``.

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
