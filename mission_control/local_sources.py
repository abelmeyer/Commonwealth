"""Read-only adapters onto producing packages that keep no Supabase table.

``mission_control.data`` covers everything behind ``client.table(...)``.
Three of the Track AN wiring targets are not Supabase-backed at all:

* ``bursar`` parses markdown cost logs straight off disk (``ledger/``).
* ``village`` writes its audit ledger as an append-only JSONL file, not a
  table (SPEC §12 / D-030) — reachable only by path, never by query.
* ``chronicle`` has no store of its own; it reshapes rows Mission Control
  already fetched via ``MissionControlReader`` into typed records.

This module is the same shape as ``data.py`` for the same reason: every
function here reads and returns data, nothing writes anything, and heavy or
optional dependencies (``bursar``, ``village``) are imported lazily inside
the function that needs them so this module — and anything that imports it —
keeps loading on a machine that only has ``requirements-core`` installed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


def bursar_summary(ledger_dir: "str | Path") -> dict:
    """The D-012 Ledger summary (``bursar.report.mission_control_summary``).

    Returns the ``{"rows": [...], "gate": {...}, "errors": [...]}`` shape
    ``bursar`` already builds for Mission Control; this function adds no
    fields of its own, it only supplies the path.
    """
    from bursar.report import mission_control_summary  # lazy: see module docstring

    return mission_control_summary(ledger_dir)


def village_audit_records(path: "str | Path") -> "list[dict]":
    """Every gate decision on record, oldest first (``village.ledger.AuditLedger``).

    A missing file reads as an empty ledger (``AuditLedger.read_records``
    already treats "file does not exist" as "nothing appended yet"), not as
    an error — a pod that has denied nothing yet is indistinguishable from
    one that has not been wired up, and both render as "no decisions yet".
    """
    from village.ledger import AuditLedger  # lazy: see module docstring

    return AuditLedger(path).read_records()


def village_audit_verification(path: "str | Path") -> Any:
    """Chain-integrity result for the audit ledger (``AuditLedger.verify``).

    Surfacing this on a dashboard is itself read-only: ``verify()`` only
    reads the file and recomputes hashes, it never rewrites it.
    """
    from village.ledger import AuditLedger  # lazy: see module docstring

    return AuditLedger(path).verify()


def chronicle_entries(
    tribute_rows: "Sequence[Mapping[str, Any]]",
    verdict_rows: "Sequence[Mapping[str, Any]]" = (),
) -> Any:
    """Tribute + verdict rows, already fetched via ``MissionControlReader``,
    reshaped into Chronicle's typed ``ChronicleEntry`` tuple.

    ``chronicle.records.build_entries`` is a pure reshaper — no I/O of its
    own — so feeding it rows from the SAME read-only Supabase reader every
    other page uses avoids standing up a second Supabase client
    (``chronicle.reader.ChronicleReader``) just to read tables Mission
    Control already has open.
    """
    from chronicle.records import build_entries  # lazy: see module docstring

    return build_entries(tribute_rows, verdict_rows)


def latest_regime_gate(verdict_rows: "Sequence[Mapping[str, Any]]") -> Optional[dict]:
    """The most recent verdict's ``regimes`` gate detail, if one was run.

    There is no live Observatory feed anywhere in the repo yet (Observatory
    computes a reading on demand from caller-supplied market frames; nothing
    persists one) — the one place an Observatory-produced regime LABEL is
    already durable is the Gamemaker's own regime-split gate
    (``gamemaker.gauntlet.gate_regimes``, SPEC §8 step 5), stored in
    ``public.verdicts`` and readable via the existing
    ``MissionControlReader.verdicts()``. Returns ``None`` — never a
    fabricated label — when no verdict has a ``regimes`` gate.
    """
    dated = sorted(verdict_rows, key=lambda v: v.get("judged_at") or "", reverse=True)
    for row in dated:
        for gate in row.get("gates") or ():
            if gate.get("gate") == "regimes":
                return {"tribute_id": row.get("tribute_id"), "judged_at": row.get("judged_at"), **gate}
    return None
