"""`tools/serve_capitol.py --every N`: the other half of the loop (D-153).

The page refreshing itself is worth nothing if the files under it never
change. These tests drive the server's export side with a **fake exporter** —
no real export runs here, and nothing touches a network — and pin the three
properties the operator is relying on:

1. a reader mid-export never gets a half-written file;
2. an export that fails leaves the last good snapshot exactly where it is,
   and the server carries on;
3. the no-store behaviour that made this file exist (D-147) is unchanged.
"""
from __future__ import annotations

import sys
import threading
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools import serve_capitol as S  # noqa: E402

OLD = '{"schema_version": 1, "name": "meta", "data": {"files": []}}\n'
NEW = '{"schema_version": 1, "name": "meta", "data": {"files": [{"name": "meta"}]}}\n'


def _seed(out_dir: Path) -> Path:
    """A directory with one good snapshot already in it."""
    out_dir.mkdir(parents=True, exist_ok=True)
    served = out_dir / "meta.json"
    served.write_text(OLD, encoding="utf-8")
    return served


# --------------------------------------------------------------------- flags

def test_the_flag_is_off_by_default():
    args = S.build_parser().parse_args([])
    assert args.every is None, "re-exporting must be opt-in"
    assert args.recorder_url is None
    assert args.port == 8765


def test_the_port_is_still_the_first_positional_argument():
    """The runbook and the operator's muscle memory both pass a bare port."""
    assert S.build_parser().parse_args(["8770"]).port == 8770


def test_every_and_recorder_url_parse():
    args = S.build_parser().parse_args(["8770", "--every", "600", "--recorder-url", "http://x/data"])
    assert (args.port, args.every, args.recorder_url) == (8770, 600.0, "http://x/data")


@pytest.mark.parametrize("argv", [["--every", "0"], ["--every", "-5"]])
def test_a_nonsense_cadence_is_refused_before_anything_starts(argv, capsys):
    assert S.main(argv) == 2
    assert "--every" in capsys.readouterr().err


def test_a_recorder_url_without_every_is_refused(capsys):
    """It would silently do nothing: without --every this server exports never."""
    assert S.main(["--recorder-url", "http://x/data"]) == 2
    assert "--recorder-url" in capsys.readouterr().err


# ------------------------------------------------------------- one export

def test_an_export_lands_in_the_served_directory(tmp_path):
    out = tmp_path / "data"

    def fake(staging, recorder_url):
        (staging / "meta.json").write_text(NEW, encoding="utf-8")
        (staging / "spend.json").write_text(NEW, encoding="utf-8")
        return SimpleNamespace(remote_note=None)

    written, note = S.export_into(out, None, fake)

    assert written == ("meta.json", "spend.json")
    assert note is None
    assert (out / "meta.json").read_text(encoding="utf-8") == NEW
    assert not (out / S.STAGING_NAME).exists(), "the staging directory must not be left behind"


def test_nothing_half_written_is_ever_served(tmp_path):
    """The property that made this indirection necessary.

    The exporter writes each snapshot with ``write_text``, which truncates the
    file first. Pointed straight at the served directory, a GET landing inside
    that window reads an empty or partial file and the page renders "could not
    read" over data that is perfectly fine. Here the reader is simulated
    *during* the export: it must see the whole previous file.
    """
    out = tmp_path / "data"
    served = _seed(out)
    seen = []

    def fake(staging, recorder_url):
        # the export is under way: this is exactly when a page might fetch
        (staging / "meta.json").write_text("", encoding="utf-8")       # truncated
        seen.append(served.read_text(encoding="utf-8"))
        (staging / "meta.json").write_text(NEW, encoding="utf-8")      # then whole
        seen.append(served.read_text(encoding="utf-8"))
        return SimpleNamespace(remote_note=None)

    S.export_into(out, None, fake)

    assert seen == [OLD, OLD], f"a reader saw a partially written snapshot: {seen}"
    assert served.read_text(encoding="utf-8") == NEW, "and the new one lands whole"


def test_the_recorder_url_is_passed_straight_through(tmp_path):
    got = {}

    def fake(staging, recorder_url):
        got["url"] = recorder_url
        (staging / "meta.json").write_text(NEW, encoding="utf-8")
        return SimpleNamespace(remote_note="recorder node adopted: recorder.json")

    _, note = S.export_into(tmp_path / "data", "http://recorder.example/data", fake)
    assert got["url"] == "http://recorder.example/data"
    assert note == "recorder node adopted: recorder.json"


