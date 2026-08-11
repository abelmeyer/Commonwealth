"""Prove the site works the way a BROWSER loads it, not only the way node does.

Everything else in this suite reaches the site's functions through
``require()``. A page that renders under CommonJS can still be blank in a
browser — a module that forgot to publish its global, a script tag in the
wrong order, a stray `module.exports` at the top level. This file loads the
five files as classic scripts into a sandbox with no `require` and no
`module`, exactly as the HTML does, and renders from the resulting globals.
"""
from __future__ import annotations

import json
import subprocess

import pytest

from tests.capitol_site.conftest import (
    FIXTURES, HERE, NOW_ISO, REPO_ROOT, SITE, WORLDS, node_binary, requires_node,
)

pytestmark = requires_node

BROWSER_HARNESS = HERE / "browser_harness.js"

SCRIPT_ORDER = ["./js/rules.js", "./js/viewmodel.js", "./js/arenamap.js",
                "./js/render.js", "./js/boot.js"]


def _load(world: str) -> dict:
    proc = subprocess.run(
        [node_binary(), str(BROWSER_HARNESS), str(FIXTURES / world), NOW_ISO],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=120,
    )
    assert proc.returncode == 0, (
        "the site did not load as a browser loads it — this is the failure mode "
        f"that shows up as a blank page:\n{proc.stderr}"
    )
    return json.loads(proc.stdout)


@pytest.mark.parametrize("world", WORLDS)
def test_the_site_loads_as_classic_scripts_and_renders(world: str):
    result = _load(world)
    assert result["globals"] == [
        "CAPITOL_RULES", "CapitolVM", "CapitolMap", "CapitolRender", "CapitolBoot",
    ]
    assert result["deferred_to_dom_ready"] is True
    for page, markup in result["pages"].items():
        assert len(markup) > 800, f"{world}/{page} rendered almost nothing in the browser path"


def test_the_browser_path_and_the_module_path_render_identically(populated_render):
    """Two loaders, one page. If these ever diverge, the tests are describing a
    site the operator will never see."""
    browser = _load("populated")["pages"]
    for page, markup in populated_render["pages"].items():
        assert browser[page] == markup, page


def test_the_html_lists_the_scripts_in_the_order_the_globals_require():
    """rules → viewmodel → arenamap → render → boot. Any other order leaves a
    module reading an undefined global at parse time."""
    for path in sorted(SITE.glob("*.html")):
        source = path.read_text(encoding="utf-8")
        positions = [source.index(f'src="{src}"') for src in SCRIPT_ORDER]
        assert positions == sorted(positions), f"{path.name} loads its scripts out of order"


def test_the_page_shell_says_something_honest_without_javascript():
    """With JS off the page has read nothing at all — which is neither an empty
    season nor an all-clear, and must not be left looking like either."""
    for path in sorted(SITE.glob("*.html")):
        source = path.read_text(encoding="utf-8")
        assert "<noscript>" in source, path.name
        start = source.index("<noscript>")
        block = source[start:source.index("</noscript>")]
        assert "not an all-clear" in block
        assert "not an empty season" in block
