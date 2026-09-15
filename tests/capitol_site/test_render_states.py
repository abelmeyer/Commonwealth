"""What the SHIPPED JavaScript actually renders, per fixture world.

Run through node against `capitol/site/js/*.js` — no re-implementation. If a
renderer changes, these assertions move with it.

The two headline claims of the whole track are here:

* the all-empty world produces a COMPLETE page — every zone's milestone
  sentence present, nothing fabricated, nothing blank;
* `empty` and `unavailable` never render the same.
"""
from __future__ import annotations

import html as htmllib
import json
import shutil
from html.parser import HTMLParser

import pytest

from tests.capitol_site import mirror
from tests.capitol_site.conftest import (
    FIXTURES, NOW_ISO, WORLDS, attrs_of, load_world, render_world, requires_node, text_of_class,
)

RULES = mirror.RULES
MISSING = mirror.MISSING

PAGES = ("index", "trading", "testing", "research", "graveyard", "data", "ledger",
         "arenamap", "cockpit", "tributes", "calibration", "fillsim", "safeguards",
         "observatory", "gauntlet", "killwall", "glossary")

pytestmark = requires_node


# --------------------------------------------------- every page, every world

@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_in_every_world(page: str, world: str):
    markup = render_world(world)["pages"][page]
    assert len(markup) > 800, f"{world}/{page} rendered almost nothing"
    assert "undefined" not in markup, f"{world}/{page} leaked a JS undefined into the page"
    assert "[object Object]" not in markup, f"{world}/{page} leaked an object into the page"
    assert "NaN" not in markup, f"{world}/{page} rendered a NaN"


@pytest.mark.parametrize("page", PAGES)
def test_every_page_shows_its_snapshot_age(page: str, world: str):
    markup = render_world(world)["pages"][page]
    labels = text_of_class(markup, "freshness-label")
    assert len(labels) == 1, f"{world}/{page} has {len(labels)} freshness banners"
    assert labels[0] in {"FRESH", "STALE", "VERY STALE", "SNAPSHOT AGE UNKNOWN"}


@pytest.mark.parametrize("page", PAGES)
def test_every_page_carries_its_provenance_footer(page: str, world: str):
    markup = render_world(world)["pages"][page]
    assert "Provenance" in markup, f"{world}/{page} has no provenance footer"


# --------------------------------------------------------- the honest empty

def test_the_all_empty_world_names_every_zones_milestone(empty_render):
    """THE honest-empty test. On day one the map is almost entirely hollow;
    the page is only complete if every unlit constellation says, in words,
    what will light it."""
    markup = empty_render["pages"]["arenamap"]
    zones = load_world("empty")["arena_map"]["data"]["zones"]
    assert len(zones) == 9
    for zone in zones:
        milestone = zone["milestone"]
        assert milestone.strip()
        assert htmllib.escape(milestone, quote=False) in markup or milestone in markup, (
            f"the empty index does not state the milestone for zone {zone['id']}: {milestone}"
        )
        assert zone["label"] in htmllib.unescape(markup)
        assert zone["sublabel"] in htmllib.unescape(markup)


def test_the_all_empty_world_is_a_complete_page_not_a_blank_one(empty_render):
    markup = empty_render["pages"]["arenamap"]
    # The map is drawn, not withheld: an empty season still gets its picture.
    assert 'class="arena-map"' in markup
    assert markup.count('class="dot') == 0, "an empty world has no dots to draw"
    assert 'class="zone-label"' in markup
    # Every cockpit tile is present (on its own page since the map became the
    # whole opening screen) and every one says something.
    headlines = text_of_class(empty_render["pages"]["cockpit"], "tile-headline")
    assert len(headlines) == 4, headlines
    assert all(h.strip() for h in headlines), headlines
    # And the honest-empty language, not the could-not-read language.
    assert "state--empty" in markup
    assert "state--unavailable" not in markup


@pytest.mark.parametrize("page", ["gauntlet", "killwall"])
def test_the_verdict_lit_views_name_their_lighting_milestone(page: str, empty_render):
    markup = empty_render["pages"][page]
    frame = RULES["empty_frames"][page]
    assert frame["title"] in markup
    assert frame["milestone"] in htmllib.unescape(markup)
    assert "Lights when:" in markup


