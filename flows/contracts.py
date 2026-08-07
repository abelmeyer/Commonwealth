"""Duck-typed contracts this package needs from outside itself (SPEC §9).

Every flow module takes its dependencies as constructor/call arguments and
never imports a concrete implementation at module load time — only inside the
function that actually needs it (matching ``cornucopia/qc/flows.py``'s lazy
``from prefect import flow`` pattern, extended here to ``lifecycle`` too,
since that package does not exist in this repo yet — see the package
docstring in ``flows/__init__.py``). Tests inject fakes for everything on this
page; nothing in ``tests/flows/`` imports ``lifecycle`` or ``prefect``.

These ``Protocol`` classes are documentation and static-typing aids, not
runtime checks — production wiring (``flows.warden.default_dependencies``)
duck-types against the real ``lifecycle`` package once it exists.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Protocol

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


Clock = Callable[[], pd.Timestamp]


def utc_now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")
