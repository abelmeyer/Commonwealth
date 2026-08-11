"""The mirror is not allowed to drift from the site.

`mirror.py` re-implements the site's semantic rules in Python so most of this
suite can run with no JavaScript runtime. That is only worth anything if the
two agree. This file runs the REAL shipped JavaScript and asserts, value by
value, that it produces exactly what the mirror predicts.

If someone changes a rule in `capitol/site/js/viewmodel.js` and not in
`mirror.py` (or the reverse), this is the test that goes red.
"""
from __future__ import annotations

import pytest

from tests.capitol_site import mirror
from tests.capitol_site.conftest import (
    NOW_ISO, WORLDS, load_world, render_world, requires_node,
)

pytestmark = requires_node

PROBE_SEEDS = ["", "a", "gauntlet:0:gate 1", "ledger:1:2026-08", "zone_8:47:", "µ✓"]
PROBE_NUMBERS = [0, 1, -1, 0.5, 1.005, 4.7085, 12.0, 1234567.891, 1e-7]


def test_the_hash_that_places_every_dot_agrees(populated_render):
    assert populated_render["probe_hashes"] == [mirror.hash32(s) for s in PROBE_SEEDS]
    assert populated_render["probe_units"] == pytest.approx(
        [mirror.unit(s) for s in PROBE_SEEDS], rel=0, abs=1e-15
    )


def test_number_formatting_agrees(populated_render):
    assert populated_render["probe_num_0"] == [mirror.num(n, 0) for n in PROBE_NUMBERS]
    assert populated_render["probe_num_3"] == [mirror.num(n, 3) for n in PROBE_NUMBERS]
    assert populated_render["probe_num_raw"] == [mirror.num(n) for n in PROBE_NUMBERS]
    assert populated_render["probe_count"] == [mirror.count(n) for n in PROBE_NUMBERS]


def test_the_missing_value_rule_agrees(populated_render):
    # JSON has no `undefined`; node serialises it to null, which round-trips as
    # None — the same absent value the mirror is asked about.
    values = [None, None, "", "abc", {}, [], True, False]
    expected = [[mirror.num(v), mirror.count(v), mirror.text(v)] for v in values]
    assert populated_render["probe_missing"] == expected
    assert all(row[0] == mirror.MISSING for row in expected)


def test_link_safety_agrees(populated_render):
    hrefs = ["index.html", "index.html#cockpit", "cryochamber.html",
             "https://evil.example.com/x.html", "//evil.example.com/x.html",
             "javascript:alert(1)", "../../etc/passwd", "sub/dir/index.html"]
    assert populated_render["probe_hrefs"] == [mirror.safe_href(h) for h in hrefs]


def test_freshness_bands_agree(populated_render):
    clocks = ["2026-08-11T00:20:00Z", "2026-08-12T00:20:00Z",
              "2026-08-14T00:20:00Z", "2026-09-14T00:20:00Z"]
    meta = {"schema_version": 1, "name": "meta",
            "provenance": {"status": "live", "generated_at_utc": "2026-08-11T00:20:00Z"},
            "data": {}}
    for js, clock in zip(populated_render["probe_freshness"], clocks):
        py = mirror.freshness(meta, clock)
        assert (js["tone"], js["label"], js["age_text"], js["detail"]) == \
               (py["tone"], py["label"], py["age_text"], py["detail"]), clock
        assert js["age_hours"] == pytest.approx(py["age_hours"])


@pytest.mark.parametrize("world", WORLDS)
def test_envelope_resolution_agrees(world: str):
    js = render_world(world)["envelopes"]
    files = load_world(world)
    for name, state in js.items():
        assert state == mirror.envelope(files[name], name)["state"], f"{world}/{name}"


@pytest.mark.parametrize("world", WORLDS)
def test_the_page_freshness_banner_agrees(world: str):
    js = render_world(world)["freshness"]
    py = mirror.freshness(load_world(world)["meta"], NOW_ISO)
    assert (js["tone"], js["label"], js["age_text"]) == (py["tone"], py["label"], py["age_text"])


@pytest.mark.parametrize("world", WORLDS)
def test_the_sacred_n_agrees(world: str):
    js = [t for t in render_world(world)["cockpit"] if t["id"] == "trials"][0]["headline"]
    assert js == mirror.trials_headline(load_world(world)["trials"]), world
