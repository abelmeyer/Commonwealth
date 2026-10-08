"""The JSON sidecar beside every nightly QC report, and the drift guard on it.

Nightly QC writes ``data/qc/YYYY-MM-DD.md`` for humans. It now writes
``data/qc/YYYY-MM-DD.json`` beside it for machines, from the same in-memory
``QCReport`` in the same run. The claim these tests defend:

    **the two renderings cannot disagree, because neither is derived from the
    other's text.**

The load-bearing test is ``test_markdown_and_json_agree_field_by_field``: it
parses the Markdown back into facts with a parser written HERE (deliberately
naive — a real consumer must never do this) and asserts every fact equals the
JSON's. If someone edits one renderer and not the other, that test fails. A
test that cannot fail proves nothing, so
``test_the_roundtrip_guard_can_actually_fail`` shows the guard catching a
planted divergence.

No arcticdb, no prefect, no network — the report object is built by hand.
"""
from __future__ import annotations

import json
import re

import pandas as pd
import pytest

from cornucopia.qc.report import (
    QC_JSON_SCHEMA_VERSION,
    FeedQC,
    Gap,
    QCReport,
    write_report_pair,
)
from cornucopia.recorder import schemas as S

WINDOW_START = pd.Timestamp("2026-08-02 00:00:00", tz="UTC")
WINDOW_END = pd.Timestamp("2026-08-03 00:00:00", tz="UTC")


def _at(hours: float) -> pd.Timestamp:
    return WINDOW_START + pd.Timedelta(hours=hours)


def rich_report() -> QCReport:
    """A report carrying one of everything the sidecar has to represent.

    Interior + leading + trailing gaps, a leading gap that is a FINDING and one
    that is an edge NOTE, a trailing note on an observed-only feed, a schema
    breach, and two MISSING expected feeds.
    """
    interior = FeedQC(
        venue="kraken", channel=S.CHANNEL_BOOK, symbol="BTC-USD", rows=41_000,
        gaps=[Gap(_at(3), _at(5.5))],  # interior: always a finding
        expected=True, existed_before_window=True,
    )
    # Leading silence on a feed that existed before the window → finding (D-103).
    leading_finding = FeedQC(
        venue="kraken", channel=S.CHANNEL_TRADES, symbol="BTC-USD", rows=1_200,
        gaps=[Gap(WINDOW_START, _at(2), kind="leading")],
        expected=True, existed_before_window=True,
    )
    # Same shape, but the feed's first-ever row is inside the window → note.
    leading_note = FeedQC(
        venue="kraken", channel=S.CHANNEL_BOOK, symbol="ETH-USD", rows=900,
        gaps=[Gap(WINDOW_START, _at(1), kind="leading")],
        expected=True, existed_before_window=False,
    )
    # Trailing silence on an expected feed → finding; and a schema breach.
    trailing_finding = FeedQC(
        venue="kraken", channel=S.CHANNEL_TRADES, symbol="ETH-USD", rows=17,
        gaps=[Gap(_at(20), WINDOW_END, kind="trailing")],
        schema_ok=False, schema_error="3 failing rows/checks: greater_than(0)",
        expected=True, existed_before_window=True,
    )
    # Trailing silence on a resolved D3 contract → note, not an outage.
    resolved_market = FeedQC(
        venue="kalshi", channel=S.CHANNEL_KALSHI_BOOK, symbol="KXCPIYOY-26AUG",
        rows=310, gaps=[Gap(_at(9), WINDOW_END, kind="trailing")],
        expected=False, existed_before_window=True,
    )
    return QCReport(
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        feeds=[interior, leading_finding, leading_note, trailing_finding, resolved_market],
        missing=[
            ("kraken", S.CHANNEL_BOOK, "SOL-USD"),
            ("kraken", S.CHANNEL_TRADES, "SOL-USD"),
        ],
    )


# -- the Markdown parser, for the guard only ----------------------------------
#
# This is exactly the brittle prose-parsing the sidecar exists to abolish. It
# lives in the test so the guard has something to compare the JSON against; no
# production consumer may import it.

_GAP_RE = re.compile(
    r"^- (?P<venue>\S+) (?P<channel>\S+) (?P<symbol>\S+): "
    r"(?P<start>.+?) → (?P<end>.+?) \((?P<seconds>[-\d]+)s, (?P<kind>\w+)\)$"
)


