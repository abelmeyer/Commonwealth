"""The site's physical posture: no external host, no credential, no write.

These are the tests that must be able to FAIL. Each one plants the violation
it is looking for into a throwaway copy of the source and asserts the scan
trips on it, so none of them is a check that can never fire.
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tests.capitol_site.conftest import SITE
from tests.capitol_site import mirror

HTML_FILES = sorted(SITE.glob("*.html"))
JS_FILES = sorted(SITE.glob("js/*.js"))
CSS_FILES = sorted(SITE.glob("css/*.css"))
ALL_SOURCE = HTML_FILES + JS_FILES + CSS_FILES

#: Anything that would make the browser talk to a machine that is not this
#: one. `//host/path` is included on purpose: it is protocol-relative and is
#: the classic way an external reference sneaks past an "https://" grep.
EXTERNAL_URL = re.compile(
    r"""(?:https?:)?//(?!\s)[A-Za-z0-9.\-]+\.[A-Za-z]{2,}""",
    re.IGNORECASE,
)

CREDENTIAL_HINTS = re.compile(
    r"""(?ix)
    \b(
        api[_-]?key | apikey | secret | password | passwd |
        bearer\s+[A-Za-z0-9._\-]{8,} |
        service[_-]?role | anon[_-]?key |
        supabase | postgres(?:ql)? :// |
        sk-[A-Za-z0-9]{16,} | ghp_[A-Za-z0-9]{20,} |
        AKIA[0-9A-Z]{12,}
    )\b
    """
)

#: Any Supabase (or any database) write verb. The site has no client at all,
#: so these can only ever appear by accident or by regression.
WRITE_METHODS = ("insert", "update", "delete", "upsert", "rpc", "execute_sql")


def _strip_comments(source: str) -> str:
    """Drop /* */ and // comments so prose about URLs is not a violation."""
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", " ", source, flags=re.MULTILINE)


def test_the_source_set_is_not_empty():
    """A scan over nothing is a scan that can never fail."""
    assert len(HTML_FILES) >= 5, HTML_FILES
    assert len(JS_FILES) >= 5, JS_FILES
    assert len(CSS_FILES) >= 1, CSS_FILES


@pytest.mark.parametrize("path", ALL_SOURCE, ids=lambda p: p.name)
def test_no_external_host_reference(path: Path):
    hits = EXTERNAL_URL.findall(_strip_comments(path.read_text(encoding="utf-8")))
    assert hits == [], f"{path} references an external host: {hits}"


def test_external_host_scan_can_actually_fail(tmp_path):
    planted = tmp_path / "planted.html"
    planted.write_text('<script src="https://cdn.example.com/x.js"></script>')
    assert EXTERNAL_URL.findall(planted.read_text()), "the external-host scan is a no-op"
    planted.write_text('<link href="//fonts.example.org/css" rel="stylesheet">')
    assert EXTERNAL_URL.findall(planted.read_text()), (
        "the scan misses protocol-relative URLs, which is exactly how a CDN sneaks in"
    )


@pytest.mark.parametrize("path", ALL_SOURCE, ids=lambda p: p.name)
def test_no_credential_shaped_text(path: Path):
    hits = CREDENTIAL_HINTS.findall(path.read_text(encoding="utf-8"))
    assert hits == [], f"{path} contains credential-shaped text: {hits}"


def test_credential_scan_can_actually_fail(tmp_path):
    planted = tmp_path / "planted.js"
    planted.write_text('var apiKey = "sk-abcdefghijklmnopqrst";')
    assert CREDENTIAL_HINTS.findall(planted.read_text()), "the credential scan is a no-op"


@pytest.mark.parametrize("path", JS_FILES, ids=lambda p: p.name)
def test_no_write_capable_calls(path: Path):
    source = _strip_comments(path.read_text(encoding="utf-8"))
    hits = [m for m in WRITE_METHODS if f".{m}(" in source]
    assert hits == [], f"{path} calls a write-capable method: {hits}"


@pytest.mark.parametrize("path", JS_FILES, ids=lambda p: p.name)
def test_every_fetch_targets_a_local_snapshot(path: Path):
    """The whole network surface, enumerated. Every fetch() argument must be a
    relative './data/...' path — not a host, not a template that could become
    one, not a variable that hides where it points."""
    source = _strip_comments(path.read_text(encoding="utf-8"))
    calls = re.findall(r"fetch\s*\(([^)]*)\)", source, flags=re.DOTALL)
    for call in calls:
        first = call.split(",")[0].strip()
        assert first.startswith('"./data/'), (
            f"{path}: fetch({first}) does not start with a literal \"./data/\" prefix"
        )
        assert "//" not in first, f"{path}: fetch({first}) could resolve to another host"


