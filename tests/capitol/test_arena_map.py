"""The Arena Map: the landing page's data, and its honest-empty semantics.

``capitol/CONTRACT.md`` §arena_map and ``docs/visual-layer.md`` §"The Arena Map"
are the binding spec — a radial constellation whose dots ARE the honest-empty
language. These tests hold the derivation to it in the three states that
matter, using synthetic snapshots so each state can be constructed rather than
waited for.
"""
from __future__ import annotations

import pytest

from capitol.export.arena_map import ZONE_ORDER, build_arena_map
from capitol.export.envelope import STATUS_EMPTY, STATUS_LIVE, STATUS_UNAVAILABLE, Snapshot

STAMP = "2026-08-11T09:00:00Z"


def _live(name, data):
    return Snapshot(name=name, status=STATUS_LIVE, source="tests", data=data)


def _dark(name):
    return Snapshot(
        name=name,
        status=STATUS_UNAVAILABLE,
        source="tests",
        data={},
        note="cannot be read in this test",
    )


def _map(**snapshots):
    base = {name: _dark(name) for name in ("tributes", "verdicts", "spend", "cornucopia")}
    for key, value in snapshots.items():
        base[key] = value
    return build_arena_map(base, STAMP).data


def _zone(data, zone_id):
    for zone in data["zones"]:
        if zone["id"] == zone_id:
            return zone
    raise AssertionError(f"no {zone_id} zone on the map")


def test_the_map_names_every_zone_in_contract_ring_order():
    assert tuple(zone["id"] for zone in _map()["zones"]) == ZONE_ORDER


def test_every_zone_is_clickable_and_labelled_in_plain_language():
    """The map is navigation, not decoration (docs/visual-layer.md)."""
    for zone in _map()["zones"]:
        assert zone["href"] == f"{zone['id']}.html"
        assert zone["label"] == zone["label"].upper()
        assert zone["sublabel"] and zone["sublabel"] == zone["sublabel"].lower()
        assert zone["milestone"]


def test_an_unreadable_zone_is_dark_draws_no_dots_and_says_why():
    zone = _zone(_map(), "gauntlet")
    assert zone["state"] == "dark"
    assert zone["dots"] == []
    assert zone["note"]


def test_an_empty_but_readable_zone_is_awaiting_with_hollow_slots():
    """The designed empty state: "the arena awaits", with the exact milestone
    that lights it — visible, never hidden, never faked."""
    zone = _zone(_map(verdicts=_live("verdicts", {"verdicts": []})), "gauntlet")
    assert zone["state"] == "awaiting"
    assert len(zone["dots"]) == 8, "eight gates per tribute is the Gauntlet's own shape"
    assert all(dot["kind"] == "hollow" for dot in zone["dots"])
    assert all(dot["milestone"] for dot in zone["dots"])


def test_a_populated_zone_draws_one_filled_dot_per_record():
    data = _map(
        tributes=_live(
            "tributes",
            {
                "tributes": [
                    {"id": "T-0001", "name": "alpha", "status": "draft", "created": "2026-08-09"},
                    {"id": "T-0002", "name": "beta", "status": "draft", "created": "2026-08-09"},
                ]
            },
        )
    )
    zone = _zone(data, "arena")
    assert zone["state"] == "live"
    assert [dot["kind"] for dot in zone["dots"]] == ["filled", "filled"]
    assert {dot["label"] for dot in zone["dots"]} == {"alpha", "beta"}


def test_recency_is_measured_against_this_export_not_against_the_wall_clock():
    """CONTRACT's ``accent`` = touched in the last 24h. Computed against the
    snapshot's own stamp, so a given (inputs, stamp) pair always yields the same
    file — which is what keeps the determinism guard meaningful."""
    cards = {
        "tributes": [
            {"id": "T-1", "name": "fresh", "status": "draft", "created": "2026-08-11T08:00:00Z"},
            {"id": "T-2", "name": "stale", "status": "draft", "created": "2026-06-01T08:00:00Z"},
        ]
    }
    snapshots = {"tributes": _live("tributes", cards)}
    kinds = {
        dot["label"]: dot["kind"]
        for dot in _zone(build_arena_map(snapshots, STAMP).data, "arena")["dots"]
    }
    assert kinds == {"fresh": "accent", "stale": "filled"}

    later = {
        dot["label"]: dot["kind"]
        for dot in _zone(build_arena_map(snapshots, "2026-09-01T09:00:00Z").data, "arena")["dots"]
    }
    assert later == {"fresh": "filled", "stale": "filled"}


def test_an_unparseable_timestamp_never_promotes_a_dot_to_recent():
    data = _map(
        tributes=_live(
            "tributes", {"tributes": [{"id": "T-1", "name": "x", "status": "draft", "created": "soon"}]}
        )
    )
    assert _zone(data, "arena")["dots"][0]["kind"] == "filled"


def test_the_roster_zones_follow_the_database_not_the_manifests():
    """A manifest saying ``status: draft`` is the author's claim; the roster of
    record is the database. With the database unreadable the Graveyard is dark —
    a committed file cannot prove nobody died."""
    data = _map(
        tributes=_live(
            "tributes", {"tributes": [{"id": "T-1", "name": "a", "status": "draft", "created": None}]}
        )
    )
    for zone_id in ("bench", "cryochamber", "graveyard", "victors_village"):
        assert _zone(data, zone_id)["state"] == "dark", zone_id


def test_the_cornucopia_core_counts_clean_feed_days_only_when_it_can_see_them():
    dark = _map()["center"]
    assert dark["state"] == "dark" and "motes" not in dark

    lit = _map(
        cornucopia=_live(
            "cornucopia",
            {
                "latest_report": {"date": "2026-08-10", "ok": True},
                "recent_reports": [
                    {"date": "2026-08-09", "ok": True, "gap_count": 0, "feed_count": 6},
                    {"date": "2026-08-10", "ok": False, "gap_count": 2, "feed_count": 6},
                ],
                "feeds": [],
            },
        )
    )["center"]
    assert lit["state"] == "live"
    assert lit["motes"] == 6, "a failing report is not a clean recording day"


def test_a_zone_may_not_be_built_without_a_milestone_or_an_excuse():
    """The rule the whole page rests on, asserted at its enforcement point."""
    from capitol.export.arena_map import _zone as make_zone

    with pytest.raises(ValueError, match="milestone"):
        make_zone("x", "X", "sub", "awaiting", "   ")
    with pytest.raises(ValueError, match="no dots"):
        make_zone("x", "X", "sub", "dark", "a milestone", dots=[{"kind": "hollow", "label": ""}], note="why")
    with pytest.raises(ValueError, match="why it could not be read"):
        make_zone("x", "X", "sub", "dark", "a milestone")


def test_an_empty_source_snapshot_yields_an_awaiting_ledger():
    data = _map(
        spend=Snapshot(
            name="spend",
            status=STATUS_EMPTY,
            source="tests",
            data={"months": [], "malformed_lines": []},
            note="no entries yet",
        )
    )
    zone = _zone(data, "ledger")
    assert zone["state"] == "awaiting"
    assert zone["dots"] and all(dot["kind"] == "hollow" for dot in zone["dots"])
