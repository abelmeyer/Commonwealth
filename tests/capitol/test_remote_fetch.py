"""``--recorder-url`` — the laptop's Capitol adopts the recorder node's own truth (D-149).

Every fetch here goes through an injected fetcher; nothing opens a socket.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from capitol.export import remote
from capitol.export.__main__ import main
from capitol.export.runner import SNAPSHOT_NAMES, export_all
from capitol.export.snapshots import ExportContext

NOW = datetime(2026, 9, 12, 12, 0, 0, tzinfo=timezone.utc)
URL = "http://recorder.tail0000.ts.net/data"


def _droplet_documents():
    recorder = {
        "schema_version": 1,
        "name": "recorder",
        "provenance": {
            "generated_at_utc": "2026-09-12T11:50:00Z",
            "git_sha": "deadbeef",
            "git_dirty": False,
            "source": "ArcticDB store: data/arctic, newest row per feed",
            "status": "live",
            "as_of": "2026-09-12T11:50:00Z",
        },
        "data": {
            "as_of": "2026-09-12T11:50:00Z",
            "feeds": [
                {"venue": "kraken", "channel": "trades", "symbol": "BTC-USD", "expected": True,
                 "state": "live", "tolerance_seconds": 900.0,
                 "last_known_utc": "2026-09-12T11:49:58Z", "age_seconds": 2.0},
            ],
        },
    }
    cornucopia = {
        "schema_version": 1,
        "name": "cornucopia",
        "provenance": {
            "generated_at_utc": "2026-09-12T11:50:00Z",
            "git_sha": "deadbeef",
            "git_dirty": False,
            "source": "nightly QC reports: data/qc/*.md",
            "status": "empty",
            "note": "data/qc/ exists and holds no reports yet.",
        },
        "data": {"latest_report": {}, "recent_reports": [], "feeds": []},
    }
    return {"recorder": recorder, "cornucopia": cornucopia}


def _fetcher_for(documents, calls=None):
    def fetch(url, timeout):
        if calls is not None:
            calls.append(url)
        name = url.rsplit("/", 1)[-1].replace(".json", "")
        if name not in documents:
            raise OSError("404")
        return json.dumps(documents[name]).encode("utf-8")
    return fetch


def _export(root, out, **kwargs):
    ctx = ExportContext(repo_root=root, offline=True, now=NOW)
    return export_all(root, out, context=ctx, now=NOW, **kwargs)


def _read(result, name):
    return json.loads((result.out_dir / f"{name}.json").read_text(encoding="utf-8"))


def test_without_the_flag_no_fetch_happens(tmp_path):
    calls = []
    result = _export(tmp_path / "w", tmp_path / "out", fetcher=_fetcher_for({}, calls))
    assert calls == []
    assert result.remote_note is None
    assert _read(result, "recorder")["provenance"]["status"] == "unavailable"


def test_the_recorder_nodes_files_are_adopted_and_restamped(tmp_path):
    calls = []
    documents = _droplet_documents()
    result = _export(
        tmp_path / "w", tmp_path / "out", recorder_url=URL + "/", fetcher=_fetcher_for(documents, calls)
    )
    assert calls == [f"{URL}/recorder.json", f"{URL}/cornucopia.json"]
    assert result.remote_note.startswith("recorder node adopted")

    recorder = _read(result, "recorder")
    assert recorder["provenance"]["status"] == "live"
    assert recorder["data"] == documents["recorder"]["data"]
    # this export's stamp, the droplet's own as_of, a source that says where it came from
    assert recorder["provenance"]["generated_at_utc"] == result.generated_at_utc
    assert recorder["provenance"]["as_of"] == "2026-09-12T11:50:00Z"
    assert "recorder node" in recorder["provenance"]["source"]
    assert "ArcticDB store" in recorder["provenance"]["source"]

    cornucopia = _read(result, "cornucopia")
    assert cornucopia["provenance"]["status"] == "empty"
    assert cornucopia["provenance"]["note"] == "data/qc/ exists and holds no reports yet."
    # meta counts the adopted collections
    rows = {e["name"]: e.get("rows") for e in _read(result, "meta")["data"]["files"]}
    assert rows["recorder"] == 1
    assert sorted(p.name for p in result.paths) == sorted(f"{n}.json" for n in SNAPSHOT_NAMES)


def test_a_failed_fetch_keeps_the_local_view_and_says_so_without_the_hostname(tmp_path):
    def broken(url, timeout):
        raise TimeoutError("timed out")

    result = _export(tmp_path / "w", tmp_path / "out", recorder_url=URL, fetcher=broken)
    assert "not adopted" in result.remote_note
    assert "TimeoutError" in result.remote_note
    for name in remote.REMOTE_NAMES:
        document = _read(result, name)
        assert document["provenance"]["status"] == "unavailable"
        assert "could not be fetched (TimeoutError)" in document["provenance"]["note"]
        assert "this machine's own view" in document["provenance"]["note"]
    everything = "".join(p.read_text(encoding="utf-8") for p in result.paths)
    assert "tail0000" not in everything and "recorder.tail" not in everything


def test_a_partial_answer_is_refused_whole(tmp_path):
    """Adopting the droplet's recorder.json while keeping the laptop's
    cornucopia.json would put two machines' views of one tape on one page."""
    documents = {"recorder": _droplet_documents()["recorder"]}
    result = _export(tmp_path / "w", tmp_path / "out", recorder_url=URL, fetcher=_fetcher_for(documents))
    assert "cornucopia.json could not be fetched (OSError)" in result.remote_note
    assert _read(result, "recorder")["provenance"]["status"] == "unavailable"


@pytest.mark.parametrize(
    "mangle, problem",
    [
        (lambda d: d.update(name="verdicts"), "name is 'verdicts'"),
        (lambda d: d.pop("data"), "no data block"),
        (lambda d: d["provenance"].update(status="empty", note=""), "non-live status without a note"),
        (lambda d: d["provenance"].pop("status"), "no provenance.status"),
    ],
)
def test_a_document_that_is_not_a_snapshot_is_refused(tmp_path, mangle, problem):
    documents = _droplet_documents()
    mangle(documents["recorder"])
    with pytest.raises(remote.RemoteUnavailable) as excinfo:
        remote.fetch_snapshots(URL, fetcher=_fetcher_for(documents))
    assert problem in str(excinfo.value)
    assert "tail0000" not in str(excinfo.value)


def test_the_cli_reports_what_happened_with_the_recorder_node(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(remote, "default_fetcher", lambda url, timeout: (_ for _ in ()).throw(OSError("no route")))
    out = tmp_path / "snapshots"
    code = main(["--offline", "--repo-root", str(tmp_path / "w"), "--out", str(out), "--recorder-url", URL])
    captured = capsys.readouterr().out
    assert code == 0
    assert "recorder node not adopted" in captured
    assert "OSError" in captured
    assert "tail0000" not in captured
