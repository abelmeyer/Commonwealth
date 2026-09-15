"""The Arena Map: deterministic, contained, and honest when empty.

docs/visual-layer.md §"The Arena Map" is the binding spec. The claims it makes
that a test can hold to account:

* "layout is a fixed radial template computed from the snapshot files" — the
  same data must always produce the same picture;
* "hollow = a record slot that does not exist yet ... filled = a real record
  ... accent = activity in the last 24h" — the dot classes must follow the
  data, and a hollow dot must carry the milestone that fills it;
* "on day one the map is mostly hollow — and states plainly what lights each
  branch" — the empty map is composed, not broken.
"""
from __future__ import annotations

import html as htmllib
import json
import re
import shutil
import subprocess

import pytest

from tests.capitol_site import mirror
from tests.capitol_site.conftest import (
    FIXTURES, HARNESS, NOW_ISO, REPO_ROOT, WORLDS, attrs_of, load_world, node_binary,
    render_world, requires_node,
)

pytestmark = requires_node


def _render_dir(directory, now_iso=NOW_ISO):
    proc = subprocess.run(
        [node_binary(), str(HARNESS), str(directory), now_iso],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# ------------------------------------------------------------ determinism

@pytest.mark.parametrize("world", WORLDS)
def test_the_same_snapshot_always_draws_the_same_picture(world: str, tmp_path):
    """A fresh process, a fresh parse, a different wall clock — identical
    geometry. If this fails the map is decorative, not a record."""
    copy = tmp_path / world
    shutil.copytree(FIXTURES / world, copy)
    first = render_world(world)["arena_layout"]
    second = _render_dir(copy, now_iso="2027-01-01T00:00:00Z")["arena_layout"]
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_the_layout_uses_no_randomness_and_no_clock():
    source = (REPO_ROOT / "capitol" / "site" / "js" / "arenamap.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    code = re.sub(r"^\s*//.*$", " ", code, flags=re.MULTILINE)
    assert "Math.random" not in code
    assert "Date.now" not in code
    assert "new Date" not in code


def test_adding_a_record_does_not_reshuffle_the_existing_ones(tmp_path):
    """The Cornucopia burst is a phyllotaxis spiral precisely so that tonight's
    clean day appends a mote instead of redrawing the sky."""
    copy = tmp_path / "one-more-mote"
    shutil.copytree(FIXTURES / "populated", copy)
    doc = json.loads((copy / "arena_map.json").read_text())
    before = _render_dir(copy)["arena_layout"]["motes"]["drawn"]
    doc["data"]["center"]["motes"] += 1
    (copy / "arena_map.json").write_text(json.dumps(doc, indent=2, sort_keys=True))
    after = _render_dir(copy)["arena_layout"]["motes"]["drawn"]
    assert len(after) == len(before) + 1
    assert after[:len(before)] == before


# -------------------------------------------------------------- geometry

@pytest.mark.parametrize("world", WORLDS)
def test_every_drawn_element_is_inside_the_viewbox(world: str):
    layout = render_world(world)["arena_layout"]
    points = []
    for zone in layout["zones"]:
        points += [(zone["ax"], zone["ay"]), (zone["label_x"], zone["label_y"])]
        points += [(d["x"], d["y"]) for d in zone["dots"]["drawn"]]
    points += [(m["x"], m["y"]) for m in layout["motes"]["drawn"]]
    for x, y in points:
        assert 0 <= x <= layout["width"], (world, x)
        assert 0 <= y <= layout["height"], (world, y)


def test_the_ring_is_an_even_radial_template(populated_render):
    """A fixed template: zone i sits at 12 o'clock + i/n of a turn, whatever n
    the snapshot happens to carry."""
    import math
    layout = populated_render["arena_layout"]
    zones = layout["zones"]
    n = len(zones)
    assert n == 9
    for i, zone in enumerate(zones):
        expected = -math.pi / 2 + i * 2 * math.pi / n
        assert zone["angle"] == pytest.approx(expected, abs=0.01)
        radius = math.hypot(zone["ax"] - layout["cx"], zone["ay"] - layout["cy"])
        assert radius == pytest.approx(layout["ring"], abs=0.5)


def test_zone_order_follows_the_contracts_ring_order(populated_render):
    ids = [z["id"] for z in populated_render["arena_layout"]["zones"]]
    assert ids == [z["id"] for z in load_world("populated")["arena_map"]["data"]["zones"]]
    assert ids[0] == "cornucopia_feeds"


def test_a_zones_labels_do_not_sit_on_top_of_its_own_constellation(populated_render):
    """Labels sit OUTSIDE the ring (the 2026-08-10 reference: serif caps at
    the map's edge), dots grow outward from the anchor and stop short of the
    label radius. If a label ever crossed its own tree the map would be
    unreadable exactly where it is busiest. The invariant is the clearance,
    whichever side of the ring the design puts the words on."""
    import math
    layout = populated_render["arena_layout"]
    for zone in layout["zones"]:
        label_r = math.hypot(zone["label_x"] - layout["cx"], zone["label_y"] - layout["cy"])
        assert label_r > layout["ring"], zone["id"]
        for dot in zone["dots"]["drawn"]:
            dot_r = math.hypot(dot["x"] - layout["cx"], dot["y"] - layout["cy"])
            assert dot_r < label_r - 24, zone["id"]


def test_the_burst_is_capped_but_the_true_count_is_never_hidden(tmp_path):
    """More motes than the map can draw is a real possibility after a long
    season. Drawing a subset is fine; under-reporting the number is not."""
    copy = tmp_path / "huge"
    shutil.copytree(FIXTURES / "populated", copy)
    doc = json.loads((copy / "arena_map.json").read_text())
    doc["data"]["center"]["motes"] = 5000
    (copy / "arena_map.json").write_text(json.dumps(doc, indent=2, sort_keys=True))
    result = _render_dir(copy)
    assert len(result["arena_layout"]["motes"]["drawn"]) == 420
    assert result["arena_layout"]["motes"]["overflow"] == 4580
    assert result["arena_map"]["center"]["motes_text"] == "5,000"
    assert "5,000 motes" in htmllib.unescape(result["pages"]["arenamap"])


# ------------------------------------------------------- dot semantics

def test_dot_classes_follow_the_data(populated_render):
    markup = populated_render["pages"]["arenamap"]
    zones = load_world("populated")["arena_map"]["data"]["zones"]
    expected = {"filled": 0, "hollow": 0, "accent": 0}
    for zone in zones:
        for dot in zone["dots"]:
            expected[dot["kind"]] += 1
    for kind, n in expected.items():
        assert markup.count(f'class="dot dot--{kind}"') == n, kind
    assert all(n > 0 for n in expected.values()), "the populated fixture must exercise all three"


def test_a_hollow_dot_carries_the_milestone_that_would_fill_it(populated_render):
    """This is the honesty rule in its smallest unit: an empty slot has to say
    what puts a record in it."""
    markup = populated_render["pages"]["arenamap"]
    titles = re.findall(r'<circle class="dot dot--hollow"[^>]*><title>(.*?)</title>', markup)
    assert titles
    for title in titles:
        plain = htmllib.unescape(title)
        assert "a record slot that does not exist yet" in plain
        assert "milestone:" in plain.lower()


def test_a_filled_dot_never_claims_a_milestone(populated_render):
    markup = populated_render["pages"]["arenamap"]
    titles = re.findall(r'<circle class="dot dot--filled"[^>]*><title>(.*?)</title>', markup)
    assert titles
    for title in titles:
        assert "milestone" not in htmllib.unescape(title).lower()


# ------------------------------------------------------ the empty picture

def test_the_empty_map_is_composed_not_broken(empty_render):
    """Day one: nine constellations, nine names, nine milestones, one dark
    burst — and not a single fabricated dot."""
    markup = empty_render["pages"]["arenamap"]
    assert markup.count('class="zone-label"') == 9
    assert markup.count('class="zone-sub"') == 9
    assert markup.count('class="zone-state"') == 9
    assert markup.count("AWAITING") >= 9
    assert 'class="dot' not in markup
    assert 'class="mote"' not in markup
    # The centre says so in words rather than leaving a hole.
    assert 'class="burst-void"' in markup
    assert "0 motes" in markup
    assert markup.count('class="zone-row zone-row--') == 9


def test_the_unavailable_map_is_not_drawn_at_all(unavailable_render):
    """Drawing a sky from a file we could not read would be inventing the
    picture. The panel says so instead."""
    markup = unavailable_render["pages"]["arenamap"]
    assert 'class="arena-map"' not in markup
    assert "state--unavailable" in markup
    assert unavailable_render["arena_map"]["readable"] is False


def test_the_map_svg_is_well_formed_xml(populated_render, empty_render):
    """SVG is XML: an unescaped ampersand in a label would break the picture in
    a way that an HTML parser hides and a browser does not."""
    import xml.etree.ElementTree as ET
    for render in (populated_render, empty_render):
        markup = render["pages"]["arenamap"]
        start = markup.index('<svg class="arena-map"')
        end = markup.index("</svg>", start) + len("</svg>")
        svg = markup[start:end]
        root = ET.fromstring(svg)
        assert root.tag == "svg"
        assert root.attrib["viewBox"] == "0 0 1280 1080"
        # No fixed pixel width: the map scales to the phone (D-045).
        assert "width" not in root.attrib and "height" not in root.attrib


# ------------------------------------------------------------- linking

def test_the_map_is_navigation_and_every_link_is_local(populated_render):
    markup = populated_render["pages"]["arenamap"]
    hrefs = attrs_of(markup, "a", "href")
    assert hrefs, "the map must be clickable — it is the navigation, not decoration"
    for href in hrefs:
        assert mirror.safe_href(href) == href


def test_a_zone_pointing_at_a_page_that_does_not_exist_yet_says_so(populated_render):
    """Three zones in the fixture point at views a later round will add
    (the Observatory's page arrived with W4, Round 17). A dead
    link would read as a broken machine; the map states the truth instead."""
    pending = [z for z in populated_render["arena_map"]["zones"] if z["page_pending"]]
    assert {z["id"] for z in pending} == {"bench", "cryochamber", "victors_village"}
    assert all(z["href"] is None for z in pending)
    markup = populated_render["pages"]["arenamap"]
    assert markup.count(mirror.RULES["no_page_yet"]) == len(pending)