def test_nothing_is_fabricated_in_the_all_empty_world(empty_render):
    """Every number on the empty page must trace to a source that was read and
    truthfully counted nothing — never to a default."""
    cockpit = {t["id"]: t for t in empty_render["cockpit"]}
    # Read and counted nothing: a zero is the truth here.
    assert cockpit["trials"]["headline"] == "0"
    # Not measurable at all: an em dash, not a zero.
    assert cockpit["clock"]["headline"] == MISSING
    assert cockpit["clock"]["fraction"] is None
    assert cockpit["qc"]["headline"] == MISSING
    assert cockpit["spend"]["headline"] == MISSING
    assert cockpit["spend"]["fraction"] == 0.0  # 0 of 3 qualifying months, reported by the source
    assert empty_render["fillsim"]["root_cause"] == MISSING
    assert empty_render["tributes"]["cards"] == []


# ------------------------------------- the two absences must look different

@pytest.mark.parametrize("page", PAGES)
def test_empty_and_unavailable_render_differently(page: str, empty_render, unavailable_render):
    """If these two ever render the same, the site is lying about the most
    consequential distinction it makes."""
    a = empty_render["pages"][page]
    b = unavailable_render["pages"][page]
    assert a != b, f"{page} renders identically for 'empty' and 'unavailable'"


def test_the_empty_page_uses_the_awaiting_language_only(empty_render):
    markup = empty_render["pages"]["arenamap"]
    assert RULES["status"]["empty"]["label"] in markup
    assert RULES["status"]["unavailable"]["label"] not in markup
    assert RULES["status"]["empty"]["glyph"] in markup
    assert RULES["status"]["unavailable"]["glyph"] not in markup


def test_the_unavailable_page_uses_the_could_not_read_language_only(unavailable_render):
    markup = unavailable_render["pages"]["arenamap"]
    assert RULES["status"]["unavailable"]["label"] in markup
    assert RULES["status"]["empty"]["label"] not in markup
    assert "state--unavailable" in markup
    assert "state--empty" not in markup


def test_the_unavailable_page_says_in_words_that_it_is_not_an_all_clear(unavailable_render):
    plain = htmllib.unescape(unavailable_render["pages"]["arenamap"]
                              + unavailable_render["pages"]["cockpit"])
    assert "not an all-clear" in plain.lower() or "NOT an all-clear" in plain
    assert "nothing has happened yet" in plain
    # And every reason is carried through from the snapshot, not summarised away.
    for name, raw in load_world("unavailable").items():
        if name in ("meta", "arena_map", "cornucopia", "spend", "trials"):
            assert raw["provenance"]["note"] in plain, name


def test_the_unavailable_world_fabricates_no_numbers(unavailable_render):
    """Could-not-read must never produce a figure. Every tile headline is an
    em dash — in particular the sacred N, which must not read as zero."""
    headlines = text_of_class(unavailable_render["pages"]["cockpit"], "tile-headline")
    assert headlines == [MISSING] * 4, headlines
    assert unavailable_render["cockpit"][3]["headline"] == MISSING


def test_the_two_worlds_disagree_about_the_sacred_n(empty_render, unavailable_render):
    empty_n = [t for t in empty_render["cockpit"] if t["id"] == "trials"][0]["headline"]
    unavailable_n = [t for t in unavailable_render["cockpit"] if t["id"] == "trials"][0]["headline"]
    assert (empty_n, unavailable_n) == ("0", MISSING)


def test_a_single_unreadable_source_does_not_blank_the_page(tmp_path):
    """Tile isolation, proved by breaking one file: the trials snapshot is
    replaced with garbage and the other three tiles must survive intact."""
    world_dir = tmp_path / "one-bad-file"
    shutil.copytree(FIXTURES / "populated", world_dir)
    (world_dir / "trials.json").write_text("{ this is not json", encoding="utf-8")
    (world_dir / "spend.json").unlink()

    result = _render_dir(world_dir)
    tiles = {t["id"]: t for t in result["cockpit"]}
    assert tiles["trials"]["state"] == "unknown"
    assert tiles["trials"]["headline"] == MISSING
    assert tiles["spend"]["state"] == "unknown"
    # ...and the tiles fed by files that ARE readable are untouched.
    assert tiles["qc"]["headline"] == "PASS"
    assert tiles["clock"]["headline"] == "39.3h / 72h"
    assert 'class="arena-map"' in result["pages"]["arenamap"]


