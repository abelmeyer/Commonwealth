"""Prefect flow definitions for the five standing loops (SPEC §16, §9; D-042 continues here).

Owned exclusively by this package (and ``tests/flows/``) — nothing here edits
``lifecycle/``, ``cornucopia/``, ``mentors/``, ``allocator/``, ``reconcile/``,
or any other existing package; it only imports them. Integration points are
expressed as small duck-typed contracts in ``flows.contracts`` and imported
lazily, at call time, the way ``cornucopia/qc/flows.py`` already imports
``prefect`` lazily. After Tracks T, AK and AV, ALL FIVE standing loops are
real: the Warden (``flows/warden.py``, wired end-to-end natively),
``recorder_flow`` and ``qc_flow`` (Track AK — wired by DELEGATION to the
existing ``cornucopia.qc.flows`` machinery, ``check_health``/``run_once``,
schedules read from ``QCConfig`` so they can never drift from the real
config), and ``mentor_flow`` and ``allocator_flow`` (Track AV — real bodies:
rate-limited drafting that never registers, and a report that PROPOSES
allocations and never applies them). Nothing in this package is registered
against a live Prefect server by importing it — that only happens in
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
