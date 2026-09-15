"""One truth: the Capitol and the Chronicle can never silently disagree.

``docs/visual-layer.md`` makes this a rule that holds forever ("snapshots come
from the same reshapers the other surfaces read; a drift-guard test asserts the
two surfaces can never silently disagree"). The Chronicle's contract is that
**nothing is ever dropped** — every tribute row produces exactly one entry
whether or not it has a verdict — and the Capitol's Tribute Cards and Arena Map
are only trustworthy if they obey the same one.

The comparison is against ``chronicle.records.build_entries``, not against the
now-deleted Mission Control (D-119): the Chronicle is the surface that outlives
this track, so it is the one worth being pinned to.
"""
from __future__ import annotations

import json

from chronicle.records import build_entries

from capitol.export.arena_map import build_arena_map
from capitol.export.envelope import STATUS_LIVE, Snapshot
from capitol.export.envelope import declared_collection


def _tribute_rows(document):
    """The exporter's cards, in the row shape ``chronicle`` consumes."""
    return [
        {
            "id": card["id"],
            "name": card["name"],
            "district": card["district"],
            "family": card["family"],
            "status": card["status"],
            "mechanism": card["mechanism"],
            "trials_at_entry": card["trials_at_entry"],
        }
        for card in document["data"]["tributes"]
    ]


def test_tribute_counts_match_the_chronicle(real_export):
    document = json.loads((real_export.out_dir / "tributes.json").read_text(encoding="utf-8"))
    rows = _tribute_rows(document)
    entries = build_entries(rows)

    assert len(entries) == len(rows)
    assert {entry.tribute.id for entry in entries} == {
        card["id"] for card in document["data"]["tributes"]
    }


def test_the_exporter_drops_nothing_the_filesystem_holds(real_export, repo_root):
    """The denominator is the directory listing, not the snapshot's own count.

    Comparing the snapshot to itself would pass even if the reader skipped half
    the manifests.
    """
    document = json.loads((real_export.out_dir / "tributes.json").read_text(encoding="utf-8"))
    on_disk = sorted(
        p.relative_to(repo_root).as_posix() for p in (repo_root / "tributes").rglob("T-*.md")
    )
    in_snapshot = sorted(card["manifest_path"] for card in document["data"]["tributes"])
    assert in_snapshot == on_disk


def test_the_arena_map_never_shows_more_dots_than_there_are_records():
    """The map is derived, so a bug there could invent a constellation. Every
    filled dot must trace to a record in the snapshot it was built from."""
    tributes = Snapshot(
        name="tributes",
        status=STATUS_LIVE,
        source="tests",
        data={
            "tributes": [
                {"id": "T-1", "name": "a", "status": "draft", "created": None},
                {"id": "T-2", "name": "b", "status": "draft", "created": None},
            ]
        },
    )
    data = build_arena_map({"tributes": tributes}, "2026-08-11T09:00:00Z").data
    arena = [zone for zone in data["zones"] if zone["id"] == "arena"][0]
    filled = [dot for dot in arena["dots"] if dot["kind"] in ("filled", "accent")]
    assert len(filled) == len(tributes.data["tributes"])


def test_meta_matches_the_files_actually_on_disk(real_export):
    """The index is the site's map of the directory; a stale entry there would
    let a page believe a file is live when it is not."""
    meta = json.loads((real_export.out_dir / "meta.json").read_text(encoding="utf-8"))
    on_disk = {}
    for path in real_export.out_dir.glob("*.json"):
        on_disk[path.stem] = json.loads(path.read_text(encoding="utf-8"))["provenance"]["status"]
    indexed = {entry["name"]: entry["status"] for entry in meta["data"]["files"]}
    assert indexed == on_disk


def test_meta_row_counts_match_the_files_they_describe(real_export):
    """A ``rows`` count that drifted from its file would be a number with no
    record behind it — the exact thing every other guard here forbids.

    Counted against the collection each snapshot DECLARES (``rows_key``), not
    against "the first list in the file": the serialized key order is
    alphabetical, so an inferred count would silently start describing a
    different collection the day a builder added a key.
    """
    meta = json.loads((real_export.out_dir / "meta.json").read_text(encoding="utf-8"))
    entries = {entry["name"]: entry for entry in meta["data"]["files"]}
    for snapshot in real_export.snapshots:
        if snapshot.name == "meta":
            continue
        if snapshot.status == "unavailable":
            assert "rows" not in entries[snapshot.name]
            continue
        assert snapshot.rows_key, f"{snapshot.name} is live but declares no counted collection"
        document = json.loads(
            (real_export.out_dir / snapshot.filename).read_text(encoding="utf-8")
        )
        assert entries[snapshot.name]["rows"] == len(declared_collection(document["data"], snapshot.rows_key))
