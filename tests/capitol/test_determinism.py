"""Two exports over identical inputs differ in exactly one field.

This is the test that proves the exporter has no hidden state: no wall-clock
arithmetic, no dict-ordering leakage, no set iteration reaching the output, no
absolute path baked in. If it passes, a reviewer can diff two snapshot
directories and every remaining difference is a real change in the repo — which
is what makes the snapshot directory reviewable "like data" at write-up time.

``provenance.generated_at_utc`` is the one permitted difference, and the test
asserts it actually differs rather than assuming it: a frozen clock would make
this test vacuous.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from capitol.export.envelope import dumps
from capitol.export.runner import export_all
from capitol.export.snapshots import ExportContext

FIRST = datetime(2026, 8, 11, 9, 0, 0, tzinfo=timezone.utc)
SECOND = datetime(2026, 8, 11, 9, 0, 1, tzinfo=timezone.utc)


def _export(repo_root, out_dir, now, calibration_loader=None):
    context = ExportContext(
        repo_root=repo_root, offline=True, calibration_loader=calibration_loader
    )
    return export_all(repo_root, out_dir, context=context, now=now)


def _strip_time(path):
    document = json.loads(path.read_text(encoding="utf-8"))
    document["provenance"]["generated_at_utc"] = "<stamped>"
    return dumps(document)


def test_two_exports_of_the_real_repo_are_byte_identical_apart_from_the_stamp(
    tmp_path, repo_root, calibration_loader
):
    first = _export(repo_root, tmp_path / "a", FIRST, calibration_loader)
    second = _export(repo_root, tmp_path / "b", SECOND, calibration_loader)

    assert first.generated_at_utc != second.generated_at_utc, (
        "the clock did not move, so this test would pass even for a nondeterministic exporter"
    )
    for left, right in zip(first.paths, second.paths):
        assert left.name == right.name
        assert _strip_time(left) == _strip_time(right), f"{left.name} is not byte-stable"


def test_the_only_raw_byte_difference_is_the_timestamp_line(tmp_path, repo_root, calibration_loader):
    """Stated at the level a reviewer would actually check: run ``diff`` over
    the two directories and count the differing lines."""
    first = _export(repo_root, tmp_path / "a", FIRST, calibration_loader)
    second = _export(repo_root, tmp_path / "b", SECOND, calibration_loader)

    for left, right in zip(first.paths, second.paths):
        left_lines = left.read_text(encoding="utf-8").splitlines()
        right_lines = right.read_text(encoding="utf-8").splitlines()
        assert len(left_lines) == len(right_lines), f"{left.name} changed shape between runs"
        differing = [
            (a, b) for a, b in zip(left_lines, right_lines) if a != b
        ]
        assert len(differing) == 1, f"{left.name}: {len(differing)} differing lines, expected 1"
        assert "generated_at_utc" in differing[0][0]


def test_json_serialization_is_key_order_independent():
    """Two dicts built in different insertion orders must serialize identically
    — otherwise the determinism above would depend on Python's dict ordering
    happening to be stable across builder rewrites."""
    left = {"b": [1, 2], "a": {"y": 1, "x": 2}}
    right = {"a": {"x": 2, "y": 1}, "b": [1, 2]}
    assert dumps(left) == dumps(right)


def test_empty_world_exports_are_deterministic_too(tmp_path, empty_world):
    first = _export(empty_world, tmp_path / "a", FIRST)
    second = _export(empty_world, tmp_path / "b", SECOND)
    for left, right in zip(first.paths, second.paths):
        assert _strip_time(left) == _strip_time(right), f"{left.name} is not byte-stable"
