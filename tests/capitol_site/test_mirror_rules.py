"""Pure-Python tests of the semantic mapping rules (see mirror.py's docstring).

These never skip. They are the floor under the node-driven tests: even on a
machine with no JavaScript runtime at all, the honesty rules the site claims to
enforce are asserted here, against the same rules table the browser loads.
"""
from __future__ import annotations

import pytest

from tests.capitol_site import mirror
from tests.capitol_site.conftest import WORLDS, load_world

RULES = mirror.RULES
MISSING = mirror.MISSING


# ------------------------------------------------- empty is not unavailable

def test_empty_and_unavailable_are_different_presentations():
    """The single most important rule on the site. If these two ever collapse
    into one presentation, a machine that could not be read looks exactly like
    a machine with nothing to report."""
    empty = RULES["status"]["empty"]
    unavailable = RULES["status"]["unavailable"]
    assert empty["tone"] != unavailable["tone"]
    assert empty["label"] != unavailable["label"]
    assert empty["glyph"] != unavailable["glyph"]
    assert empty["plain"] != unavailable["plain"]
    # And neither may read as an all-clear.
    assert empty["tone"] != RULES["status"]["live"]["tone"]
    assert unavailable["tone"] != RULES["status"]["live"]["tone"]


def test_an_unrecognised_status_presents_as_could_not_read():
    """A file we cannot interpret is a file we did not read. Defaulting to
    'empty' would invent a fact."""
    for raw in (None, {}, {"provenance": {}}, {"provenance": {"status": "fine"}}, 7, "x"):
        env = mirror.envelope(raw, "x")
        assert env["state"] == "unknown", raw
        assert mirror.status_presentation(env["state"])["label"] == \
            RULES["status"]["unavailable"]["label"]


@pytest.mark.parametrize("world", WORLDS)
def test_every_fixture_world_resolves_to_the_state_it_declares(world: str):
    files = load_world(world)
    expected = {"empty": "empty", "unavailable": "unavailable"}.get(world)
    for name, raw in files.items():
        state = mirror.envelope(raw, name)["state"]
        assert state in ("live", "empty", "unavailable")
        if expected:
            assert state == expected, f"{world}/{name} resolved to {state}"


# --------------------------------------------------------------- freshness

@pytest.mark.parametrize("hours,tone,label", [
    (0.0, "ok", "FRESH"),
    (23.9, "ok", "FRESH"),
    (24.0, "warn", "STALE"),
    (71.9, "warn", "STALE"),
    (72.0, "bad", "VERY STALE"),
    (500.0, "bad", "VERY STALE"),
])
def test_freshness_bands(hours: float, tone: str, label: str):
    from datetime import datetime, timedelta, timezone
    generated = datetime(2026, 8, 11, 0, 0, tzinfo=timezone.utc)
    now = generated + timedelta(hours=hours)
    meta = {"schema_version": 1, "name": "meta",
            "provenance": {"status": "live", "generated_at_utc": generated.isoformat()
                           .replace("+00:00", "Z")},
            "data": {}}
    fresh = mirror.freshness(meta, now.isoformat().replace("+00:00", "Z"))
    assert (fresh["tone"], fresh["label"]) == (tone, label)


def test_an_unreadable_snapshot_age_is_red_not_silent():
    """A stale green is worse than no green — so 'we do not know how old this
    is' must be the loudest state, not the quietest."""
    for meta in (None, {}, {"provenance": {"status": "live"}},
                 {"provenance": {"status": "live", "generated_at_utc": "not a date"}}):
        fresh = mirror.freshness(meta, "2026-08-11T06:00:00Z")
        assert fresh["tone"] == "bad", meta
        assert fresh["age_hours"] is None
        assert fresh["age_text"] == MISSING


# ----------------------------------------------------- never invent a number

@pytest.mark.parametrize("value", [None, "", "abc", {}, [], True, False, float("nan")])
def test_a_missing_number_is_an_em_dash_never_a_zero(value):
    assert mirror.num(value) == MISSING
    assert mirror.count(value) == MISSING


def test_the_sacred_n_is_never_fabricated():
    """CONTRACT § trials.json: 'never write global_n: 0' when the counter could
    not be read. The site must not undo that by rendering a zero anyway."""
    unreadable = {"schema_version": 1, "name": "trials",
                  "provenance": {"status": "unavailable", "note": "no credentials"},
                  "data": {"by_scope": [], "counter_of_record": "MLflow"}}
    assert mirror.trials_headline(unreadable) == MISSING
    assert mirror.trials_headline(None) == MISSING

    # A source that WAS read and truthfully counted nothing may say zero.
    counted_nothing = {"schema_version": 1, "name": "trials",
                       "provenance": {"status": "empty", "note": "nothing counted yet"},
                       "data": {"global_n": 0}}
    assert mirror.trials_headline(counted_nothing) == "0"


def test_the_empty_world_and_the_unavailable_world_disagree_about_n():
    """The same two facts, from the two fixture worlds, must not render the
    same string. This is the whole distinction, at its sharpest."""
    empty_n = mirror.trials_headline(load_world("empty")["trials"])
    unavailable_n = mirror.trials_headline(load_world("unavailable")["trials"])
    assert empty_n == "0"
    assert unavailable_n == MISSING
    assert empty_n != unavailable_n


# -------------------------------------------------------------------- hrefs

@pytest.mark.parametrize("href", [
    "https://evil.example.com/x.html",
    "//evil.example.com/x.html",
    "http://localhost:8000/index.html",
    "javascript:alert(1)",
    "../../etc/passwd",
    "data:text/html;base64,AAAA",
    "index.html?x=1",
    "sub/dir/index.html",
])
def test_a_snapshot_cannot_smuggle_a_foreign_link_into_the_page(href: str):
    assert mirror.safe_href(href) is None


@pytest.mark.parametrize("href", ["index.html", "index.html#cockpit", "tributes.html"])
def test_local_pages_that_exist_are_accepted(href: str):
    assert mirror.safe_href(href) == href


def test_a_page_that_does_not_exist_yet_is_not_linked():
    """Better a zone with no link than a zone that leads to a 404 — the map is
    navigation, and a broken link reads as a broken machine."""
    assert mirror.safe_href("cryochamber.html") is None
    assert "cryochamber.html" not in RULES["pages"]


# ------------------------------------------------------- plain language

@pytest.mark.parametrize("term", ["DSR", "PBO", "purged CV", "holdout"])
def test_every_term_of_art_has_a_plain_language_clause(term: str):
    plain = RULES["glossary"][term]
    assert len(plain) > 40, term
    # The explanation must not lean on the jargon it is explaining.
    assert plain.strip() != term


def test_every_gauntlet_gate_has_a_plain_language_clause():
    for gate in RULES["gate_order"]:
        assert RULES["gate_plain"][gate].strip(), gate


def test_every_calibration_status_in_the_contract_has_a_chip_and_an_explanation():
    for status in ("applied", "withheld_rules3", "not_estimable",
                   "applied_amendment4", "rescinded_amendment5"):
        chip = RULES["calibration_status"][status]
        assert chip["label"].strip() and chip["plain"].strip(), status


# ------------------------------------------------------------ determinism

def test_the_layout_hash_is_stable_and_spread():
    """The map's geometry is seeded by this hash. If it were unstable the
    picture would change without the data changing."""
    assert mirror.hash32("gauntlet:0:gate 1") == mirror.hash32("gauntlet:0:gate 1")
    values = [mirror.unit(f"seed:{i}") for i in range(200)]
    assert all(0.0 <= v < 1.0 for v in values)
    assert len(set(values)) > 190, "the hash collapses too many seeds onto the same point"