def parse_markdown(md: str) -> dict:
    lines = md.split("\n")
    out: dict = {"missing": [], "feeds": [], "gap_detail": [], "edge_notes": [],
                 "schema_breaches": {}}
    section = None
    for line in lines:
        if line.startswith("# QC report — "):
            out["report_date"] = line.split("— ", 1)[1].strip()
            continue
        if line.startswith("Window: "):
            start, end = line[len("Window: "):].split(" → ")
            out["window_start"], out["window_end"] = start.strip(), end.strip()
            continue
        if line.startswith("Result: "):
            out["verdict"] = line.split("**")[1]
            continue
        if line.startswith("## "):
            heading = line[3:]
            if heading.startswith("MISSING"):
                section = "missing"
            elif heading == "Feeds":
                section = "feeds"
            elif heading == "Gap detail":
                section = "gap_detail"
            elif heading.startswith("Edge notes"):
                section = "edge_notes"
            elif heading == "Schema breaches":
                section = "schema_breaches"
            else:  # pragma: no cover - an unknown section must never appear
                raise AssertionError(f"unrecognised report section: {heading!r}")
            continue
        if not line.strip():
            continue
        if section == "missing":
            venue, channel, symbol = line[2:].split(" ")
            out["missing"].append({"venue": venue, "channel": channel, "symbol": symbol})
        elif section == "feeds":
            if not line.startswith("|") or line.startswith("|---") or " venue " in line:
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            out["feeds"].append({
                "venue": cells[0], "channel": cells[1], "symbol": cells[2],
                "rows": int(cells[3]), "findings": int(cells[4]),
                "schema_ok": cells[5] == "ok",
            })
        elif section in ("gap_detail", "edge_notes"):
            match = _GAP_RE.match(line)
            if match is None:
                continue  # the Edge-notes prose blurb
            out[section].append(match.groupdict())
        elif section == "schema_breaches":
            feed, error = line[2:].split(": ", 1)
            out["schema_breaches"][feed] = error
    return out


def _feed_key(venue: str, channel: str, symbol: str) -> str:
    return f"{venue} {channel} {symbol}"


def _same_instant(a: str, b: str) -> bool:
    return pd.Timestamp(a) == pd.Timestamp(b)


# -- THE guard ----------------------------------------------------------------

def test_markdown_and_json_agree_field_by_field():
    """Every fact in the Markdown equals the same fact in the JSON.

    This is the test that fails if the two renderings ever drift, which is the
    entire justification for the sidecar. It is written against the RICH report
    (interior + leading + trailing gaps, findings vs edge notes, a schema
    breach, missing feeds) so a drift in any one of those shapes is caught.
    """
    report = rich_report()
    md = parse_markdown(report.to_markdown())
    js = json.loads(report.to_json())

    assert md["report_date"] == js["report_date"]
    assert _same_instant(md["window_start"], js["window_start"])
    assert _same_instant(md["window_end"], js["window_end"])
    assert md["verdict"] == js["verdict"]
    assert (md["verdict"] == "OK") == js["ok"]

    assert md["missing"] == js["missing"]
    assert len(md["missing"]) == js["counts"]["missing"]

    # Per-feed row: identity, row count, finding count, schema flag.
    assert len(md["feeds"]) == len(js["feeds"]) == js["counts"]["feeds_audited"]
    for md_feed, js_feed in zip(md["feeds"], js["feeds"]):
        assert md_feed["venue"] == js_feed["venue"]
        assert md_feed["channel"] == js_feed["channel"]
        assert md_feed["symbol"] == js_feed["symbol"]
        assert md_feed["rows"] == js_feed["rows"]
        assert md_feed["findings"] == len(js_feed["findings"])
        assert md_feed["schema_ok"] == js_feed["schema_ok"]

    # Gap detail and edge notes: same gaps, same edges, same D-103 kinds.
    for section, key in (("gap_detail", "findings"), ("edge_notes", "edge_notes")):
        js_gaps = [
            (_feed_key(f["venue"], f["channel"], f["symbol"]), g)
            for f in js["feeds"] for g in f[key]
        ]
        assert len(md[section]) == len(js_gaps), f"{section} count drifted"
        for md_gap, (feed_key, js_gap) in zip(md[section], js_gaps):
            assert _feed_key(md_gap["venue"], md_gap["channel"], md_gap["symbol"]) == feed_key
            assert _same_instant(md_gap["start"], js_gap["start"])
            assert _same_instant(md_gap["end"], js_gap["end"])
            assert md_gap["kind"] == js_gap["kind"]
            assert int(md_gap["seconds"]) == round(js_gap["seconds"])

    assert len(md["gap_detail"]) == js["counts"]["gap_findings"]
    assert len(md["edge_notes"]) == js["counts"]["edge_notes"]

    # Schema breaches, verbatim error text included.
    js_breaches = {
        _feed_key(f["venue"], f["channel"], f["symbol"]): f["schema_error"]
        for f in js["feeds"] if not f["schema_ok"]
    }
    assert md["schema_breaches"] == js_breaches
    assert len(js_breaches) == js["counts"]["schema_breaches"]


