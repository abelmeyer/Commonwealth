"""Shared machinery for the Capitol site suite.

Two kinds of test live here:

* **pure Python** — the mirror tests (``mirror.py``), the static-hygiene scan,
  the fixture-contract checks. These NEVER skip; they are the floor.
* **node-driven** — ``rendered()`` runs the real shipped JavaScript over a
  fixture world and hands back the view-models and the fully rendered page
  HTML. These skip only if no ``node`` binary exists at all. GitHub's
  ``ubuntu-latest`` image ships Node, so they run in CI; if you are running
  somewhere without it, the skip reason says exactly what was lost.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
SITE = REPO_ROOT / "capitol" / "site"
FIXTURES = HERE / "fixtures"
HARNESS = HERE / "harness.js"

WORLDS = ("empty", "unavailable", "populated")

#: The instant the harness pretends it is. Chosen so the populated world's
#: snapshot (2026-08-11T00:20:00Z) is ~6h old — comfortably FRESH — while the
#: freshness-band tests move the clock themselves.
NOW_ISO = "2026-08-11T06:00:00Z"

SNAPSHOT_NAMES = (
    "meta", "arena_map", "cornucopia", "recorder", "tributes", "verdicts",
    "factors", "dsr", "calibration", "fillsim", "safeguards", "spend", "trials", "registry",
    "datasets", "alerts", "observatory",
)


def node_binary():
    return shutil.which("node")


requires_node = pytest.mark.skipif(
    node_binary() is None,
    reason=(
        "no `node` binary on PATH, so the tests that execute the SHIPPED site "
        "JavaScript cannot run. What is lost: the rendered-HTML assertions "
        "(honest-empty completeness, empty-vs-unavailable distinctness, no "
        "fabricated numbers, HTML escaping) and the JS/Python parity check. "
        "The pure-Python mirror tests still cover the same semantic rules."
    ),
)


def load_world(world: str) -> dict:
    """Parse a fixture world's snapshot files as the browser would."""
    out = {}
    for name in SNAPSHOT_NAMES:
        path = FIXTURES / world / f"{name}.json"
        out[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    return out


_cache: dict = {}


def render_world(world: str, now_iso: str = NOW_ISO) -> dict:
    """Run the real site JS over a fixture world; returns view-models + HTML."""
    key = (world, now_iso)
    if key in _cache:
        return _cache[key]
    node = node_binary()
    if node is None:
        pytest.skip("node is not available")
    proc = subprocess.run(
        [node, str(HARNESS), str(FIXTURES / world), now_iso],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        env={**os.environ, "NODE_OPTIONS": ""},
        timeout=120,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"the site JavaScript failed to run over the '{world}' world:\n{proc.stderr}"
        )
    result = json.loads(proc.stdout)
    _cache[key] = result
    return result


class _ClassText(HTMLParser):
    """Collect the text content of every element carrying a given class."""

    def __init__(self, wanted: str):
        super().__init__(convert_charrefs=True)
        self.wanted = wanted
        self.found: list[str] = []
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        classes = ""
        for name, value in attrs:
            if name == "class" and value:
                classes = value
        if self._depth:
            self._depth += 1
        elif self.wanted in classes.split():
            self._depth = 1
            self.found.append("")

    def handle_endtag(self, tag):
        if self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._depth:
            self.found[-1] += data


def text_of_class(html: str, css_class: str) -> list:
    """Every rendered element with this class, as plain text."""
    parser = _ClassText(css_class)
    parser.feed(html)
    return [t.strip() for t in parser.found]


class _Attrs(HTMLParser):
    def __init__(self, tag: str, attr: str):
        super().__init__()
        self.tag = tag
        self.attr = attr
        self.values: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != self.tag:
            return
        for name, value in attrs:
            if name == self.attr and value is not None:
                self.values.append(value)


def attrs_of(html: str, tag: str, attr: str) -> list:
    parser = _Attrs(tag, attr)
    parser.feed(html)
    return parser.values


@pytest.fixture(scope="session", params=WORLDS)
def world(request):
    return request.param


@pytest.fixture(scope="session")
def empty_render():
    return render_world("empty")


@pytest.fixture(scope="session")
def unavailable_render():
    return render_world("unavailable")


@pytest.fixture(scope="session")
def populated_render():
    return render_world("populated")