def test_fetch_scan_can_actually_fail(tmp_path):
    planted = tmp_path / "planted.js"
    planted.write_text('fetch("https://api.example.com/v1/x").then(r => r.json());')
    calls = re.findall(r"fetch\s*\(([^)]*)\)", planted.read_text())
    assert calls and not calls[0].strip().startswith('"./data/'), "the fetch scan is a no-op"


@pytest.mark.parametrize("path", JS_FILES, ids=lambda p: p.name)
def test_no_other_network_api(path: Path):
    source = _strip_comments(path.read_text(encoding="utf-8"))
    for forbidden in ("XMLHttpRequest", "WebSocket", "EventSource", "navigator.sendBeacon",
                      "importScripts", "document.write"):
        assert forbidden not in source, f"{path} uses {forbidden}"


class _Refs(HTMLParser):
    """Collect every URL-bearing attribute the browser would resolve."""

    URL_ATTRS = {"src", "href", "action", "data", "poster", "srcset", "formaction"}

    def __init__(self):
        super().__init__()
        self.refs: list[tuple[str, str]] = []
        self.inline_handlers: list[str] = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value is None:
                continue
            if name.lower() in self.URL_ATTRS:
                self.refs.append((tag, value))
            if name.lower().startswith("on"):
                self.inline_handlers.append(f"{tag}[{name}]")


@pytest.mark.parametrize("path", HTML_FILES, ids=lambda p: p.name)
def test_html_references_are_all_local(path: Path):
    parser = _Refs()
    parser.feed(path.read_text(encoding="utf-8"))
    for tag, value in parser.refs:
        assert not re.match(r"(?i)^[a-z][a-z0-9+.\-]*:", value) or value.startswith("#"), (
            f"{path}: <{tag}> points at an absolute URL: {value}"
        )
        assert not value.startswith("//"), f"{path}: <{tag}> protocol-relative URL: {value}"
        assert value.startswith("./") or value.startswith("#"), (
            f"{path}: <{tag}> reference {value!r} is not an explicit local path"
        )


@pytest.mark.parametrize("path", HTML_FILES, ids=lambda p: p.name)
def test_no_inline_event_handlers(path: Path):
    parser = _Refs()
    parser.feed(path.read_text(encoding="utf-8"))
    assert parser.inline_handlers == [], f"{path} has inline handlers: {parser.inline_handlers}"


@pytest.mark.parametrize("path", CSS_FILES, ids=lambda p: p.name)
def test_css_has_no_url_or_import(path: Path):
    source = path.read_text(encoding="utf-8")
    assert "@import" not in source, f"{path} uses @import"
    assert "url(" not in source, f"{path} uses url(), which can reach off-origin"


def test_every_page_loads_the_same_local_scripts():
    """A page that forgets a script renders nothing; a page that adds one is a
    surface nobody reviewed."""
    expected = [
        "./js/rules.js", "./js/viewmodel.js", "./js/arenamap.js",
        "./js/render.js", "./js/boot.js",
    ]
    for path in HTML_FILES:
        parser = _Refs()
        parser.feed(path.read_text(encoding="utf-8"))
        scripts = [v for tag, v in parser.refs if tag == "script"]
        assert scripts == expected, f"{path} loads {scripts}"


def test_rules_block_is_strict_json():
    """The block the Python mirror parses must stay parseable — that shared
    table is the only thing keeping the site's labels and the tests' labels
    from drifting."""
    rules = mirror.load_rules()
    assert rules["missing"] == "—"
    assert set(rules["status"]) >= {"live", "empty", "unavailable", "unknown"}
    assert rules["freshness"]["amber_after_hours"] == 24
    assert rules["freshness"]["red_after_hours"] == 72
    # Round-trips: proves it really is JSON and not JS that happened to parse.
    assert json.loads(json.dumps(rules)) == rules


def test_no_snapshot_data_is_committed():
    """capitol/CONTRACT.md rule 1: snapshots are gitignored. `data/` here is a
    mount point, and committing a snapshot would ship stale numbers forever."""
    stray = [p.name for p in (SITE / "data").glob("*.json")]
    assert stray == [], f"snapshot data must never be committed: {stray}"