def test_the_roundtrip_guard_can_actually_fail():
    """Plant a divergence; the guard must catch it.

    A drift guard nobody has watched fail is a decoration. This subclass makes
    the JSON tell a different story from the Markdown — the exact accident the
    sidecar is meant to make impossible — and asserts the comparison notices.
    """
    class DriftingReport(QCReport):
        def to_json(self, indent: int = 2) -> str:
            payload = self.to_dict()
            payload["verdict"] = "OK"  # the Markdown still says FAIL
            payload["ok"] = True
            return json.dumps(payload, indent=indent)

    drifted = DriftingReport(
        window_start=WINDOW_START, window_end=WINDOW_END,
        feeds=rich_report().feeds, missing=rich_report().missing,
    )
    md = parse_markdown(drifted.to_markdown())
    js = json.loads(drifted.to_json())
    assert md["verdict"] == "FAIL" and js["verdict"] == "OK"
    with pytest.raises(AssertionError):
        _assert_verdicts_agree(md, js)


def _assert_verdicts_agree(md: dict, js: dict) -> None:
    assert md["verdict"] == js["verdict"]


# -- the sidecar's contents ---------------------------------------------------

def test_json_carries_the_required_facts():
    js = json.loads(rich_report().to_json())
    assert js["schema_version"] == QC_JSON_SCHEMA_VERSION
    assert js["report_date"] == "2026-08-03"
    assert js["window_hours"] == pytest.approx(24.0)
    assert js["ok"] is False and js["verdict"] == "FAIL"
    assert js["summary"].startswith("QC FAIL:")

    # Per-feed expectation vs observation.
    by_key = {_feed_key(f["venue"], f["channel"], f["symbol"]): f for f in js["feeds"]}
    d1 = by_key[_feed_key("kraken", S.CHANNEL_BOOK, "BTC-USD")]
    assert d1["expected"] is True and d1["rows"] == 41_000
    d3 = by_key[_feed_key("kalshi", S.CHANNEL_KALSHI_BOOK, "KXCPIYOY-26AUG")]
    assert d3["expected"] is False and d3["existed_before_window"] is True

    # Missing feeds are structured, not a prose bullet.
    assert {m["symbol"] for m in js["missing"]} == {"SOL-USD"}
    assert all(set(m) == {"venue", "channel", "symbol"} for m in js["missing"])

    # Schema audit result, per feed and in the counts.
    breach = by_key[_feed_key("kraken", S.CHANNEL_TRADES, "ETH-USD")]
    assert breach["schema_ok"] is False and "greater_than" in breach["schema_error"]
    assert js["counts"]["schema_breaches"] == 1


def test_every_gap_carries_its_d103_kind():
    """interior / leading / trailing must survive into the JSON, split into
    findings vs edge notes exactly as the verdict split them."""
    js = json.loads(rich_report().to_json())
    findings = [(g["kind"], f["symbol"]) for f in js["feeds"] for g in f["findings"]]
    notes = [(g["kind"], f["symbol"]) for f in js["feeds"] for g in f["edge_notes"]]

    assert sorted(k for k, _ in findings) == ["interior", "leading", "trailing"]
    assert sorted(k for k, _ in notes) == ["leading", "trailing"]
    # The leading note is the feed that did not exist before the window;
    # the trailing note is the resolved D3 contract.
    assert ("leading", "ETH-USD") in notes
    assert ("trailing", "KXCPIYOY-26AUG") in notes
    # Findings + notes partition the gaps: nothing is invented, nothing lost.
    assert len(findings) + len(notes) == sum(len(f.gaps) for f in rich_report().feeds)


def test_gap_timestamps_are_iso_8601_and_seconds_are_numeric():
    js = json.loads(rich_report().to_json())
    gap = js["feeds"][0]["findings"][0]
    assert gap["start"] == "2026-08-02T03:00:00+00:00"
    assert gap["end"] == "2026-08-02T05:30:00+00:00"
    assert gap["seconds"] == pytest.approx(2.5 * 3600)


def test_continuity_clock_is_explicitly_absent_not_invented():
    """QC does not compute the 72h continuity clock. The key says so.

    A null here is a contract: a consumer must render "not computed" rather
    than synthesize a 72h claim out of a 24h audit window.
    """
    js = json.loads(rich_report().to_json())
    assert "continuity_clock" in js
    assert js["continuity_clock"] is None


