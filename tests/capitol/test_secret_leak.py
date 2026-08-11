"""Nothing in ``data/capitol/`` may be a secret, a host, or a home directory.

The snapshot directory is not a private cache. It is the payload of a static
site that ships to GitHub Pages the day the repo goes public
(``docs/visual-layer.md``), so it must be reviewable like data — and the
review has to be mechanical, because the scrub pass at write-up time is exactly
the moment nobody has attention to spare.

Patterns, and why each one:

* ``SUPABASE_.*KEY`` / ``sk-`` / ``eyJ`` — a service key, an LLM API key, a JWT.
  The exporter never puts credentials in a file, but it does copy exception
  text and report prose, and either could carry one.
* ``/Users/`` and ``/home/`` — the operator's absolute paths. Harmless-looking,
  and they name the machine's user in a public artifact.
* a dotted quad — a VPS address. The project runs a recorder on one (D-046) and
  its address is in the operator's notes, not in a published page.
"""
from __future__ import annotations

import re
from pathlib import Path

PATTERNS = (
    ("supabase key", re.compile(r"SUPABASE_[A-Z_]*KEY", re.IGNORECASE)),
    ("api key", re.compile(r"\bsk-[A-Za-z0-9]")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{4,}")),
    ("home path", re.compile(r"/Users/|/home/")),
    ("ip address", re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")),
)


def _scan(text: str) -> "list[str]":
    hits = []
    for label, pattern in PATTERNS:
        match = pattern.search(text)
        if match:
            hits.append(f"{label}: {match.group(0)!r}")
    return hits


def test_the_scanner_catches_what_it_claims_to():
    """A leak test that cannot fire is decoration. Each pattern is proven
    against a sample of the thing it is supposed to catch."""
    assert _scan('{"env": "SUPABASE_SERVICE_KEY"}')
    assert _scan('{"key": "sk-ant-api03-XXXX"}')
    assert _scan('{"token": "eyJhbGciOiJIUzI1NiJ9"}')
    assert _scan('{"path": "/Users/operator/Commonwealth"}')
    assert _scan('{"path": "/home/operator/Commonwealth"}')
    assert _scan('{"host": "203.0.113.7"}')
    assert _scan('{"version": "1.0.0"}') == [], "a semver is not an IP address"


def test_real_export_leaks_nothing(real_export):
    for path in real_export.paths:
        hits = _scan(path.read_text(encoding="utf-8"))
        assert hits == [], f"{path.name} leaks {hits}"


def test_empty_world_export_leaks_nothing(empty_export):
    """The empty world is where leaks are most likely: every note is built from
    a path that failed to resolve."""
    for path in empty_export.paths:
        hits = _scan(path.read_text(encoding="utf-8"))
        assert hits == [], f"{path.name} leaks {hits}"


def test_no_snapshot_records_an_absolute_path(real_export, empty_export):
    """``provenance.source`` names where a number came from, so it is the field
    most likely to grow a real filesystem path by accident."""
    for export in (real_export, empty_export):
        for snapshot in export.snapshots:
            assert not snapshot.source.startswith("/"), snapshot.filename
            assert _scan(snapshot.source) == [], f"{snapshot.filename}: {snapshot.source}"
            if snapshot.note:
                assert _scan(snapshot.note) == [], f"{snapshot.filename}: {snapshot.note}"


def test_a_supabase_failure_note_never_echoes_the_project_url():
    """A client-construction error can quote the URL it was handed. The
    exporter records the exception TYPE and nothing else, so a misconfigured
    ``.env`` cannot publish the project endpoint."""
    from capitol.export.config import CapitolConfig
    from capitol.export.local_sources import SourceUnavailable
    from capitol.export.snapshots import ExportContext

    config = CapitolConfig(
        SUPABASE_URL="https://supersecretproject.supabase.co",
        SUPABASE_SERVICE_KEY="eyJhbGciOiJIUzI1NiJ9.leaked",
    )

    def exploding_factory(cfg):
        raise RuntimeError(f"could not connect to {cfg.supabase_url} with key {cfg.supabase_service_key}")

    ctx = ExportContext(
        repo_root=Path("."), config=config, client_factory=exploding_factory
    )
    try:
        ctx.open_reader()
    except SourceUnavailable as exc:
        message = str(exc)
    else:  # pragma: no cover - the factory always raises
        raise AssertionError("the exploding factory did not explode")

    assert _scan(message) == [], f"the failure note leaks: {_scan(message)}"
    assert "supersecretproject" not in message
    assert "RuntimeError" in message
