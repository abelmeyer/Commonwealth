"""Supabase Realtime subscriptions for Mission Control (SPEC §15-16, D-070 follow-up).

STRICTLY READ-ONLY (D-045, D-019, D-030), same invariant as ``data.py``: every
call in this module is ``.channel(...).on("postgres_changes", ...).subscribe()``
or ``.unsubscribe()`` — there is no insert/update/delete/upsert/rpc anywhere in
this file. Realtime only ever tells Mission Control that a row changed; it
never changes one. ``tests/mission_control/test_readonly_guard.py`` scans this
module's source the same way it scans ``data.py``, and proves the scan can
actually fail before trusting it.

The ``supabase-py`` client's ``.channel()`` is part of the same client
``data.py`` builds via :func:`mission_control.data.build_client` — no new
dependency, no new credential, no new import tier.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, List

# Every table a Mission Control page reads, and therefore the tables whose
# changes should push a refresh instead of waiting for the next poll.
REALTIME_TABLES = ("tributes", "verdicts", "lifecycle_events", "ledger")

OnChange = Callable[[str, dict], None]


class RealtimeSubscriber:
    """Subscribes to Postgres change events on the read-only tables above.

    Takes a ``supabase-py`` client (or any object exposing the same
    ``.channel(name).on(event, filter, callback).subscribe()`` /
    ``.unsubscribe()`` surface — see ``tests/mission_control/fakes.py``) so
    tests never open a real websocket.
    """

    def __init__(self, client: Any) -> None:
        self._client = client
        self._channels: List[Any] = []

    def subscribe(self, tables: Iterable[str], on_change: OnChange) -> List[Any]:
        """Open one channel per table; ``on_change(table, payload)`` fires per event.

        Idempotent per call — repeated calls open additional channels, so
        callers (``mission_control/app.py``) guard against subscribing more
        than once per session themselves.
        """
        channels: List[Any] = []
        for table in tables:
            channel = self._client.channel(f"mission-control-{table}")
            channel.on(
                "postgres_changes",
                {"event": "*", "schema": "public", "table": table},
                lambda payload, _table=table: on_change(_table, payload),
            )
            channel.subscribe()
            channels.append(channel)
        self._channels = channels
        return channels

    def unsubscribe(self) -> None:
        """Tear down every open channel — call on session end/teardown."""
        for channel in self._channels:
            channel.unsubscribe()
        self._channels = []
