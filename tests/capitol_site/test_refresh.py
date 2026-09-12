"""The Capitol refreshes itself without losing the reader (D-153).

Three things are tested here, and they are different kinds of thing:

* **the rules**, driven directly through the functions boot.js exports, over a
  small DOM built in ``refresh_harness.js``;
* **the premise those rules rest on**, checked against the HTML the real
  renderers actually emit — every piece of state a reader can open must carry
  something stable to key it by, or the refresh could not put it back;
* **the network surface**, which a refresh loop is exactly the kind of change
  that would grow.

The harness needs `node`; the premise and surface checks are pure Python and
never skip.
"""
from __future__ import annotations

import json
import re
import subprocess
from html.parser import HTMLParser

import pytest

from tests.capitol_site.conftest import (
    HERE, REPO_ROOT, SITE, WORLDS, node_binary, render_world, requires_node,
)

BOOT = SITE / "js" / "boot.js"
REFRESH_HARNESS = HERE / "refresh_harness.js"


def _harness() -> dict:
    proc = subprocess.run(
        [node_binary(), str(REFRESH_HARNESS)],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )
    assert proc.returncode == 0, f"the refresh harness failed to run:\n{proc.stderr}"
    return json.loads(proc.stdout)


@pytest.fixture(scope="module")
def harness() -> dict:
    if node_binary() is None:
        pytest.skip("node is not available")
    return _harness()


# ----------------------------------------------------------------- the cadence

def test_the_cadence_is_one_named_constant():
    source = BOOT.read_text(encoding="utf-8")
    declarations = re.findall(r"^\s*var REFRESH_MS = (\d+);", source, flags=re.MULTILINE)
    assert declarations == ["30000"], (
        "the refresh cadence must be exactly one named constant, declared once"
    )
    # declared near the top, where someone changing it will find it
    assert source.index("var REFRESH_MS") < source.index("var SNAPSHOTS")


@requires_node
def test_the_constant_is_what_the_page_uses(harness):
    assert harness["refresh_ms"] == 30000


# ------------------------------------------------------- never lose the reader

@requires_node
def test_a_refresh_keeps_every_piece_of_the_readers_place(harness):
    """The whole point: open a row, switch tab, filter, chat, open the sheet —
    then re-render from scratch and find all of it exactly as it was."""
    before, after, fresh = harness["before"], harness["after"], harness["fresh"]
    lost = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
    assert lost == {}, f"the refresh lost the reader's place: {lost}"
    # and the re-rendered tree really was clean, so the restore did the work
    # rather than the assertion passing on a tree that never changed
    assert all(before[k] != fresh[k] for k in before), (
        "the harness's re-render is not actually a fresh render"
    )


@requires_node
def test_the_expanded_row_and_its_body_both_come_back(harness):
    after = harness["after"]
    assert after["row_expanded"] == "true"
    assert after["row_body_hidden"] is False
    assert "open" in after["row_class"]


@requires_node
def test_an_open_sheet_survives_a_refresh(harness):
    after = harness["after"]
    assert after["sheet_hidden"] is False
    assert after["sheet_kind"] == "break"
    assert after["sheet_label"] == "Where the money is"
    assert after["sheet_title"] == "Where the money is"
    assert after["scrim_hidden"] is False


@requires_node
def test_the_quantbot_keeps_its_conversation_and_its_half_typed_question(harness):
    after = harness["after"]
    assert after["qb_panel_hidden"] is False
    assert [m["text"] for m in after["qb_log"]] == ["who is trading?", "Not connected."]
    assert [m["cls"] for m in after["qb_log"]] == ["msg msg--you", "msg msg--bot"]
    assert after["qb_log_scroll"] == 88
    assert after["qb_input"] == "half a question"


@requires_node
def test_scroll_and_focus_come_back(harness):
    assert harness["captured_scroll"] == {"x": 40, "y": 120}
    assert harness["scrolled_to"] == {"x": 40, "y": 120}
    assert harness["focus_restored"] is True


# ------------------------------------------------- never interrupt an interaction

@requires_node
def test_a_quiet_page_refreshes(harness):
    assert harness["blocked"]["quiet"] == ""


@requires_node
def test_a_background_tab_does_not_poll(harness):
    assert harness["blocked"]["hidden_tab"] == "hidden"


