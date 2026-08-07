"""RealtimeSubscriber against a fake realtime client — no live websocket.

See ``tests/mission_control/test_readonly_guard.py`` for the read-only
source-scan guard extended to this module.
"""
from __future__ import annotations

from mission_control.realtime import REALTIME_TABLES, RealtimeSubscriber
from tests.mission_control.fakes import FakeRealtimeClient


def test_subscribe_opens_one_channel_per_table():
    client = FakeRealtimeClient()
    subscriber = RealtimeSubscriber(client)

    channels = subscriber.subscribe(REALTIME_TABLES, on_change=lambda table, payload: None)

    assert len(channels) == len(REALTIME_TABLES)
    assert all(channel.subscribed for channel in channels)
    assert set(client.channels.keys()) == {f"mission-control-{t}" for t in REALTIME_TABLES}


def test_fired_event_reaches_the_on_change_callback_with_its_table_name():
    client = FakeRealtimeClient()
    received = []
    subscriber = RealtimeSubscriber(client)

    subscriber.subscribe(["tributes", "ledger"], on_change=lambda table, payload: received.append((table, payload)))
    client.channels["mission-control-tributes"].fire({"new": {"id": "T-0001", "status": "victor"}})
    client.channels["mission-control-ledger"].fire({"new": {"id": 1, "amount_usd": 12.5}})

    assert received == [
        ("tributes", {"new": {"id": "T-0001", "status": "victor"}}),
        ("ledger", {"new": {"id": 1, "amount_usd": 12.5}}),
    ]


def test_each_channel_callback_is_bound_to_its_own_table_not_the_last_one():
    """Regression guard for a classic closure-over-loop-variable bug."""
    client = FakeRealtimeClient()
    received = []
    subscriber = RealtimeSubscriber(client)

    subscriber.subscribe(REALTIME_TABLES, on_change=lambda table, payload: received.append(table))
    for table in REALTIME_TABLES:
        client.channels[f"mission-control-{table}"].fire({"new": {}})

    assert received == list(REALTIME_TABLES)


def test_unsubscribe_tears_down_every_channel():
    client = FakeRealtimeClient()
    subscriber = RealtimeSubscriber(client)
    channels = subscriber.subscribe(REALTIME_TABLES, on_change=lambda table, payload: None)

    subscriber.unsubscribe()

    assert all(channel.unsubscribed for channel in channels)
