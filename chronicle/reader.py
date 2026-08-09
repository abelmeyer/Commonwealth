"""Read-only Supabase queries feeding the Chronicle (SPEC §16, RULES §7).

STRICTLY READ-ONLY, same invariant as ``mission_control/data.py`` (D-045,
D-019, D-030): every method ends in ``.select(...).execute()``, nothing else.
``tests/chronicle/test_readonly_guard.py`` asserts this by inspecting the
source, mirroring ``tests/mission_control/test_readonly_guard.py``.

The real ``supabase-py`` client is imported lazily, inside
:func:`build_client`, never at module load (D-031 pattern) — this module and
its tests import cleanly with only ``requirements-core.txt`` installed.
"""
from __future__ import annotations

from typing import Any, Optional

from chronicle.config import ChronicleConfig, CredentialsNotConfigured


def build_client(config: Optional[ChronicleConfig] = None) -> Any:
    """Construct a ``supabase-py`` client from env credentials.

    Raises :class:`CredentialsNotConfigured` before ever importing the
    ``supabase`` package if the env vars are missing.
    """
    config = config or ChronicleConfig()
    if not config.supabase_url or not config.supabase_service_key:
        raise CredentialsNotConfigured(
            "SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in the environment "
            "(.env, never committed) to read the Chronicle's source data."
        )
    from supabase import create_client  # lazy: heavy dep, see module docstring

    return create_client(config.supabase_url, config.supabase_service_key)


class ChronicleReader:
    """Every query the Chronicle generator needs, and nothing else.

    Takes a ``supabase-py`` client (or any object exposing the same
    ``.table(name).select(...).execute()`` chain — see
    ``tests/chronicle/fakes.py``) so tests never touch a live database.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    def tributes(self) -> "list[dict]":
        """Every tribute row on record — the Chronicle never filters at read time.

        Any status selection (e.g. graveyard-only for the kill list) happens
        downstream in :mod:`chronicle.generator`, over the full result of
        this call — never here, so a query-level filter can never become the
        place a tribute quietly goes missing.
        """
        response = self._client.table("tributes").select("*").execute()
        return response.data

    def verdicts(self) -> "list[dict]":
        """Every verdict row on record, across every tribute."""
        response = self._client.table("verdicts").select("*").execute()
        return response.data