@requires_node
def test_a_tick_is_skipped_while_the_reader_is_interacting(harness):
    blocked = harness["blocked"]
    assert blocked["pointer_down"] == "pointer"
    assert blocked["focus_in_input"] == "focus"
    assert blocked["focus_in_button"] == "focus"
    assert blocked["focus_inside_a_button"] == "focus", (
        "focus inside a control counts: the element that has it may be a span"
    )


@requires_node
def test_reading_is_not_interacting(harness):
    """A focused link is someone reading, not someone typing. If this blocked,
    the page would stop refreshing the moment anyone tabbed through it."""
    assert harness["blocked"]["focus_on_a_link"] == ""


@requires_node
def test_state_that_cannot_be_restored_stops_the_tick(harness):
    """The escape hatch for rule 1: if something is open and carries nothing to
    key it by, the refresh does not happen while it is open — it is never
    closed behind the reader's back."""
    assert harness["blocked"]["unkeyable_open"] == "unrestorable"
    assert harness["blocked"]["unkeyable_closed"] == "", (
        "once it is closed there is nothing to lose and the page must refresh again"
    )


# ------------------------------------------------- never show stale data as fresh

@requires_node
def test_a_failed_tick_is_a_failure_and_a_missing_file_is_not(harness):
    failed = harness["tick_failed"]
    assert failed["all_good"] is False
    assert failed["one_stopped_parsing"] is True, (
        "a file that was readable and no longer parses must not be rendered as fresh"
    )
    assert failed["everything_gone"] is True
    assert failed["no_answer_at_all"] is True
    assert failed["absent_all_along"] is False, (
        "a file that has never been there is honest-empty, not a refresh failure"
    )
    assert failed["first_load"] is False


@requires_node
def test_the_live_indicator_reports_polling_and_never_the_datas_age(harness):
    text = harness["live_text"]
    assert text["failed"] == (
        "auto-refresh · refresh failed — showing the last good snapshot"
    )
    assert text["updated"] == "auto-refresh · live · updated 12s ago"
    assert text["minutes"] == "auto-refresh · live · updated 2m ago"
    assert text["just_updated"] == "auto-refresh · live · just updated"
    assert text["paused"].startswith("auto-refresh · paused")
    for line in text.values():
        assert line.startswith("auto-refresh · "), (
            "every line names what it is about, so it cannot read as the snapshot's age"
        )
    # the one that reports success says nothing about the snapshot at all
    for phrase in ("snapshot", "as of", "stale"):
        assert phrase not in text["updated"]
        assert phrase not in text["just_updated"]


@requires_node
def test_the_indicator_is_never_part_of_the_rendered_markup(harness, populated_render):
    """It lives outside #app on purpose: a re-render replaces #app wholesale,
    and an indicator inside it would be destroyed by the very tick it reports."""
    for page, html in populated_render["pages"].items():
        assert harness["live_id"] not in html, page
        assert "auto-refresh" not in html, page


def test_the_freshness_banner_still_owns_the_word_snapshot(populated_render):
    """The two must not be confusable. The banner is the data's age and says
    'snapshot'; the live indicator is the page's polling and never does."""
    html = populated_render["pages"]["data"]
    assert 'class="freshness' in html
    assert "snapshot " in html


# ------------------------------------------------------------ a silent swap

@requires_node
def test_a_refresh_does_not_replay_the_pages_arrival(harness):
    """D-147 gives the Atlas and its doors a one-shot entrance, and the panels
    a pop. Those are keyed to the element existing, so a re-render would replay
    them — the doors flying in every thirty seconds. A swap is silent."""
    swap = harness["silent_swap"]
    assert swap["atlas"] == "none"
    assert swap["stage"] == "none"
    assert swap["door"] == "none"
    assert swap["open_sheet"] == "none", "an already-open sheet must not pop again"


@requires_node
def test_the_silent_swap_takes_nothing_else_away(harness):
    """Only the arrival is suppressed: a panel the reader has not opened yet
    still animates when they open it, and the decorative loops keep running."""
    swap = harness["silent_swap"]
    assert swap["closed_panel"] == ""
    assert swap["decorative_loop"] == ""


def test_reduced_motion_is_the_stylesheets_job_and_still_covers_the_doors():
    """The refresh adds no motion of its own, so reduced-motion safety is
    whatever capitol.css already promised (D-147). This pins that the promise
    still covers the elements a refresh re-creates."""
    css = (SITE / "css" / "capitol.css").read_text(encoding="utf-8")
    block = css[css.index("prefers-reduced-motion"):]
    assert "animation: none" in block