def test_a_hostile_snapshot_cannot_inject_markup(tmp_path):
    """Snapshot text is data. A mechanism paragraph is verbatim author prose
    and reaches the page unmodified; it must reach it ESCAPED."""
    world_dir = tmp_path / "hostile"
    shutil.copytree(FIXTURES / "populated", world_dir)
    doc = json.loads((world_dir / "tributes.json").read_text())
    payload = '</blockquote><script>fetch("https://evil.example.com")</script><img onerror=x>'
    doc["data"]["tributes"][0]["mechanism"] = payload
    doc["data"]["tributes"][0]["name"] = '"><script>alert(1)</script>'
    (world_dir / "tributes.json").write_text(json.dumps(doc, indent=2, sort_keys=True))

    markup = _render_dir(world_dir)["pages"]["tributes"]

    # Parse what the browser would parse. The payload must survive only as
    # TEXT: no element and no attribute may be born from snapshot content.
    class _Scan(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tags = []
            self.handlers = []
            self.hrefs = []

        def handle_starttag(self, tag, attrs):
            self.tags.append(tag)
            for name, value in attrs:
                if name.lower().startswith("on"):
                    self.handlers.append((tag, name))
                if name.lower() in ("href", "src") and value:
                    self.hrefs.append(value)

    scan = _Scan()
    scan.feed(markup)
    assert "script" not in scan.tags
    assert "img" not in scan.tags
    assert scan.handlers == []
    assert all("evil.example.com" not in h for h in scan.hrefs)
    assert "&lt;script&gt;" in markup
    # The text itself is still there, verbatim, once unescaped.
    assert payload in htmllib.unescape(markup)


def _render_dir(directory):
    """Run the harness over an ad-hoc world built in a tmp dir."""
    import subprocess
    from tests.capitol_site.conftest import HARNESS, REPO_ROOT, node_binary
    proc = subprocess.run(
        [node_binary(), str(HARNESS), str(directory), NOW_ISO],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# -------------------------------------------------- the populated evidence

def test_the_mechanism_paragraph_is_verbatim_and_prominent(populated_render):
    """Intake's hardest rule made visible: the mechanism is the reason the
    edge should exist, and the site must not truncate, summarise or reflow it."""
    markup = populated_render["pages"]["tributes"]
    source = load_world("populated")["tributes"]["data"]["tributes"][0]["mechanism"]
    assert len(source) > 400
    assert source in htmllib.unescape(markup)
    assert 'class="mechanism"' in markup
    assert populated_render["tributes"]["cards"][0]["mechanism"] == source


def test_the_calibration_trail_shows_every_decision_with_its_reason(populated_render):
    markup = populated_render["pages"]["calibration"]
    plain = htmllib.unescape(markup)
    fields = [f for s in populated_render["calibration"]["symbols"] for f in s["fields"]]
    assert {f["status"] for f in fields} >= {
        "applied", "withheld_rules3", "not_estimable",
        "applied_amendment4", "rescinded_amendment5",
    }, "the populated fixture must exercise every status in the contract"
    for field in fields:
        assert field["chip"]["label"] in plain
        assert field["reason"][:60] in plain
    # A field with no measurement renders an em dash, not a zero.
    tod = [f for f in fields if f["field"] == "tod_spread_mult"][0]
    assert (tod["guess"], tod["measured"], tod["applied"]) == (MISSING, MISSING, MISSING)


def test_the_fillsim_page_makes_not_validatable_legible(populated_render):
    """The point of this page is that 1.8% must LOOK like 1.8%: the clean-sample
    bar is what turns a table cell into a visible verdict."""
    vm = populated_render["fillsim"]
    by_symbol = {s["symbol"]: s for s in vm["symbols"]}
    assert by_symbol["ETH-USD"]["verdict"] == "NOT VALIDATABLE"
    assert by_symbol["ETH-USD"]["clean_fraction"] == pytest.approx(0.018)
    assert by_symbol["SOL-USD"]["clean_fraction"] == pytest.approx(0.984)
    assert by_symbol["ETH-USD"]["verdict_tone"] != by_symbol["SOL-USD"]["verdict_tone"]
    markup = populated_render["pages"]["fillsim"]
    assert "width:1.8%" in markup and "width:98.4%" in markup
    assert htmllib.unescape(markup).count("optimism") >= 3


def test_the_safeguard_board_shows_h1_closed_and_h2_open(populated_render):
    vm = populated_render["safeguards"]
    findings = {f["id"]: f for f in vm["findings"]}
    assert findings["H1"]["chip"]["label"] == "CLOSED"
    assert findings["H2"]["chip"]["label"] == "OPEN"
    assert findings["H1"]["chip"]["tone"] != findings["H2"]["chip"]["tone"]
    markup = populated_render["pages"]["safeguards"]
    assert "H1" in markup and "H2" in markup
    # An un-run suite is UNKNOWN — which is could-not-read, not green.
    unknown = [s for s in vm["suites"] if s["status"] == "unknown"][0]
    assert unknown["chip"]["tone"] == "unavailable"


def test_the_observatory_tilt_table_is_flagged_a_placeholder(populated_render):
    """RULES §5's numbers are provisional until a Phase 7 amendment — the page
    must say so rather than presenting them as final (CONTRACT: 'the page must
    say so')."""
    vm = populated_render["observatory"]
    assert vm["tilt_table"]["is_placeholder"] is True
    assert vm["tilt_table"]["rows"][0] == {
        "regime": "Risk-on / low vol", "gross": "100%", "family_tilts": "neutral",
    }
    markup = populated_render["pages"]["observatory"]
    assert "placeholders" in markup.lower()
    assert "Risk-on / low vol" in markup and "100%" in markup


def test_the_observatory_shows_the_regime_and_the_hysteresis_gauge(populated_render):
    vm = populated_render["observatory"]
    assert vm["regime"]["label"] == "VOL SPIKE"
    assert vm["hysteresis"]["days_persisted"] == 3
    assert vm["hysteresis"]["eligible"] is False
    markup = populated_render["pages"]["observatory"]
    assert "VOL SPIKE" in markup
    assert "3 / 5 days persisted" in markup
    assert "NOT YET ELIGIBLE" in markup
    assert "ELIGIBLE FOR A TILT" not in markup


def test_the_observatory_counterfactual_can_ship_a_negative_finding(populated_render):
    """SPEC §11: 'if dynamic adds nothing, that is the finding and it ships.'
    The populated fixture's dynamic overlay costs a little versus static
    equal-risk, and the page must show that plainly — never hide a losing
    comparison."""
    vm = populated_render["observatory"]
    assert vm["counterfactual"]["gap"] == "-0.0030"
    markup = populated_render["pages"]["observatory"]
    assert "-0.0030" in markup
    assert "cf-chart" in markup
    assert 'class="cf-line cf-line--dynamic"' in markup
    assert 'class="cf-line cf-line--static"' in markup


def test_the_observatory_reads_differently_when_empty_and_when_unreadable(
    empty_render, unavailable_render
):
    empty = empty_render["pages"]["observatory"]
    unavailable = unavailable_render["pages"]["observatory"]
    assert empty != unavailable
    assert "AWAITING FIRST RECORD" in empty
    assert "COULD NOT READ" not in empty
    assert "COULD NOT READ" in unavailable
    assert "AWAITING FIRST RECORD" not in unavailable
    # the reason for each absence is carried through, not summarised away
    assert "carries no" in htmllib.unescape(empty)
    assert "RULES.md could not be read" in htmllib.unescape(unavailable)


def test_the_observatory_glossary_terms_carry_their_explanation(populated_render):
    markup = populated_render["pages"]["observatory"]
    for term in ("hysteresis", "dynamic-vs-static counterfactual"):
        assert RULES["glossary"][term] in htmllib.unescape(markup), term


def test_a_live_page_still_shows_the_states_of_its_unlit_neighbours(populated_render):
    """The populated world has real tributes and no verdict yet. The gauntlet
    frame must therefore be AWAITING with its milestone — not blank, and not
    could-not-read."""
    frame = populated_render["gauntlet_frame"]
    assert frame["state"] == "empty"
    assert frame["lit"] is False
    markup = populated_render["pages"]["gauntlet"]
    assert "state--empty" in markup
    assert load_world("populated")["verdicts"]["provenance"]["note"] in htmllib.unescape(markup)


def test_a_lit_source_with_no_view_yet_says_that_instead_of_awaiting(tmp_path):
    """The mirror-image failure of a fabricated number: showing 'awaiting the
    first verdict' over a file that HAS verdicts. The frame must flip."""
    world_dir = tmp_path / "first-verdict"
    shutil.copytree(FIXTURES / "populated", world_dir)
    doc = json.loads((world_dir / "verdicts.json").read_text())
    doc["provenance"]["status"] = "live"
    doc["provenance"].pop("note", None)
    doc["data"]["verdicts"] = [{
        "tribute_id": "TG-001", "outcome": "FAIL", "holdout_status": "NOT_RUN",
        "graduation_blockers": ["dsr below threshold"],
        "gates": [{"gate": "dsr", "spec_step": 3, "status": "FAIL"}],
    }]
    (world_dir / "verdicts.json").write_text(json.dumps(doc, indent=2, sort_keys=True))

    result = _render_dir(world_dir)
    assert result["gauntlet_frame"]["lit"] is True
    markup = result["pages"]["gauntlet"]
    assert "state--empty" not in markup
    assert "Records exist for this view now" in markup
    assert "frame--lit" in markup


def test_a_live_file_with_no_rows_is_flagged_not_left_blank(tmp_path):
    """The contract says `live` means real records are present, so this state
    should not exist. If it ever does, the section must say so — a silently
    blank panel under a green status is the exact shape of a stale green."""
    world_dir = tmp_path / "live-but-empty"
    shutil.copytree(FIXTURES / "populated", world_dir)
    doc = json.loads((world_dir / "tributes.json").read_text())
    doc["data"]["tributes"] = []
    (world_dir / "tributes.json").write_text(json.dumps(doc, indent=2, sort_keys=True))

    markup = _render_dir(world_dir)["pages"]["tributes"]
    assert "state--inconsistent" in markup
    assert "SNAPSHOT DISAGREES WITH ITSELF" in markup
    # ...and it is not mistaken for either of the two honest absences.
    assert "state--empty" not in markup
    assert "state--unavailable" not in markup


# --------------------------------------------------------------- glossary

def test_the_glossary_page_defines_every_term_the_site_uses(populated_render):
    markup = populated_render["pages"]["glossary"]
    plain = htmllib.unescape(markup)
    for term, definition in RULES["glossary"].items():
        assert term in plain, term
        assert definition in plain, term


@pytest.mark.parametrize("page,needed", [
    ("fillsim", ["optimism (bps)", "clean sample"]),
    ("tributes", ["holdout"]),
])
def test_terms_of_art_carry_their_explanation_where_they_appear(page, needed, populated_render):
    plain = htmllib.unescape(populated_render["pages"][page])
    for term in needed:
        assert RULES["glossary"][term] in plain, f"{page} uses {term} with no plain-language gloss"


# ------------------------------------------------------------------ links

def test_no_rendered_link_leaves_this_site(world):
    for page, markup in render_world(world)["pages"].items():
        for href in attrs_of(markup, "a", "href"):
            assert mirror.safe_href(href) == href, f"{world}/{page} links to {href}"


# ------------------------------------------------------- the Atlas (D-140)
# The Atlas is a port of the operator's Claude Design canvas (Atlas.dc.html):
# these tests hold the honesty rules on that markup.

def test_the_empty_atlas_names_what_lights_every_door(empty_render):
    """The honest-empty rule for the landing page: no door is lit, and every
    unlit door says in words what will light it."""
    markup = htmllib.unescape(empty_render["pages"]["index"])
    for dest in RULES["destinations"]:
        assert dest["label"] in markup
        assert dest["lights"] in markup, f"{dest['id']} does not say what lights it"
    assert 'dest dest--lit' not in markup, "an empty world has no lit door"
    assert 'dest dest--faint' in markup
    assert RULES["status"]["unavailable"]["label"] not in markup
    assert "⊘" not in markup


def test_the_empty_atlas_dial_reads_zero_from_the_rules_not_a_measurement(empty_render):
    """$0.00 in the system is RULES §6 (nothing is funded before Phase 4), and
    an empty ledger truthfully sums to $0.00 running costs — both are facts
    read, not defaults."""
    markup = empty_render["pages"]["index"]
    assert "Money in the system" in markup
    assert 'class="dial-money empty">$0.00<' in markup
    assert 'class="dial-delta empty">$0.00<' in markup
    assert "−$" not in markup


def test_the_unavailable_atlas_cannot_be_read_as_all_clear(unavailable_render):
    markup = htmllib.unescape(unavailable_render["pages"]["index"])
    assert "⊘" in markup, "the could-not-read glyph is missing from the Atlas"
    assert 'dest dest--unavailable' in markup
    assert 'class="dial-delta unavailable"' in markup
    assert 'class="dial-money empty">$0.00<' in markup  # the rule still holds; the ledger does not
    assert RULES["status"]["unavailable"]["label"] in markup
    note = load_world("unavailable")["tributes"]["provenance"]["note"]
    assert note in markup


def test_the_populated_atlas_dial_is_the_ledgers_running_costs_and_nothing_else(populated_render):
    """Running costs = infra only in the fixture (LLM is a building cost, D-136):
    12.72 + 7.40 = 20.12. The dial shows $0.00 in the system with exactly that
    beside it, negative."""
    markup = populated_render["pages"]["index"]
    assert 'class="dial-money empty">$0.00<' in markup
    assert 'class="dial-delta neg">−$20.12<' in markup
    assert 'dest dest--lit' in markup
    assert 'data-dest="ledger"' in markup
    assert "Where the money is" in markup


@pytest.mark.parametrize("world", WORLDS)
def test_the_atlas_has_both_stages_and_one_dial_each(world: str):
    markup = render_world(world)["pages"]["index"]
    assert markup.count('class="atlas-stage atlas-stage--desktop"') == 1
    assert markup.count('class="atlas-stage atlas-stage--phone"') == 1
    assert markup.count('class="needle"') == 2
    assert markup.count('class="hub"') == 2
    assert markup.count("<a class=\"dest ") == 2 * len(RULES["destinations"])
    assert markup.count("COMMONWEALTH") >= 0  # the letters arc is spelt one glyph at a time
    assert markup.count('class="letter"') == 2 * len("COMMONWEALTH ATLAS")


def test_quantbot_says_it_is_not_connected_on_every_star_map_page(populated_render):
    for page in ("index", "trading", "testing", "research", "graveyard", "data", "ledger"):
        markup = populated_render["pages"][page]
        assert 'id="qb-pill"' in markup, page
        assert "not connected" in markup, page
        assert "nothing here can move capital" in markup, page


# ---------------------------------------------------------------- the Data page (D-149)


@requires_node
def test_the_data_page_shows_one_bar_per_asset_class(populated_render):
    """Recorded feeds are grouped by asset class — prediction markets, crypto,
    equities — each a collapsed bar with a health word and every feed inside."""
    markup = populated_render["pages"]["data"]
    for cls in ("prediction", "crypto", "equities"):
        assert f'data-class="{cls}"' in markup, cls
        assert f'aria-controls="ac-{cls}"' in markup, cls
        assert f'id="ac-{cls}" hidden' in markup, cls
    # the populated fixture: 3 of 4 Kalshi feeds recording; crypto 2 recording, 1 silent, 1 off
    assert markup.count('class="acard ') == 0  # class attribute order is lcard acard …
    assert "Prediction markets" in markup and "Kraken spot" in markup and "WRDS / CRSP" in markup
    assert "3 recording" in markup and "1 late" in markup
    assert "2 recording" in markup and "1 silent" in markup and "1 off" in markup
    # Kalshi markets are grouped by series inside their bar
    assert "KXFED" in markup and "4 markets" in markup
    # a resolved market reads "settled", not "silent": its row is the answer,
    # not a pulse (D-151)
    assert "1 settled" in markup and ">settled<" in markup
    # a paused channel reads off, never an outage; states come from the store
    assert ">off<" in markup
    assert "aged against the QC tolerances" in markup  # states come from the store (apostrophes are escaped)


@requires_node
def test_the_equities_class_is_marked_research_not_given_a_health_word(populated_render):
    """Equities has no feed and never will: WRDS/CRSP is queried when a study
    runs, and District 2 is paper-only by design (D-142, D-154). So the bar
    carries a RESEARCH tag, and its state word is its own — "not recorded" —
    rather than a recording health word it has no standing to use."""
    markup = populated_render["pages"]["data"]
    assert '<span class="actag"' in markup
    assert ">RESEARCH<" in markup
    assert "not recorded" in markup
    # the tag explains itself where it sits, in the page's own words
    assert "queried for research and is never traded on" in markup
    # and it is NOT a health word: the research class claims neither health
    # nor silence
    equities = markup.split('data-class="equities"')[1].split("</div></div>")[0]
    for health_word in (">recording<", ">silent<", ">late<", ">partial<"):
        assert health_word not in equities, health_word


@requires_node
def test_the_equities_class_lists_its_research_datasets_with_the_licence(populated_render):
    """Where the other classes show feeds, equities shows what it is licensed
    to query — with the licence line and the holdout on every row."""
    markup = populated_render["pages"]["data"]
    assert "crsp.dsenames" in markup and "crsp.dsf" in markup
    assert "6 datasets" in markup
    # the sentence that says plainly why there is no feed
    assert (
        "queried at research time, never recorded — District 2 is paper-only by design"
        in markup
    )
    # the licence, on the row
    assert "licensed academic — research only, never traded" in markup
    # the holdout RULES §1 fixes for D2, refused before any SQL is sent
    assert "2024-07-01 → 2026-06-30" in markup
    assert "refused at the source" in markup


@requires_node
def test_the_research_datasets_show_coverage_as_counts_and_spans_only(populated_render):
    """The WRDS academic licence forbids redistributing a row, so the page can
    only ever have counts and date spans to draw (D-142)."""
    markup = populated_render["pages"]["data"]
    assert "104,216 listing intervals" in markup
    assert "32,871 distinct tickers" in markup
    assert "21,590 with a delisting date" in markup
    assert "listed 1925-12-31 → 2026-08-29" in markup
    assert "proved by data/d2/universe.csv.gz" in markup


@requires_node
def test_the_three_dataset_states_are_kept_apart(populated_render):
    """``ready`` (an artefact proves the query runs), ``licensed`` (nothing
    pulled yet) and ``could not look`` (no credentials on that machine) are
    three different facts and must not collapse into one another."""
    markup = populated_render["pages"]["data"]
    assert ">ready<" in markup
    assert ">licensed<" in markup
    assert "could not look" in markup
    # "we could not look from there" is never "this is not licensed"
    assert "NOT &#39;not licensed&#39;" in markup or "NOT 'not licensed'" in markup


@requires_node
def test_the_research_class_reads_differently_when_empty_and_when_unreadable(
    empty_render, unavailable_render
):
    """The honest-empty rule, applied to the research class.

    "No dataset is licensed yet" and "we could not read which datasets are
    licensed" are different facts about District 2's research data, and
    collapsing them would let a machine that cannot see docs/wrds.md render as
    a project that has no research licence. The RESEARCH tag and the class's
    own state word survive both, because neither depends on the data.
    """
    empty = empty_render["pages"]["data"]
    unavailable = unavailable_render["pages"]["data"]

    empty_class = empty.split('data-class="equities"')[1]
    unavailable_class = unavailable.split('data-class="equities"')[1]
    assert empty_class != unavailable_class

    # empty: the source works and truthfully holds nothing yet, and says what
    # would fill it
    assert "No research dataset is licensed yet" in empty_class
    assert "check_wrds_access" in empty
    assert "could not read" not in empty_class

    # unavailable: we could not look, and it is not an all-clear
    assert "COULD NOT READ" in unavailable_class
    assert "docs/wrds.md could not be read" in unavailable
    assert "NOT" in unavailable_class

    # the tag and the class's own word are properties of the class, not of the
    # data, so they are legible in every world
    for markup in (empty_class, unavailable_class):
        assert ">RESEARCH<" in markup or ">RESEARCH<" in markup.split("</div>")[0]
    assert ">RESEARCH<" in empty and ">RESEARCH<" in unavailable
    assert "not recorded" in empty and "not recorded" in unavailable


@requires_node
def test_the_data_page_classes_say_no_feed_in_the_empty_world_and_could_not_read_in_the_unavailable_one(
    empty_render, unavailable_render
):
    empty = empty_render["pages"]["data"]
    unavailable = unavailable_render["pages"]["data"]
    # prediction and crypto are feed classes and say so; equities is a research
    # class and is counted separately below (D-154)
    assert empty.count("no feed") >= 2 and "Nothing recorded for this class" in empty
    assert "not recorded" in empty and ">RESEARCH<" in empty
    assert "could not read" in unavailable
    assert "data/arctic/" in unavailable or "could not be parsed" in unavailable
    assert "could not read" not in empty


# --------------------------------------------------------- the Trading rail

@requires_node
@pytest.mark.parametrize("world", WORLDS)
def test_the_transaction_filter_rail_offers_every_declared_asset_class(world):
    """The Trading page names the world the way the Data page does (D-154).

    The rail describes the world, not today's rows: a declared asset class
    appears whether or not anything has ever traded in it, in all three data
    worlds, because whether a class exists is not a fact about the snapshot.
    """
    markup = render_world(world)["pages"]["trading"]
    assert "Asset class" in markup
    for value, label in (("prediction", "Prediction markets"), ("crypto", "Crypto"),
                         ("equities", "Equities")):
        assert f'data-key="class" data-val="{value}"' in markup, (world, value)
        assert label in markup, (world, label)
    # the rail is wired to the same list, and therefore the same existing
    # applyFilters delegation, as every other group
    assert markup.count('data-list="tx-list"') >= 5


@requires_node
def test_the_asset_class_filter_values_are_the_ids_the_shared_mapping_returns(populated_render):
    """The filter value a row must carry is the id ``assetClassFor`` returns, so
    a row can be tagged straight from that function. A label here would need a
    translation step, and that step is where the two pages would drift apart."""
    markup = populated_render["pages"]["trading"]
    assert 'data-val="prediction"' in markup
    assert 'data-val="Prediction markets"' not in markup


@requires_node
def test_district_and_asset_class_are_kept_as_separate_axes(populated_render):
    """D3 is prediction markets today and D1 crypto, but a district is an
    organisational unit and an asset class is what is traded. Both groups stay,
    they compose, and neither is labelled so it could be read as the other."""
    markup = populated_render["pages"]["trading"]
    assert "District" in markup and "Asset class" in markup
    # the district group still offers its codes, untouched
    for code in ("D1", "D2", "D3"):
        assert f'data-key="district" data-val="{code}"' in markup, code
    # and each group says which axis it is
    assert "organisational unit — not the asset class" in markup
    assert "what is traded — not the district" in markup


@requires_node
@pytest.mark.parametrize("world", WORLDS)
def test_the_equities_filter_carries_the_research_tag(world):
    """Equities must never read as something that will be traded here: D2 is
    paper-only by design and CRSP is research-licensed (D-142)."""
    markup = render_world(world)["pages"]["trading"]
    rail = markup.split("Asset class")[1]
    equities = rail.split('data-val="equities"')[1]
    assert "RESEARCH" in equities.split("</button>")[0]
    assert "queried for research and is never traded on" in equities.split("</button>")[0]


@requires_node
@pytest.mark.parametrize("world", WORLDS)
def test_a_filter_matching_nothing_can_say_so_apart_from_nothing_existing(world):
    """Two different facts, and the page must not blur them.

    "No pod is live, so there are no transactions at all" is the standing
    empty state. "Transactions exist but none matches this filter" is a
    statement about the filter. ``applyFilters`` already distinguishes them but
    needs somewhere to write the second one; without this element the day
    transactions arrive is the day the distinction silently stops existing.
    """
    markup = render_world(world)["pages"]["trading"]
    tx = markup.split('id="tx-list"')[1]
    assert 'class="sb-empty sb-empty--filter" hidden' in tx
    # and the all-empty sentence is still the one shown today
    assert "No pod is live" in tx


# --- the alert board and its chip (D-158) ------------------------------------
#
# The operator's ask was "tell me something is wrong without me going to look".
# So the chip has to be on every page in the chrome, and it must never read as
# calm when the board could not be read.

@requires_node
def test_the_alert_chip_is_on_every_page_in_all_three_worlds():
    for world in WORLDS:
        pages = render_world(world)["pages"]
        for name, html in pages.items():
            assert "alertchip" in html, f"{world}/{name} has no alert chip"


@requires_node
def test_the_populated_world_says_needs_you_and_names_the_feed():
    html = render_world("populated")["pages"]["data"]
    assert "needs you" in html
    assert "alertchip--bad" in html
    assert "1 expected feed has gone quiet" in html
    assert "kraken SOL-USD trades" in html
    assert "runbook" in html, "an alert without somewhere to go gets ignored"


@requires_node
def test_the_atlas_carries_the_chip_on_desktop_and_on_the_phone():
    html = render_world("populated")["pages"]["index"]
    desk = html.split('atlas-stage--phone')[0]
    phone = html.split('atlas-stage--phone')[1]
    assert "alertchip" in desk, "the desktop Atlas must carry it"
    assert "alertchip" in phone, "the phone Atlas must carry it too"
    assert "alertchip--sm" in phone, "the phone chip is the compact one"


@requires_node
def test_an_unreadable_board_never_reads_as_all_clear():
    html = render_world("unavailable")["pages"]["data"]
    assert "could not read" in html.lower()
    assert "alertchip--unavailable" in html
    # the WORD the chip shows is never the calm one; the sentence may well say
    # "which is NOT the same as all clear", and that is the point
    assert 'class="alertchip-word">could not read<' in html
    assert 'class="alertchip-word">all clear<' not in html


@requires_node
def test_the_empty_world_states_its_two_absences_rather_than_passing():
    html = render_world("empty")["pages"]["data"]
    assert "No audit has ever run" in html
    assert "The store holds no feed at all" in html
    assert 'class="alertchip-word">all clear<' not in html
