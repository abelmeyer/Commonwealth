"""The three-state contract is structural, not documented.

``Snapshot.__post_init__`` is where ``capitol/CONTRACT.md`` rules 3, 4 and 5
stop being conventions and become things a builder cannot get wrong by
accident. Each test below constructs the mistake a tired future author would
actually make and asserts the constructor refuses it.
"""
from __future__ import annotations

import json

import pytest

from capitol.export.envelope import (
    STATUS_EMPTY,
    STATUS_LIVE,
    STATUS_UNAVAILABLE,
    Snapshot,
    SnapshotContractError,
    dumps,
)

PROVENANCE = {
    "generated_at_utc": "2026-08-11T09:00:00Z",
    "git_sha": None,
    "git_dirty": None,
}


def _snapshot(**overrides):
    kwargs = dict(
        name="demo",
        status=STATUS_LIVE,
        source="a committed file: demo.md",
        data={"items": [1]},
    )
    for key, value in overrides.items():
        kwargs[key] = value
    return Snapshot(**kwargs)


def test_an_unavailable_snapshot_may_carry_no_measurement():
    """The whole point (CONTRACT rule 5): there is nowhere to put the zero."""
    with pytest.raises(SnapshotContractError, match="never invent a zero"):
        _snapshot(status=STATUS_UNAVAILABLE, note="no credentials", data={"global_n": 0})


def test_an_unavailable_snapshot_may_not_carry_a_populated_list_either():
    """A list of rows is a measurement even when no number appears beside it."""
    with pytest.raises(SnapshotContractError, match="measurements it did not"):
        _snapshot(
            status=STATUS_UNAVAILABLE, note="cannot read", data={"verdicts": [{"id": "x"}]}
        )


def test_an_unavailable_snapshot_may_not_claim_a_boolean():
    """``gate_tripped: false`` is a claim about the world, not an absence."""
    with pytest.raises(SnapshotContractError, match="measurements it did not"):
        _snapshot(status=STATUS_UNAVAILABLE, note="cannot read", data={"gate_tripped": False})


def test_an_unavailable_snapshot_may_still_name_where_the_truth_lives():
    """A constant string is not a measurement: saying "MLflow is the counter of
    record" is honest even when the mirror cannot be read."""
    snapshot = _snapshot(
        status=STATUS_UNAVAILABLE,
        note="no credentials",
        data={"by_scope": [], "counter_of_record": "MLflow"},
    )
    assert snapshot.to_object(PROVENANCE)["data"]["counter_of_record"] == "MLflow"


def test_every_non_live_snapshot_must_explain_itself():
    with pytest.raises(SnapshotContractError, match="requires a note"):
        _snapshot(status=STATUS_UNAVAILABLE, data={}, note=None)
    with pytest.raises(SnapshotContractError, match="requires a note"):
        _snapshot(status=STATUS_EMPTY, data={"items": []}, note=None)


def test_a_blank_note_is_not_a_note():
    """Whitespace would satisfy a naive ``if note:`` check and say nothing."""
    with pytest.raises(SnapshotContractError, match="requires a note"):
        _snapshot(status=STATUS_UNAVAILABLE, data={}, note="   ")


def test_data_is_never_omitted():
    """CONTRACT rule 4: a missing source is never a missing file, and never a
    missing data block — the site must not have to guess whether a fetch
    failed."""
    with pytest.raises(SnapshotContractError, match="every file carries a data block"):
        _snapshot(data=None)


def test_unknown_status_is_rejected():
    with pytest.raises(SnapshotContractError, match="not one of"):
        _snapshot(status="partial", note="halfway")


def test_a_source_may_not_name_an_absolute_home_directory():
    with pytest.raises(SnapshotContractError, match="absolute home"):
        _snapshot(source="/Users/someone/Commonwealth/tributes")


def test_row_count_is_none_when_we_could_not_look():
    """``meta.json`` omits ``rows`` for such a file; 0 would be
    indistinguishable from a source read and found genuinely empty."""
    unavailable = _snapshot(
        status=STATUS_UNAVAILABLE, note="nope", data={"items": []}, rows_key="items"
    )
    assert unavailable.row_count is None
    empty = _snapshot(
        status=STATUS_EMPTY, note="nothing yet", data={"items": []}, rows_key="items"
    )
    assert empty.row_count == 0, "we looked and counted zero — that is a measurement"
    assert _snapshot(data={"items": [1, 2, 3]}, rows_key="items").row_count == 3


def test_serialization_is_sorted_and_newline_terminated():
    text = dumps({"b": 1, "a": {"d": 2, "c": 3}})
    assert text.endswith("\n")
    assert text.index('"a"') < text.index('"b"')
    assert text.index('"c"') < text.index('"d"')
    assert json.loads(text) == {"b": 1, "a": {"d": 2, "c": 3}}


def test_the_envelope_matches_the_contract():
    body = _snapshot(as_of="2026-08-09", note=None).to_object(PROVENANCE)
    assert set(body) == {"schema_version", "name", "provenance", "data"}
    assert body["schema_version"] == 1
    assert body["name"] == "demo"
    assert body["provenance"]["status"] == "live"
    assert body["provenance"]["as_of"] == "2026-08-09"
    assert "note" not in body["provenance"]


def test_status_and_note_live_inside_provenance_not_beside_it():
    """CONTRACT rule 2 puts them there; a site reading ``doc.status`` would find
    ``undefined`` and render every file as healthy."""
    body = _snapshot(status=STATUS_EMPTY, note="nothing yet", data={"items": []}).to_object(
        PROVENANCE
    )
    assert "status" not in body and "note" not in body
    assert body["provenance"]["note"] == "nothing yet"