# --------------------------------------------- the premise, on the real markup

class _Stateful(HTMLParser):
    """What a reader can open, and whether a refresh could find it again.

    The rule checked here is the one boot.js restores by, and it is
    deliberately NOT a list of class names: an element is restorable when some
    control names it through `aria-controls` and it carries that id. Keying off
    class names instead is exactly the bug this guard exists to catch — the
    Data page's asset-class bars (D-149) open a `.ac-body`, not the
    scoreboard's `.row-body`, and a class list quietly stopped restoring them.
    """

    def __init__(self):
        super().__init__()
        self.ids: set[str] = set()
        self.controls: list[tuple[str, str]] = []
        self.unkeyable: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {name: (value or "") for name, value in attrs}
        classes = a.get("class", "").split()
        if a.get("id"):
            self.ids.add(a["id"])
        if a.get("aria-controls"):
            self.controls.append((tag, a["aria-controls"]))
        if "aria-expanded" in a and not (a.get("id") or a.get("aria-controls")):
            self.unkeyable.append(f"<{tag} aria-expanded> class={a.get('class')}")
        if "dest" in classes and "data-dest" not in a:
            self.unkeyable.append(f"<{tag} class=dest> has no data-dest")
        if "filter" in classes and "data-key" not in a:
            self.unkeyable.append(f"<{tag} class=filter> has no data-key")

    def dangling(self) -> list:
        return [f"<{tag} aria-controls={target}>" for tag, target in self.controls
                if target not in self.ids]


@pytest.mark.parametrize("world", WORLDS)
def test_every_openable_element_can_be_put_back(world):
    """The refresh's rule 1 is only sound if the markup makes it possible.

    A control whose target does not exist, or a door or filter chip with
    nothing stable to key it by, would be silently closed by a tick (or, at
    best, stop the page refreshing while it is open)."""
    render = render_world(world)
    for page, html in render["pages"].items():
        parser = _Stateful()
        parser.feed(html)
        assert parser.unkeyable == [], (
            f"{page} ({world}) renders state a refresh could not restore: {parser.unkeyable}"
        )
        assert parser.dangling() == [], (
            f"{page} ({world}) has controls pointing at nothing: {parser.dangling()}"
        )


def test_the_real_pages_have_disclosures_to_check():
    """A scan over nothing is a scan that can never fail."""
    parser = _Stateful()
    for html in render_world("populated")["pages"].values():
        parser.feed(html)
    assert len(parser.controls) >= 5, parser.controls
    assert parser.ids


def test_the_unkeyable_scan_can_actually_fail():
    parser = _Stateful()
    parser.feed('<button class="row-expand" aria-expanded="false">x</button>')
    assert parser.unkeyable, "the scan is a no-op"
    dangler = _Stateful()
    dangler.feed('<button aria-controls="nowhere" id="b">x</button>')
    assert dangler.dangling(), "the dangling-control scan is a no-op"


# ------------------------------------------------------------ network surface

def test_the_refresh_added_no_fetch():
    """`tests/capitol_site/test_static_hygiene.py` proves every fetch points at
    ./data/. This proves the refresh did not add a second call site at all —
    a tick re-uses load(), the one the first render uses."""
    source = BOOT.read_text(encoding="utf-8")
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    source = re.sub(r"^\s*//.*$", " ", source, flags=re.MULTILINE)
    calls = re.findall(r"fetch\s*\(([^)]*)\)", source, flags=re.DOTALL)
    assert len(calls) == 1, f"boot.js now has {len(calls)} fetch call sites: {calls}"
    assert calls[0].split(",")[0].strip() == '"./data/" + name + ".json"'


def test_the_refresh_reaches_for_no_other_browser_api():
    """A refresh loop is where a beacon, a poll over a socket or a service
    worker would arrive. None of them are here."""
    source = BOOT.read_text(encoding="utf-8")
    for forbidden in ("navigator.", "localStorage", "sessionStorage", "indexedDB",
                      "serviceWorker", "Worker(", "eval("):
        assert forbidden not in source, f"boot.js reaches for {forbidden}"


def test_the_loop_degrades_to_todays_page():
    """No timers, or the loop switched off, and nothing about the page changes."""
    source = BOOT.read_text(encoding="utf-8")
    assert 'typeof setInterval !== "function"' in source
    assert 'getAttribute("data-refresh") === "off"' in source
