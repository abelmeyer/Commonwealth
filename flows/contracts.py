"""Duck-typed contracts this package needs from outside itself (SPEC §9).

Every flow module takes its dependencies as constructor/call arguments. For a
package that does not exist in this repo yet (``lifecycle``, at the time this
was written), nothing here or in ``flows/warden.py`` imports it at module load
time — only inside the function that actually needs it (matching
``cornucopia/qc/flows.py``'s lazy ``from prefect import flow`` pattern,
extended here to ``lifecycle`` — see the package docstring in
``flows/__init__.py``). Where the dependency package already exists and is
already tested (``mentors/``, ``allocator/``, ``reconcile/``), the flow module
that needs it imports it directly — a Protocol here would just be documenting
a real, stable type. What stays duck-typed even for those loops is the piece
that is genuinely still unbuilt: candidate sourcing and id minting for the
Mentor loop, and reading live records/reconciliation reports for the
Allocator loop. Tests inject fakes for everything on this page; nothing in
``tests/flows/`` imports ``lifecycle`` or ``prefect``.

These ``Protocol`` classes are documentation and static-typing aids, not
runtime checks — production wiring (``flows.warden.default_dependencies`` and
its counterparts in ``mentor_flow``/``allocator_flow``) duck-types against the
real packages once every piece exists.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping, Protocol

import pandas as pd


class CryoTribute(Protocol):
    """One Cryochamber record (SPEC §7 ``cryo`` manifest block)."""

    id: str
    revival_predicates: "list[dict[str, Any]]"  # [{metric, op, value}, ...]


class Registry(Protocol):
    """The Cryochamber registry — lifecycle's tribute store, read-only here."""

    def list_cryo_tributes(self) -> "Iterable[CryoTribute]":
        """Every tribute currently in ``cryo`` status."""
        ...


class PredicateChecker(Protocol):
    """Evaluates a single revival predicate against Cornucopia + Observatory.

    Production implementation is ``lifecycle.predicates``. This package never
    reads market/research data directly — that is lifecycle's job.
    """

    def holds(self, tribute_id: str, predicate: "dict[str, Any]") -> bool: ...


class Reviver(Protocol):
    """Re-enters a tribute to the Arena. Production implementation is
    ``lifecycle.revival.revive`` — a single call, expected to be atomic
    (either the tribute is fully re-entered or it is not touched at all).
    This package never partially applies a revival itself.
    """

    def revive(self, tribute_id: str) -> None: ...


class Alerter(Protocol):
    """One-way notification only (D-019/D-043). No read/poll method exists on
    this contract on purpose — see ``flows/__init__.py`` invariant 2.
    """

    def send(self, title: str, message: str, severity: str = "info") -> bool: ...


# -- Mentor loop (flows/mentor_flow.py) --------------------------------------
#
# mentors/ itself is fully built and imported directly (unlike lifecycle/,
# it already exists) — draft_tribute, RateLimiter, LlmClient all come from
# there. What is NOT built anywhere in this repo is (a) a strategy for
# *drawing* candidates from the SPEC §10 grammar (mentors/grammar.py only
# validates a candidate once you have one) and (b) tribute-ID minting. Both
# stay duck-typed contracts, same reasoning as CryoTribute/Registry above.


class CandidateSource(Protocol):
    """Supplies structured hypothesis candidates to attempt drafting.

    Returns ``mentors.grammar.Hypothesis`` instances in practice; typed loose
    here so this module never needs to import ``mentors`` just for a type hint.
    """

    def next_batch(self, limit: int) -> "Iterable[Any]": ...


class TributeIdMinter(Protocol):
    """Mints one fresh tribute id per attempted draft. A Mentor never mints
    its own id (``mentors/draft.py``); this is the caller's infrastructure.
    """

    def mint(self) -> str: ...


class TrialCounter(Protocol):
    """Snapshot of the MLflow trial counter (``cornucopia.trials``), read
    once per run and stamped into every draft's ``trials_at_entry`` — never
    read or incremented by ``mentors/`` itself.
    """

    def current(self) -> int: ...


# -- Allocator/Report loop (flows/allocator_flow.py) -------------------------
#
# allocator/ and reconcile/ are fully built and imported directly for their
# types (LiveTrackRecord, ReconciliationReport, ...). What is not built yet
# is a place to READ live records and reconciliation reports FROM (Victors'
# Village execution/reconciliation persistence is Phase 5/7) — those two
# sources stay duck-typed contracts.


class LiveRecordSource(Protocol):
    """Every victor pod's settled live track record, for one allocation run.

    Returns ``allocator.LiveTrackRecord`` instances built by
    ``allocator.live_track_record(...)``; typed loose here for the same
    reason as :class:`CandidateSource`.
    """

    def live_track_records(self) -> "Iterable[Any]": ...


class ReconciliationSource(Protocol):
    """The latest SPEC §12 reconciliation report per pod.

    Returns ``reconcile.ReconciliationReport`` instances, keyed by pod id.
    """

    def latest_reports(self) -> "Mapping[str, Any]": ...


Clock = Callable[[], pd.Timestamp]


def utc_now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")
