"""Read-only Supabase queries backing every Mission Control page.

STRICTLY READ-ONLY (D-045, D-019, D-030): every method in this module ends in
``.select(...).execute()`` and nothing else. There is no insert/update/delete/
upsert/rpc method anywhere in this file — that absence IS the invariant, not
just a docstring claim; ``tests/mission_control/test_data.py`` asserts it by
inspecting the source.

The real ``supabase-py`` client is imported lazily, inside
:func:`build_client`, never at module load — the same pattern
``cornucopia.edgar.client.EdgarClient`` uses for ``edgartools`` and
``cornucopia.trials`` uses for ``mlflow`` (D-031). This module and its tests
import cleanly on a machine with only requirements-core installed; a node
that actually runs the dashboard installs requirements-missioncontrol.txt.
"""
from __future__ import annotations

from typing import Any, Optional

from mission_control.config import CredentialsNotConfigured, MissionControlConfig

# Every tribute lifecycle status, in the order Mission Control displays them.
TRIBUTE_STATUSES = ("draft", "in_arena", "judged", "victor", "bench", "cryo", "graveyard")


def build_client(config: Optional[MissionControlConfig] = None) -> Any:
    """Construct a ``supabase-py`` client from env credentials.

    Raises :class:`CredentialsNotConfigured` before ever importing the
    ``supabase`` package if the env vars are missing, so a misconfigured
    deploy fails with a clear message instead of an import error.
    """
    config = config or MissionControlConfig()
    if not config.supabase_url or not config.supabase_service_key:
        raise CredentialsNotConfigured(
            "SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in the environment "
            "(.env, never committed) to open Mission Control."
        )
    from supabase import create_client  # lazy: heavy dep, see module docstring

    return create_client(config.supabase_url, config.supabase_service_key)


class MissionControlReader:
    """Every query Mission Control's pages need, and nothing else.

    Takes a ``supabase-py`` client (or any object exposing the same
    ``.table(name).select(...).execute()`` chain — see
    ``tests/mission_control/fakes.py``) so tests never touch a live database.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    def tributes(self, status: Optional[str] = None) -> "list[dict]":
        """The tribute roster, optionally filtered to one status."""
        query = self._client.table("tributes").select("*")
        if status is not None:
            query = query.eq("status", status)
        response = query.order("updated_at", desc=True).execute()
        return response.data

    def tribute(self, tribute_id: str) -> Optional[dict]:
        """A single tribute by id, for the tribute-detail drill-down."""
        response = self._client.table("tributes").select("*").eq("id", tribute_id).execute()
        rows = response.data
        return rows[0] if rows else None

    def verdicts(self, tribute_id: Optional[str] = None) -> "list[dict]":
        """Gamemaker judgments (DSR, PBO, n_trials), newest first."""
        query = self._client.table("verdicts").select("*")
        if tribute_id is not None:
            query = query.eq("tribute_id", tribute_id)
        response = query.order("judged_at", desc=True).execute()
        return response.data

    def lifecycle_events(self, tribute_id: Optional[str] = None) -> "list[dict]":
        """Append-only status-transition history for one tribute or all."""
        query = self._client.table("lifecycle_events").select("*")
        if tribute_id is not None:
            query = query.eq("tribute_id", tribute_id)
        response = query.order("occurred_at", desc=True).execute()
        return response.data

    def graveyard(self) -> "list[dict]":
        """Tributes whose current status is ``graveyard`` — the screenshot page."""
        return self.tributes(status="graveyard")

    def cryochamber(self) -> "list[dict]":
        """Tributes currently frozen (``cryo``), for predicate-proximity gauges."""
        return self.tributes(status="cryo")

    def ledger(self) -> "list[dict]":
        """Running cost entries (LLM API, infra, data, fees) — feeds D-012."""
        response = self._client.table("ledger").select("*").order("entry_date", desc=True).execute()
        return response.data

    def trials(self, tribute_id: Optional[str] = None) -> "list[dict]":
        """Mirror of MLflow-registered trials, optionally filtered to one tribute.

        NOT the trial counter of record — MLflow remains that (SPEC §3); this
        is the queryable mirror the Arena leaderboard reads to show a global
        count without a live MLflow round-trip per page load.
        """
        query = self._client.table("trials").select("*")
        if tribute_id is not None:
            query = query.eq("tribute_id", tribute_id)
        response = query.order("created_at", desc=True).execute()
        return response.data


def running_total_series(rows: "list[dict]") -> "list[dict]":
    """Ledger rows, oldest first, with a cumulative running-total column.

    Pure function over already-fetched rows (no query of its own) so the
    Ledger sparkline's math is testable without a client, fake or real.
    """
    ordered = sorted(rows, key=lambda r: r.get("entry_date") or "")
    running = 0.0
    series = []
    for row in ordered:
        running += row.get("amount_usd") or 0.0
        series.append({"entry_date": row.get("entry_date"), "running_total_usd": running})
    return series
