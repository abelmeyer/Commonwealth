"""``flows.artifacts``: the append-only, dated record every loop writes.

The claims under test are the ones the rest of the package leans on:
a written artifact carries the ``capitol/CONTRACT.md`` v1 envelope, an
existing artifact can never be overwritten by a later run, ``empty`` and
``unavailable`` are never collapsed into each other or into ``live``, and an
artifact name cannot escape the artifact root.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pandas as pd
import pytest

from flows.artifacts import (
    STATUSES,
    ArtifactError,
    ArtifactStore,
    iso_utc,
    omit_none,
    persist_or_alert,
)
from tests.flows.fakes import FIXED_NOW, FakeAlerter

SOURCE = "tests"


def _store(tmp_path) -> ArtifactStore:
    return ArtifactStore(tmp_path / "flows")


# -- envelope ----------------------------------------------------------------


def test_written_artifact_carries_the_capitol_v1_envelope(tmp_path):
    store = _store(tmp_path)
    written = store.record(
        "morning_report", {"date": "2026-08-07"}, ran_at=FIXED_NOW, status="live", source=SOURCE
    )

    envelope = json.loads(written.path.read_text(encoding="utf-8"))
    assert envelope["schema_version"] == 1
    assert envelope["name"] == "morning_report"
    assert envelope["data"] == {"date": "2026-08-07"}
    assert envelope["provenance"]["status"] == "live"
    assert envelope["provenance"]["source"] == SOURCE
    assert envelope["provenance"]["generated_at_utc"] == "2026-08-07T04:00:00Z"


def test_file_is_sorted_indented_utf8_and_newline_terminated(tmp_path):
    store = _store(tmp_path)
    written = store.record(
        "morning_report",
        {"zulu": 1, "alpha": 2, "note": "SPEC §12"},
        ran_at=FIXED_NOW,
        status="live",
        source=SOURCE,
    )

    body = written.path.read_text(encoding="utf-8")
    assert body.endswith("\n")
    assert "\n  " in body  # indent=2
    assert body.index('"alpha"') < body.index('"zulu"')  # sort_keys
    assert "§" in body


def test_the_path_is_dated_and_sorts_chronologically(tmp_path):
    store = _store(tmp_path)
    first = store.record("r", {}, ran_at="2026-08-07T04:00:00Z", status="live", source=SOURCE)
    second = store.record("r", {}, ran_at="2026-08-08T04:00:00Z", status="live", source=SOURCE)

    assert first.path.name == "2026-08-07T040000Z.json"
    assert first.path.parent == tmp_path / "flows" / "r"
    assert store.paths("r") == (first.path, second.path)
    assert store.latest("r").path == second.path


# -- append-only -------------------------------------------------------------


def test_a_second_run_at_the_same_instant_never_overwrites_the_first(tmp_path):
    store = _store(tmp_path)
    first = store.record("r", {"run": 1}, ran_at=FIXED_NOW, status="live", source=SOURCE)
    second = store.record("r", {"run": 2}, ran_at=FIXED_NOW, status="live", source=SOURCE)

    assert first.path != second.path
    assert json.loads(first.path.read_text())["data"] == {"run": 1}
    assert json.loads(second.path.read_text())["data"] == {"run": 2}
    assert len(store.paths("r")) == 2


def test_the_store_has_no_code_path_that_opens_an_existing_file_for_writing():
    """The append-only property is structural, not a convention. Every
    ``open`` in this module must use exclusive-create mode, and no write mode
    ("w"/"a"/"r+") may appear anywhere in it.
    """
    source = Path("flows/artifacts.py").read_text()
    tree = ast.parse(source)
    modes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "open":
            assert len(node.args) >= 2, "open() without an explicit mode"
            modes.append(ast.literal_eval(node.args[1]))
    assert modes, "expected at least one open() call in flows/artifacts.py"
    assert all(mode == "x" for mode in modes), modes
    for forbidden in ('"w"', "'w'", '"a"', "'a'", '"r+"', "'r+'"):
        assert forbidden not in source


# -- the honesty rule --------------------------------------------------------


def test_a_non_live_status_requires_a_note(tmp_path):
    store = _store(tmp_path)
    for status in ("empty", "unavailable"):
        with pytest.raises(ArtifactError, match="note"):
            store.record("r", {}, ran_at=FIXED_NOW, status=status, source=SOURCE)
        with pytest.raises(ArtifactError, match="note"):
            store.record("r", {}, ran_at=FIXED_NOW, status=status, source=SOURCE, note="   ")


def test_empty_and_unavailable_are_distinct_statuses(tmp_path):
    store = _store(tmp_path)
    empty = store.record(
        "r", {}, ran_at=FIXED_NOW, status="empty", source=SOURCE, note="nothing recorded yet"
    )
    unavailable = store.record(
        "r", {}, ran_at=FIXED_NOW, status="unavailable", source=SOURCE, note="could not read"
    )

    assert empty.status == "empty"
    assert unavailable.status == "unavailable"
    assert set(STATUSES) == {"live", "empty", "unavailable"}


def test_an_unknown_status_is_refused(tmp_path):
    with pytest.raises(ArtifactError, match="status"):
        _store(tmp_path).record("r", {}, ran_at=FIXED_NOW, status="ok", source=SOURCE)


# -- the store cannot be talked out of its own root --------------------------


@pytest.mark.parametrize(
    "name",
    ["../../config/risk", "risk.yaml", "a/b", "/etc/passwd", "Morning", "", "_x", "morning-report"],
)
def test_an_artifact_name_can_never_traverse_out_of_the_root(tmp_path, name):
    with pytest.raises(ArtifactError, match="artifact name"):
        _store(tmp_path).record(name, {}, ran_at=FIXED_NOW, status="live", source=SOURCE)


def test_non_serialisable_data_is_refused_loudly_not_stringified(tmp_path):
    with pytest.raises(ArtifactError, match="JSON-serialisable"):
        _store(tmp_path).record(
            "r", {"clock": object()}, ran_at=FIXED_NOW, status="live", source=SOURCE
        )


def test_nothing_is_created_on_construction(tmp_path):
    """D-112 applied here: a deployment definition builds one of these."""
    root = tmp_path / "flows"
    ArtifactStore(root)
    assert not root.exists()


# -- helpers ------------------------------------------------------------------


def test_iso_utc_normalises_pandas_datetime_and_string_alike():
    assert iso_utc(pd.Timestamp("2026-08-07T04:00:00Z")) == "2026-08-07T04:00:00Z"
    assert iso_utc("2026-08-07T04:00:00Z") == "2026-08-07T04:00:00Z"
    assert iso_utc(pd.Timestamp("2026-08-07T04:00:00Z").to_pydatetime()) == "2026-08-07T04:00:00Z"


def test_omit_none_drops_the_key_rather_than_writing_null():
    assert omit_none({"a": 1, "b": None, "c": 0.0}) == {"a": 1, "c": 0.0}


def test_persist_or_alert_returns_the_path_on_success(tmp_path):
    alerter = FakeAlerter()
    path, error = persist_or_alert(
        _store(tmp_path),
        alerter,
        "r",
        {"x": 1},
        ran_at=FIXED_NOW,
        status="live",
        source=SOURCE,
        what="The thing",
    )
    assert error is None
    assert path.endswith(".json")
    assert alerter.sent == []


def test_persist_or_alert_alerts_and_reports_a_failure_without_raising(tmp_path):
    class _Broken:
        def record(self, *a, **k):
            raise OSError("disk full")

    alerter = FakeAlerter()
    path, error = persist_or_alert(
        _Broken(),
        alerter,
        "r",
        {},
        ran_at=FIXED_NOW,
        status="live",
        source=SOURCE,
        what="The thing",
    )

    assert path is None
    assert "disk full" in error
    assert len(alerter.sent) == 1
    assert alerter.sent[0]["title"] == "The thing NOT recorded"
    assert alerter.sent[0]["severity"] == "error"