# ------------------------------------------------------------ when it fails

def test_a_failed_export_keeps_the_last_good_snapshot(tmp_path):
    out = tmp_path / "data"
    served = _seed(out)
    lines = []

    def fake(staging, recorder_url):
        (staging / "meta.json").write_text(NEW, encoding="utf-8")
        raise RuntimeError("the store could not be opened")

    assert S.export_and_report(out, None, fake, lines.append) is False
    assert served.read_text(encoding="utf-8") == OLD, "the last good snapshot was disturbed"
    assert not (out / S.STAGING_NAME).exists()
    assert len(lines) == 1, "one line per export, success or failure"
    assert "FAILED" in lines[0] and "the store could not be opened" in lines[0]


def test_an_export_that_writes_nothing_is_a_failure(tmp_path):
    """Otherwise an exporter that quietly produced no files would be reported
    as a successful export of an empty directory — and the site would be told
    every snapshot had vanished at once."""
    out = tmp_path / "data"
    served = _seed(out)
    lines = []

    assert S.export_and_report(out, None, lambda staging, url: None, lines.append) is False
    assert served.read_text(encoding="utf-8") == OLD
    assert "FAILED" in lines[0]


def test_a_successful_export_says_what_it_wrote(tmp_path):
    lines = []

    def fake(staging, recorder_url):
        for name in ("meta.json", "spend.json", "trials.json"):
            (staging / name).write_text(NEW, encoding="utf-8")
        return SimpleNamespace(remote_note=None)

    assert S.export_and_report(tmp_path / "data", None, fake, lines.append) is True
    assert len(lines) == 1
    assert "3 files" in lines[0]


# ------------------------------------------------------------------ the loop

def test_the_loop_keeps_exporting_and_survives_a_failure(tmp_path):
    """An exporter that raises must not end the loop, and must not end the
    server: the next tick simply tries again."""
    out = tmp_path / "data"
    served = _seed(out)
    stop = threading.Event()
    calls = []

    def fake(staging, recorder_url):
        calls.append(len(calls))
        if len(calls) == 2:
            raise RuntimeError("one bad export")
        (staging / "meta.json").write_text(NEW, encoding="utf-8")
        if len(calls) >= 4:
            stop.set()
        return SimpleNamespace(remote_note=None)

    S.refresh_loop(out, 0.001, stop, None, fake, lambda line: None)

    assert len(calls) >= 4, "the loop stopped at the failing export"
    assert served.read_text(encoding="utf-8") == NEW


def test_the_loop_waits_before_its_first_tick(tmp_path):
    """`main` exports once up front; the loop is the cadence after that, so it
    must not fire immediately and double the startup export."""
    stop = threading.Event()
    stop.set()
    calls = []
    S.refresh_loop(tmp_path / "data", 60.0, stop, None,
                   lambda staging, url: calls.append(1), lambda line: None)
    assert calls == []


# --------------------------------------------------------- the no-store rules

class _Probe(S.NoStoreHandler):
    """A handler with no socket: enough of one to run the header logic."""

    def __init__(self):  # noqa: D107 - deliberately skips the socket setup
        self.sent = []
        self._headers_buffer = []
        self.request_version = "HTTP/1.1"
        self.headers = {}

    def send_header(self, key, value):
        self.sent.append((key, value))


def test_every_response_still_forbids_caching():
    probe = _Probe()
    probe.wfile = _Sink()
    probe.end_headers()
    assert ("Cache-Control", "no-store, max-age=0") in probe.sent
    assert ("Pragma", "no-cache") in probe.sent


def test_a_conditional_request_still_never_short_circuits(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        SimpleHTTPRequestHandler, "send_head",
        lambda self: seen.update(dict(self.headers)),
    )
    probe = _Probe()
    probe.headers = {"If-None-Match": "abc", "If-Modified-Since": "then", "Host": "localhost"}
    probe.send_head()
    assert "If-None-Match" not in seen
    assert "If-Modified-Since" not in seen
    assert "Host" in seen, "only the validators are dropped"


class _Sink:
    def write(self, _data):
        return None

    def flush(self):
        return None
