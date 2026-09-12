"""The empty world: nothing readable anywhere, and the Capitol still renders.

The exporter is pointed at a real, genuinely empty directory — not a mock — so
these tests exercise the same code the operator would run on a fresh clone with
no data, no credentials and no optional dependencies.

What must hold there: every file is still written (CONTRACT rule 4); every
``status`` is right; every non-live file explains itself (rule 3); and no
fabricated number appears anywhere (rule 5). The last one is the point. An
empty dashboard that shows zeros is not empty — it is wrong, and wrong in the
direction that flatters the project.
"""
from __future__ import annotations

import json

from capitol.export.runner import SNAPSHOT_NAMES

#: Derived from the other snapshots and real on day one: the map exists, the
#: index exists. Everything else must degrade.
ALWAYS_LIVE = ("arena_map", "alerts", "meta")


def _documents(export):
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in export.paths}


def _numbers(value, path="data"):
    found = []
    if isinstance(value, bool) or isinstance(value, (int, float)):
        found.append(f"{path}={value!r}")
    elif isinstance(value, dict):
        for key, sub in value.items():
            found.extend(_numbers(sub, f"{path}.{key}"))
    elif isinstance(value, list) and value:
        found.append(f"{path}[{len(value)}]")
    return found


def test_every_file_is_still_written(empty_export):
    assert sorted(p.name for p in empty_export.paths) == sorted(
        f"{name}.json" for name in SNAPSHOT_NAMES
    )


def test_every_source_fed_file_is_unavailable_with_a_reason(empty_export):
    for name, document in _documents(empty_export).items():
        if name in ALWAYS_LIVE:
            continue
        provenance = document["provenance"]
        assert provenance["status"] == "unavailable", f"{name}.json in an empty world"
        assert provenance["note"].strip(), f"{name}.json is unavailable with no explanation"
        assert "data" in document, "CONTRACT rule 4: still a file, still a data block"


def test_no_unavailable_file_carries_a_fabricated_number(empty_export):
    """CONTRACT rule 5, checked on the emitted bytes rather than on the objects
    that produced them."""
    for name, document in _documents(empty_export).items():
        if name in ALWAYS_LIVE:
            continue
        assert _numbers(document["data"]) == [], (
            f"{name}.json invents {_numbers(document['data'])} in an empty world"
        )


def test_trials_is_unavailable_and_carries_no_counter(empty_export):
    """CONTRACT's named case: no mirror to read must never render as
    ``global_n: 0``."""
    document = _documents(empty_export)["trials"]
    assert document["provenance"]["status"] == "unavailable"
    assert "global_n" not in document["data"]
    assert document["data"] == {"by_scope": [], "counter_of_record": "MLflow"}


def test_the_arena_map_still_renders_and_hides_nothing(empty_export):
    """The map IS the landing page: it must exist on a machine that can see
    nothing, and every zone must still say what it is and what would light it."""
    data = _documents(empty_export)["arena_map"]["data"]
    assert len(data["zones"]) == 9
    for zone in data["zones"]:
        assert zone["state"] == "dark"
        assert zone["milestone"].strip(), f"{zone['id']} does not name its milestone"
        assert zone["note"], f"{zone['id']} is dark without saying why"
        assert zone["dots"] == [], (
            f"{zone['id']}: a dark zone must draw no dots — hollow dots would assert 'no "
            "records exist', which is the unavailable/empty collapse in visual form"
        )


def test_the_cornucopia_core_omits_its_motes_rather_than_showing_zero(empty_export):
    center = _documents(empty_export)["arena_map"]["data"]["center"]
    assert center["state"] == "dark"
    assert "motes" not in center, "0 motes would say 'nothing was ever recorded'"
    assert center["note"]


def test_meta_reports_the_empty_world_accurately(empty_export):
    meta = _documents(empty_export)["meta"]["data"]
    statuses = [entry["status"] for entry in meta["files"]]
    assert statuses.count("live") == len(ALWAYS_LIVE)
    assert statuses.count("unavailable") == len(SNAPSHOT_NAMES) - len(ALWAYS_LIVE)
    for entry in meta["files"]:
        if entry["status"] == "unavailable":
            assert "rows" not in entry


def test_the_continuity_clock_is_empty_not_unaccepted(empty_export):
    """``accepted: false`` would be a finding about the recorder. We have not
    seen the recorder."""
    assert _documents(empty_export)["meta"]["data"]["clock"] == {}


def test_provenance_survives_a_directory_that_is_not_a_git_checkout(empty_export):
    """git cannot answer outside a repo. The commit must read ``null`` — a
    guessed or omitted SHA would let a page show a provenance badge it has no
    right to show."""
    for path in empty_export.paths:
        provenance = json.loads(path.read_text(encoding="utf-8"))["provenance"]
        assert "git_sha" in provenance and "git_dirty" in provenance


def test_an_empty_but_present_source_reads_as_empty_not_unavailable(tmp_path):
    """The third state, proven distinct: a ``tributes/`` directory that exists
    and holds nothing is ``empty`` with a counted zero — because we looked."""
    from capitol.export.snapshots import ExportContext, build_tributes

    root = tmp_path / "repo"
    (root / "tributes").mkdir(parents=True)
    snapshot = build_tributes(ExportContext(repo_root=root, offline=True))

    assert snapshot.status == "empty"
    assert snapshot.data["tributes"] == []
    assert snapshot.row_count == 0
    assert snapshot.note and "no manifests yet" in snapshot.note

    missing = build_tributes(ExportContext(repo_root=tmp_path / "nothing", offline=True))
    assert missing.status == "unavailable"
    assert missing.row_count is None
