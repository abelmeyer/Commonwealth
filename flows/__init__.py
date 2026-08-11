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
allocations and never applies them). Two further daily/hourly loops joined
them once the loops' outputs were made durable: ``bench_flow`` (SPEC §9,
D-098 — the daily review of benched tributes' shadow records, the job
``bench/`` deliberately does not schedule for itself) and ``reconcile_flow``
(SPEC §12 — the hourly reconciliation sweep, which surfaces and records a
halt and cannot perform one). Nothing in this package is registered against
a live Prefect server by importing it — that only happens in
``flows.deploy.serve``.

**Everything computed here is written down.** ``flows.artifacts`` is the
append-only, dated JSON record (``capitol/CONTRACT.md`` v1 envelope) that
every document-producing loop writes ALONGSIDE its alert, never instead of
it. A Slack message is a notification, not a record: an output that exists
only as a chat line cannot reach the quarterly memo, the paper, the Capitol
site or an auditor, and "we computed it and it's gone" is the one answer a
project whose whole claim is an auditable record cannot give.

Three hard invariants apply to every module in this package (CLAUDE.md,
SPEC §9/§16), enforced by convention and by ``tests/flows/test_invariants.py``:

1. The Warden (or any other loop here) never restarts, stops, or reconfigures
   the recorder. The data clock is not a thing a daemon touches. No module in
   this package imports ``run_recorder`` or any recorder process-control
   function, and none ever will.
2. Alerts are one-way. ``flows.contracts.Alerter`` exposes only ``send``; no
   module here reads a chat channel, polls for replies, or takes a trading
   action from a message.
3. Nothing here moves capital. No loop places, sizes, cancels or approves an
   order, writes an allocation, or edits risk config — the only thing any of
   them may persist is a description of what it read and what it proposes
   (``flows.artifacts``, whose artifact names cannot traverse out of the
   artifact root). The Allocator/Report loop proposes and the artifact it
   writes says so in four places; the reconciliation sweep records a halt and
   cannot cause one; the Bench loop files an exit memo and transitions
   nothing.
"""
from __future__ import annotations
