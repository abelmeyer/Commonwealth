"""The fixtures must obey capitol/CONTRACT.md v1 — exactly.

This suite is the load-bearing assumption of everything else here: the site was
built against these fixtures, not against the exporter's real output (the two
were written in parallel). If a fixture drifts from the contract, every other
test in this directory becomes a test of a world that will never exist. So the
contract is asserted mechanically, on every fixture file, in all three worlds.
"""
from __future__ import annotations

import json
import re

import pytest

from tests.capitol_site.conftest import FIXTURES, SNAPSHOT_NAMES, WORLDS

#: CONTRACT.md § "The files" — zone ids, in ring order.
ZONE_IDS = [
    "cornucopia_feeds", "arena", "gauntlet", "bench", "cryochamber",
    "graveyard", "victors_village", "observatory", "ledger",
]

STATUSES = {"live", "empty", "unavailable"}

CASES = [(w, n) for w in WORLDS for n in SNAPSHOT_NAMES]


def load(world: str, name: str) -> dict:
    return json.loads((FIXTURES / world / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("world,name", CASES, ids=lambda v: str(v))
def test_envelope_shape(world: str, name: str):
    """CONTRACT rule 2: every file has exactly this envelope."""
    doc = load(world, name)
    assert set(doc) == {"schema_version", "name", "provenance", "data"}, sorted(doc)
    assert doc["schema_version"] == 1
    assert doc["name"] == name
    assert isinstance(doc["data"], dict)
    prov = doc["provenance"]
    for key in ("generated_at_utc", "git_sha", "git_dirty", "source", "as_of", "status"):
        assert key in prov, f"{world}/{name}: provenance is missing {key}"
    assert prov["status"] in STATUSES


@pytest.mark.parametrize("world,name", CASES, ids=lambda v: str(v))
def test_note_is_required_whenever_status_is_not_live(world: str, name: str):
    """CONTRACT rule 2/3: the note is what turns 'empty' into a milestone and
    'unavailable' into a reason. Without it both degrade to a shrug."""
    doc = load(world, name)
    prov = doc["provenance"]
    if prov["status"] == "live":
        return
    assert isinstance(prov.get("note"), str) and prov["note"].strip(), (
        f"{world}/{name}: status={prov['status']} with no note"
    )


@pytest.mark.parametrize("world,name", CASES, ids=lambda v: str(v))
def test_no_nulls_anywhere(world: str, name: str):
    """CONTRACT rule 5: no `null` where a number is expected — omit the key
    instead, and the site renders an em dash. A null is a fabricated absence
    the schema cannot tell apart from a fabricated zero."""
    text = (FIXTURES / world / f"{name}.json").read_text(encoding="utf-8")
    assert re.search(r":\s*null\b", text) is None, f"{world}/{name} contains a null"


@pytest.mark.parametrize("world,name", CASES, ids=lambda v: str(v))
def test_no_secrets_or_absolute_paths(world: str, name: str):
    """CONTRACT rule 6: no credential, hostname, IP, token or absolute home
    path in any snapshot. The site renders snapshot text into the page, so a
    leak in the data is a leak on the page."""
    text = (FIXTURES / world / f"{name}.json").read_text(encoding="utf-8")
    for pattern in (r"/Users/", r"/home/[a-z]", r"\bhttps?://", r"\b\d{1,3}(\.\d{1,3}){3}\b",
                    r"(?i)api[_-]?key", r"(?i)secret", r"sk-[A-Za-z0-9]{16,}"):
        assert re.search(pattern, text) is None, f"{world}/{name} matches {pattern}"


@pytest.mark.parametrize("world", WORLDS)
def test_every_contract_file_exists(world: str):
    """CONTRACT rule 4: a missing source is never a missing file. The site is
    allowed to assume all ten exist, so the fixtures must prove it can."""
    present = sorted(p.stem for p in (FIXTURES / world).glob("*.json"))
    assert present == sorted(SNAPSHOT_NAMES), f"{world}: {present}"


@pytest.mark.parametrize("world", WORLDS)
def test_meta_inventory_matches_the_files_on_disk(world: str):
    meta = load(world, "meta")
    listed = {f["name"]: f for f in meta["data"]["files"]}
    assert sorted(listed) == sorted(n for n in SNAPSHOT_NAMES if n != "meta")
    for name, entry in listed.items():
        assert entry["status"] == load(world, name)["provenance"]["status"], name
        assert isinstance(entry["rows"], int)


@pytest.mark.parametrize("world", WORLDS)
def test_arena_map_zone_ids_and_ring_order(world: str):
    doc = load(world, "arena_map")
    zones = doc["data"]["zones"]
    if doc["provenance"]["status"] == "unavailable":
        assert zones == []
        return
    assert [z["id"] for z in zones] == ZONE_IDS
    for z in zones:
        assert z["state"] in {"dark", "awaiting", "live"}
        assert isinstance(z["dots"], list)
        # A zone with no records is `awaiting` WITH a milestone, never hidden.
        if z["state"] != "live":
            assert z["milestone"].strip(), f"{z['id']} is unlit with no milestone"
        for dot in z["dots"]:
            assert dot["kind"] in {"filled", "hollow", "accent"}
            if dot["kind"] == "hollow":
                assert dot.get("milestone", "").strip(), (
                    f"{z['id']}: a hollow dot is a slot that does not exist yet, so it must "
                    "carry the milestone that fills it"
                )


@pytest.mark.parametrize("world", WORLDS)
def test_calibration_statuses_are_in_the_contract_vocabulary(world: str):
    allowed = {"applied", "withheld_rules3", "not_estimable",
               "applied_amendment4", "rescinded_amendment5"}
    doc = load(world, "calibration")
    for symbol in doc["data"]["symbols"]:
        for field in symbol["fields"]:
            assert field["status"] in allowed, field
            assert field["reason"].strip(), f"{symbol['symbol']}/{field['field']} has no reason"


def test_the_three_worlds_really_are_three_different_worlds():
    """Guards against the fixtures quietly becoming copies of each other,
    which would make the empty-vs-unavailable tests vacuous."""
    states = {}
    for world in WORLDS:
        states[world] = {n: load(world, n)["provenance"]["status"] for n in SNAPSHOT_NAMES}
    assert set(states["empty"].values()) == {"empty"}
    assert set(states["unavailable"].values()) == {"unavailable"}
    assert "live" in set(states["populated"].values())
