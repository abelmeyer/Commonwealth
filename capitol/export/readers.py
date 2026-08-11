"""Read-only Supabase queries, copied from ``mission_control/data.py`` (D-119).

STRICTLY READ-ONLY (D-030, D-019, D-045): every method here ends in
``.select(...).execute()`` and nothing else. There is no insert/update/delete/
upsert/rpc call anywhere under ``capitol/`` — that *absence* is the invariant,
and ``tests/capitol/test_readonly_guard.py`` asserts it by scanning the source
of every module in the package, then proves the scan can fail by planting a
violation in a throwaway copy.

Copied rather than imported because ``mission_control`` is deleted the moment
this track merges (D-119, ``docs/visual-layer.md``). Two adaptations to the
original:

* ``build_client`` never reaches for the network without credentials, and the
  exporter never *calls* it without credentials — the zero-credential run is
  the tested default path, not a fallback.
* The queries are the exact ones the snapshot builders need. Nothing here
  exists "in case a page wants it later": an unused read is an unaudited read.
"""
from __future__ import annotations

from typing import Any, Optional

from capitol.export.config import CapitolConfig, CredentialsNotConfigured

#: Every tribute lifecycle status, in the order the Capitol displays them
#: (SPEC §7 enum, mirrored from the deleted Mission Control reader).
TRIBUTE_STATUSES = ("draft", "in_arena", "judged", "victor", "bench", "cryo", "graveyard")


def build_client(config: "Optional[CapitolConfig]" = None) -> Any:
    """Construct a ``supabase-py`` client from env credentials.

    Raises :class:`CredentialsNotConfigured` *before* importing ``supabase`` so
    a machine without the optional dependency — which is every machine running
    the exporter today — fails with a sentence the operator can act on instead
    of an ImportError traceback.
    """
    config = config or CapitolConfig()
    if not config.credentials_present():
        raise CredentialsNotConfigured(
            "SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in the environment "
            "(.env, never committed) before the Capitol can export Supabase-fed snapshots."
        )
    from supabase import create_client  # lazy: heavy optional dep, see module docstring

    return create_client(config.supabase_url, config.supabase_service_key)


class CapitolReader:
    """Every query the snapshot builders need, and nothing else.

    Takes a ``supabase-py`` client, or any object exposing the same
    ``.table(name).select(...).execute()`` chain, so the live path is exercised
    in tests against a fake with no network and no database
    (``tests/capitol/fakes.py``).
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    def tributes(self, status: "Optional[str]" = None) -> "list[dict]":
        """The tribute roster, optionally filtered to one lifecycle status."""
        query = self._client.table("tributes").select("*")
        if status is not None:
            query = query.eq("status", status)
        response = query.order("updated_at", desc=True).execute()
        return list(response.data or [])

    def verdicts(self) -> "list[dict]":
        """Gamemaker judgments (DSR, PBO, n_trials, gate detail), newest first."""
        response = self._client.table("verdicts").select("*").order("judged_at", desc=True).execute()
        return list(response.data or [])

    def lifecycle_events(self) -> "list[dict]":
        """Append-only status-transition history — the Chronicle's spine."""
        response = (
            self._client.table("lifecycle_events").select("*").order("occurred_at", desc=True).execute()
        )
        return list(response.data or [])

    def trials(self) -> "list[dict]":
        """Mirror of MLflow-registered trials.

        NOT the trial counter of record — MLflow remains that (SPEC §3). This
        is the queryable mirror, which is exactly why an unreachable mirror
        must export as ``unavailable`` and never as ``global_n: 0``: the trials
        exist or not regardless of whether this table can be read.
        """
        response = self._client.table("trials").select("*").order("created_at", desc=True).execute()
        return list(response.data or [])