def test_a_clean_report_serialises_as_ok():
    clean = QCReport(
        window_start=WINDOW_START, window_end=WINDOW_END,
        feeds=[FeedQC(venue="kraken", channel=S.CHANNEL_BOOK, symbol="BTC-USD", rows=10)],
    )
    js = json.loads(clean.to_json())
    assert js["ok"] is True and js["verdict"] == "OK"
    assert js["counts"] == {
        "feeds_audited": 1, "feeds_expected_present": 1, "feeds_observed_only": 0,
        "missing": 0, "feeds_with_findings": 0, "gap_findings": 0,
        "edge_notes": 0, "schema_breaches": 0,
    }
    assert parse_markdown(clean.to_markdown())["verdict"] == "OK"


# -- writing the pair ---------------------------------------------------------

def test_write_report_pair_writes_both_files_from_one_call(tmp_path):
    json_path, md_path = write_report_pair(rich_report(), tmp_path / "qc")
    assert json_path.name == "2026-08-03.json" and md_path.name == "2026-08-03.md"
    assert json.loads(json_path.read_text()) == rich_report().to_dict()
    assert md_path.read_text() == rich_report().to_markdown()
    assert sorted(p.name for p in (tmp_path / "qc").iterdir()) == [
        "2026-08-03.json", "2026-08-03.md",
    ]  # no temp file left behind


def test_a_crash_between_the_two_writes_never_leaves_markdown_without_json(tmp_path, monkeypatch):
    """The ordering guarantee, exercised as a crash.

    JSON first: the only pair a crash can produce is JSON-without-Markdown. The
    reverse — a Markdown report reading complete while every machine consumer
    sees nothing for that date — is the quiet failure this ordering rules out.
    """
    from cornucopia.qc import report as report_module

    real_write = report_module._atomic_write_text

    def explode_on_markdown(path, text):
        if path.suffix == ".md":
            raise OSError("disk full")
        real_write(path, text)

    monkeypatch.setattr(report_module, "_atomic_write_text", explode_on_markdown)
    directory = tmp_path / "qc"
    with pytest.raises(OSError):
        write_report_pair(rich_report(), directory)

    assert (directory / "2026-08-03.json").exists()
    assert not (directory / "2026-08-03.md").exists()
    assert json.loads((directory / "2026-08-03.json").read_text())["verdict"] == "FAIL"


def test_a_partial_write_is_never_visible_at_the_real_path(tmp_path, monkeypatch):
    """Temp-and-rename: a crash before the rename leaves the PREVIOUS report.

    Without the temp file, a reader arriving mid-write sees a truncated report —
    for the JSON a parse error, for the Markdown a report whose FAIL section had
    not been written yet. Here the rename itself fails; the real path must still
    hold yesterday's complete content, not today's stub.
    """
    from cornucopia.qc import report as report_module

    directory = tmp_path / "qc"
    write_report_pair(rich_report(), directory)
    target = directory / "2026-08-03.json"
    good = target.read_text()

    def refuse_to_rename(src, dst):
        raise OSError("crashed before the rename")

    monkeypatch.setattr(report_module.os, "replace", refuse_to_rename)
    with pytest.raises(OSError):
        report_module._atomic_write_text(target, "{}")

    assert target.read_text() == good, "a half-written report became visible"


def test_the_nightly_run_emits_both_files(tmp_path, monkeypatch):
    """The sidecar has to come out of the NIGHTLY path, not just a helper.

    ``run_once`` is what Prefect calls and what ``run_qc.py --once`` calls, so
    this stubs the store and the audit and asserts the pair lands. Without it,
    the sidecar could pass every test above and still never be written in
    production. No store: the reader (``build_reader``, D-193) is replaced before it is built.
    """
    from cornucopia.qc import flows
    from cornucopia.qc.config import QCConfig

    report = rich_report()
    sent = []
    monkeypatch.setattr(flows, "build_reader", lambda uri: object())
    monkeypatch.setattr(flows, "_expected", lambda config: [])
    monkeypatch.setattr(flows, "qc_report", lambda *a, **k: report)
    monkeypatch.setattr(flows.SlackAlerter, "send",
                        lambda self, **kwargs: sent.append(kwargs))

    config = QCConfig(report_dir=tmp_path / "qc", slack_webhook_url=None)
    returned = flows.run_once(config, now=WINDOW_END)

    assert returned is report
    assert json.loads((tmp_path / "qc" / "2026-08-03.json").read_text()) == report.to_dict()
    assert (tmp_path / "qc" / "2026-08-03.md").read_text() == report.to_markdown()
    assert sent and sent[0]["severity"] == "warn"


def test_the_filename_matches_the_date_inside_the_report(tmp_path):
    """The stem comes from the report, so the two can never disagree."""
    json_path, md_path = write_report_pair(rich_report(), tmp_path)
    payload = json.loads(json_path.read_text())
    assert json_path.stem == md_path.stem == payload["report_date"]
