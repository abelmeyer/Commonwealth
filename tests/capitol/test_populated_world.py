"""A fully populated world — the shapes nothing on this machine can produce yet.

Today's repo cannot exercise the *live* form of four snapshots: there is no
``data/qc/`` directory, no Supabase, and CI has no parquet reader. Those shapes
would therefore ship having never been validated against their own schemas, and
would get their first exercise on the day the first verdict lands — the worst
possible day to discover that ``latest_report`` has a field the site cannot
read.

So this module builds the world instead of waiting for it: a temporary checkout
with QC reports (clean, failing, and truncated), a ledger, the committed
evidence reports, a fake database with rows in it, and a synthetic calibration
report. Everything the future will produce, produced now.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from capitol.export.config import CapitolConfig
from capitol.export.runner import export_all
from capitol.export.snapshots import ExportContext
from tests.capitol import _schema
from tests.capitol.fakes import FakeArcticReader, FakeSupabaseClient

CLEAN_QC = """# QC report — {date}

Window: {date} 00:00:00+00:00 → {date} 23:59:59+00:00
Result: **OK**

## Feeds

| venue | channel | symbol | rows | gaps | schema |
|---|---|---|---:|---:|---|
| KRAKEN | l2_book | BTC-USD | 128400 | 0 | ok |
| KRAKEN | trades | BTC-USD | 4021 | 0 | ok |
"""

FAILING_QC = """# QC report — {date}

Window: {date} 00:00:00+00:00 → {date} 23:59:59+00:00
Result: **FAIL**

## MISSING expected feeds (no rows in window)
- KRAKEN trades SOL-USD

## Feeds

| venue | channel | symbol | rows | gaps | schema |
|---|---|---|---:|---:|---|
| KRAKEN | l2_book | BTC-USD | 12 | 3 | BREACH |

## Edge notes (informational, not findings — D-103)
- KRAKEN trades ETH-USD: window edge (leading)
"""

TRUNCATED_QC = "# QC report — 2026-08-11\n\nWindow: 2026-08-11 00:00:00+00:00 →\n"

VERDICT_ROWS = [
    {
        "id": 7,
        "tribute_id": "T-0001",
        "judged_at": "2026-09-01T12:00:00Z",
        "outcome": "no_graduation",
        "holdout_status": "not_run",
        "graduation_blocked_by": ["holdout locked (RULES §1)"],
        "dsr": 0.4,
        "pbo": 0.1,
        "n_trials": 63,
        "gates": [
            {"gate": "dsr", "status": "PASS"},
            {"gate": "regimes", "status": "PASS"},
        ],
        # SPEC §11 / D-010: funnel.attribution files this alongside the
        # verdict, never inside it — a real ran=True shape so factors.json
        # gets exercised in the fully populated world too.
        "stats": {
            "attribution": {
                "ran": True,
                "error": None,
                "alpha": 0.0004,
                "loadings": {"market": 0.82, "size": -0.11, "momentum": 0.05, "carry": None},
                "r_squared": 0.63,
                "factor_contribution": {"market": 0.011, "size": -0.002, "momentum": 0.001, "carry": None},
                "residual_contribution": 0.0021,
                "total_return": 0.0123,
                "n_periods": 41,
                "is_repackaged_beta": True,
            }
        },
    }
]

NOW = datetime(2026, 9, 2, 8, 0, 0, tzinfo=timezone.utc)

RECORDER_FEEDS = {
    ("KRAKEN", "trades", "BTC-USD"): datetime(2026, 9, 2, 7, 59, 40, tzinfo=timezone.utc),
    ("KRAKEN", "trades", "ETH-USD"): datetime(2026, 9, 2, 7, 58, 0, tzinfo=timezone.utc),
    ("KRAKEN", "trades", "SOL-USD"): datetime(2026, 9, 1, 20, 0, 0, tzinfo=timezone.utc),
    ("KRAKEN", "book_l2", "BTC-USD"): datetime(2026, 8, 6, 5, 48, 22, tzinfo=timezone.utc),
    ("kalshi", "kalshi_book", "KXFED-26SEP-T4.00"): datetime(2026, 9, 2, 7, 58, 30, tzinfo=timezone.utc),
    ("kalshi", "kalshi_trades", "KXFED-26SEP-T4.00"): datetime(2026, 9, 2, 6, 30, 0, tzinfo=timezone.utc),
}

TRIAL_ROWS = [
    {"id": 1, "family": "carry", "district": "D1", "created_at": "2026-08-30T00:00:00Z"},
    {"id": 2, "family": "carry", "district": "D1", "created_at": "2026-08-31T00:00:00Z"},
]


def _synthetic_calibration(_repo_root):
    decision = SimpleNamespace(
        field="spread_bps_median",
        guess=2.0,
        measured=0.015,
        applied=2.0,
        status="rescinded_amendment5",
        reason="RULES Amendment 5 rescinds Amendment 4's adoption for this field.",
    )
    return {
        "BTC-USD": SimpleNamespace(
            symbol="BTC-USD",
            decisions=(decision,),
            book_span=("2026-08-01", "2026-08-02"),
            trades_span=("2026-08-01", "2026-08-02"),
        )
    }


def _write_world(root, repo_root, qc_reports):
    (root / "data" / "qc").mkdir(parents=True)
    for name, text in qc_reports.items():
        (root / "data" / "qc" / name).write_text(text, encoding="utf-8")
    shutil.copytree(repo_root / "tributes", root / "tributes")
    shutil.copytree(repo_root / "ledger", root / "ledger")
    (root / "config").mkdir(parents=True, exist_ok=True)
    shutil.copy(repo_root / "config" / "d1_universe.yaml", root / "config" / "d1_universe.yaml")
    shutil.copy(repo_root / "RULES.md", root / "RULES.md")
    shutil.copytree(repo_root / "tests" / "lookahead", root / "tests" / "lookahead")
    (root / "docs").mkdir(parents=True, exist_ok=True)
    shutil.copy(repo_root / "docs" / "redteam-report.md", root / "docs" / "redteam-report.md")
    # the WRDS licensed-dataset record, plus the machine-local artefact that
    # proves the membership query runs — the world where D2's research data is
    # fully readable, which no CI machine has (D-154)
    shutil.copy(repo_root / "docs" / "wrds.md", root / "docs" / "wrds.md")
    _write_d2_universe(root)
    (root / "tests" / "fillsim_validation").mkdir(parents=True, exist_ok=True)
    shutil.copy(
        repo_root / "tests" / "fillsim_validation" / "REPORT.md",
        root / "tests" / "fillsim_validation" / "REPORT.md",
    )
    _write_dsr_recheck(root)
    return root


def _write_dsr_recheck(root):
    """One ``flows.dsr_recheck_flow`` artifact, in the exact envelope
    ``flows.artifacts.ArtifactStore.record()`` writes — the world where the
    nightly RULES §2 standing re-check has actually run once (D-137's C22).
    """
    directory = root / "data" / "flows" / "dsr_recheck"
    directory.mkdir(parents=True)
    envelope = {
        "schema_version": 1,
        "name": "dsr_recheck",
        "provenance": {
            "generated_at_utc": "2026-08-11T04:30:00Z",
            "source": "flows.dsr_recheck_flow.recheck_batch (RULES §2, D-137 C22)",
            "status": "live",
        },
        "data": {
            "date": "2026-08-11",
            "checked_at": "2026-08-11T04:30:00Z",
            "rows": [
                {
                    "tribute_id": "T-0002",
                    "status": "clears",
                    "family": "carry",
                    "district": "D1",
                    "n_at_judgment": 3,
                    "dsr_at_judgment": 0.9101,
                    "n_today": 3,
                    "dsr_today": 0.9101,
                    "still_clears": True,
                    "frozen": False,
                }
            ],
        },
    }
    (directory / "2026-08-11T043000Z.json").write_text(
        json.dumps(envelope, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )



def _write_d2_universe(root):
    """District 2's membership table, with deliberately recognisable tickers.

    The names are famous failures and one survivor precisely so that the
    licence guard has something to catch: ``test_research_datasets.py`` asserts
    none of them ever reaches ``datasets.json``. Coverage is counts and spans.
    """
    import pandas as pd

    path = root / "data" / "d2" / "universe.csv.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "venue": ["ALPACA"] * 4,
            "symbol": ["ENRNQ", "LEHMQ", "WCOEQ", "AAPL"],
            "listed_ts": pd.to_datetime(
                ["1986-07-01", "1994-02-01", "1989-11-10", "1980-12-12"], utc=True
            ),
            "delisted_ts": pd.to_datetime(
                ["2004-01-15", "2008-09-17", "2002-07-22", None], utc=True
            ),
        }
    ).to_csv(path, index=False, compression="infer")
    return path


def _export(root, out_dir):
    context = ExportContext(
        repo_root=root,
        offline=False,
        config=CapitolConfig(
            SUPABASE_URL="https://x.invalid",
            SUPABASE_SERVICE_KEY="k",
            WRDS_USERNAME="a-wrds-account",
        ),
        client_factory=lambda cfg: FakeSupabaseClient(
            {"verdicts": VERDICT_ROWS, "trials": TRIAL_ROWS}
        ),
        calibration_loader=_synthetic_calibration,
        # the recorder node's store, faked: two live trades feeds, one
        # silent, the paused book, a couple of Kalshi markets
        recorder_reader_factory=lambda _root: FakeArcticReader(RECORDER_FEEDS),
        now=NOW,
    )
    return export_all(root, out_dir, context=context, now=NOW)


@pytest.fixture
def populated_export(tmp_path, repo_root):
    root = _write_world(
        tmp_path / "world",
        repo_root,
        {
            "2026-08-07.md": CLEAN_QC.format(date="2026-08-07"),
            "2026-08-08.md": CLEAN_QC.format(date="2026-08-08"),
            "2026-08-09.md": CLEAN_QC.format(date="2026-08-09"),
            "2026-08-10.md": FAILING_QC.format(date="2026-08-10"),
        },
    )
    return _export(root, tmp_path / "out")


def _document(export, name):
    return json.loads((export.out_dir / f"{name}.json").read_text(encoding="utf-8"))


def test_every_snapshot_is_live_and_validates(populated_export, schemas_dir):
    for path in populated_export.paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["provenance"]["status"] == "live", f"{path.name} in a full world"
        _schema.assert_valid(document, _schema.load_schema(schemas_dir, path.stem), path.name)


def test_the_latest_qc_report_drives_the_headline(populated_export):
    data = _document(populated_export, "cornucopia")["data"]
    assert data["latest_report"]["date"] == "2026-08-10"
    assert data["latest_report"]["ok"] is False
    assert data["latest_report"]["gap_count"] == 3
    assert data["latest_report"]["missing_feeds"] == ["KRAKEN trades SOL-USD"]
    assert data["latest_report"]["edge_notes"] == [
        "KRAKEN trades ETH-USD: window edge (leading)"
    ]
    assert len(data["recent_reports"]) == 4


def test_an_expected_feed_is_only_flagged_when_the_report_says_so(populated_export):
    """The QC markdown does not record which audited feeds were expected. A
    guessed ``true`` would turn an observed-only feed's legitimate end into a
    false alarm, so the key is omitted instead."""
    feeds = _document(populated_export, "cornucopia")["data"]["feeds"]
    assert feeds and all("expected" not in feed for feed in feeds)


def test_a_truncated_latest_report_blanks_the_snapshot_loudly(tmp_path, repo_root):
    """CONTRACT: an unparseable report is its own alarm state. If the newest
    report cannot be read, the dashboard must not state a QC verdict at all —
    and must name the file, not fall silent."""
    root = _write_world(
        tmp_path / "broken",
        repo_root,
        {"2026-08-10.md": CLEAN_QC.format(date="2026-08-10"), "2026-08-11.md": TRUNCATED_QC},
    )
    document = _document(_export(root, tmp_path / "out"), "cornucopia")

    assert document["provenance"]["status"] == "unavailable"
    assert "2026-08-11.md" in document["provenance"]["note"]
    assert document["data"] == {"latest_report": {}, "recent_reports": [], "feeds": []}


def test_an_older_unparseable_report_is_named_without_blanking_the_view(tmp_path, repo_root):
    root = _write_world(
        tmp_path / "partial",
        repo_root,
        {"2026-08-09.md": "garbage\n", "2026-08-10.md": CLEAN_QC.format(date="2026-08-10")},
    )
    document = _document(_export(root, tmp_path / "out"), "cornucopia")

    assert document["provenance"]["status"] == "live"
    assert "2026-08-09.md" in document["provenance"]["note"]
    assert [r["date"] for r in document["data"]["recent_reports"]] == ["2026-08-10"]


def test_the_map_lights_the_gauntlet_and_the_observatory_from_a_verdict(populated_export):
    zones = {z["id"]: z for z in _document(populated_export, "arena_map")["data"]["zones"]}
    assert zones["gauntlet"]["state"] == "live"
    assert [dot["label"] for dot in zones["gauntlet"]["dots"]] == ["dsr", "regime_splits"]
    assert zones["observatory"]["state"] == "live"


def test_the_roster_zones_await_rather_than_go_dark_when_the_database_is_readable(
    populated_export,
):
    """With the database readable and nobody dead, the Graveyard is 'awaiting'
    with hollow slots — not dark, and not hidden."""
    zones = {z["id"]: z for z in _document(populated_export, "arena_map")["data"]["zones"]}
    for zone_id in ("graveyard", "cryochamber", "bench", "victors_village"):
        assert zones[zone_id]["state"] == "awaiting", zone_id
        assert zones[zone_id]["dots"]
        assert all(dot["kind"] == "hollow" for dot in zones[zone_id]["dots"])


def test_the_cornucopia_core_counts_clean_feed_days(populated_export):
    center = _document(populated_export, "arena_map")["data"]["center"]
    assert center["state"] == "live"
    assert center["motes"] == 6, "three clean reports × two feeds; the FAIL day does not count"


def test_the_continuity_clock_counts_the_run_of_clean_days(populated_export):
    """SPEC §18 Phase 0 acceptance, read off the audit that produced it rather
    than asserted by hand. The newest report FAILED, so the streak is zero."""
    clock = _document(populated_export, "meta")["data"]["clock"]
    assert clock["accepted"] is False
    assert clock["elapsed_hours"] == 0


def test_a_clean_run_accepts_the_clock(tmp_path, repo_root):
    root = _write_world(
        tmp_path / "clean",
        repo_root,
        {
            f"2026-08-{day:02d}.md": CLEAN_QC.format(date=f"2026-08-{day:02d}")
            for day in (7, 8, 9, 10)
        },
    )
    clock = _document(_export(root, tmp_path / "out"), "meta")["data"]["clock"]
    assert clock["elapsed_hours"] == 96
    assert clock["accepted"] is True
    assert clock["started_utc"] == "2026-08-07T00:00:00Z"


def test_trials_reports_the_counter_it_actually_read(populated_export):
    data = _document(populated_export, "trials")["data"]
    assert data["global_n"] == 2
    assert data["by_scope"] == [{"family": "carry", "district": "D1", "n": 2}]


def test_the_synthetic_calibration_matches_the_real_dataclasses():
    """The stand-in above is a ``SimpleNamespace``; if ``costs`` renames a field
    it would keep passing while the real export silently lost that column.

    Checked structurally rather than by running the ~20 s measurement, so this
    stays cheap while still failing the day the upstream shape changes.
    """
    import dataclasses

    from costs.calibration_report import FieldDecision, SymbolReport

    stand_in = _synthetic_calibration(None)["BTC-USD"]
    symbol_fields = {f.name for f in dataclasses.fields(SymbolReport)}
    decision_fields = {f.name for f in dataclasses.fields(FieldDecision)}

    assert {"symbol", "decisions", "book_span", "trades_span"} <= symbol_fields
    assert set(vars(stand_in)) <= symbol_fields
    assert set(vars(stand_in.decisions[0])) == decision_fields


def test_a_populated_world_leaks_no_secrets(populated_export):
    from tests.capitol.test_secret_leak import _scan

    for path in populated_export.paths:
        assert _scan(path.read_text(encoding="utf-8")) == [], path.name


SIDECAR_QC = {
    "schema_version": 1,
    "report_date": "2026-08-10",
    "window_start": "2026-08-10T00:00:00+00:00",
    "window_end": "2026-08-10T23:59:59+00:00",
    "window_hours": 24.0,
    "ok": False,
    "verdict": "FAIL",
    "summary": "QC FAIL: 2 feeds audited, 1 missing, 1 with findings",
    "counts": {},
    "missing": [{"venue": "KRAKEN", "channel": "trades", "symbol": "SOL-USD"}],
    "feeds": [
        {"venue": "KRAKEN", "channel": "trades", "symbol": "BTC-USD", "rows": 4021,
         "expected": True, "existed_before_window": True,
         "last_known_ts": "2026-08-10T23:58:41.250000+00:00", "ok": True, "schema_ok": True,
         "schema_error": None, "findings": [], "edge_notes": []},
        {"venue": "kalshi", "channel": "kalshi_book", "symbol": "KXFED-26SEP-T4.00", "rows": 720,
         "expected": False, "existed_before_window": True,
         "last_known_ts": "2026-08-10T21:04:00+00:00", "ok": False, "schema_ok": True,
         "schema_error": None,
         "findings": [{"start": "2026-08-10T10:00:00+00:00", "end": "2026-08-10T10:30:00+00:00",
                       "seconds": 1800.0, "kind": "interior"}],
         "edge_notes": [{"start": "2026-08-10T21:04:00+00:00", "end": "2026-08-10T23:59:59+00:00",
                         "seconds": 10559.0, "kind": "trailing"}]},
    ],
    "continuity_clock": None,
}


def test_the_json_sidecar_is_preferred_and_carries_per_feed_truth(tmp_path, repo_root):
    """D-149: the sidecar records which feeds the audit *expected* and when each
    last wrote. Read from it, a feed is no longer stamped with the window end
    and an observed-only D3 feed no longer looks like a missing D1 one."""
    root = _write_world(tmp_path / "sidecar", repo_root, {"2026-08-10.md": FAILING_QC.format(date="2026-08-10")})
    (root / "data" / "qc" / "2026-08-10.json").write_text(json.dumps(SIDECAR_QC), encoding="utf-8")
    data = _document(_export(root, tmp_path / "out"), "cornucopia")["data"]

    assert data["latest_report"]["ok"] is False
    assert data["latest_report"]["gap_count"] == 1
    assert data["latest_report"]["missing_feeds"] == ["KRAKEN trades SOL-USD"]
    assert data["latest_report"]["edge_notes"] == [
        "kalshi kalshi_book KXFED-26SEP-T4.00: 2026-08-10T21:04:00+00:00 → "
        "2026-08-10T23:59:59+00:00 (10559s, trailing)"
    ]
    by = {f["symbol"]: f for f in data["feeds"]}
    assert by["BTC-USD"]["expected"] is True
    assert by["BTC-USD"]["last_seen_utc"] == "2026-08-10T23:58:41Z"
    assert by["KXFED-26SEP-T4.00"]["expected"] is False
    assert by["KXFED-26SEP-T4.00"]["last_seen_utc"] == "2026-08-10T21:04:00Z"
    assert by["KXFED-26SEP-T4.00"]["gap_count"] == 1


def test_an_unreadable_sidecar_falls_back_to_the_markdown_twin(tmp_path, repo_root):
    root = _write_world(tmp_path / "broken-sidecar", repo_root, {"2026-08-10.md": CLEAN_QC.format(date="2026-08-10")})
    (root / "data" / "qc" / "2026-08-10.json").write_text("{not json", encoding="utf-8")
    document = _document(_export(root, tmp_path / "out"), "cornucopia")
    assert document["provenance"]["status"] == "live"
    assert document["data"]["latest_report"]["ok"] is True
    assert all("expected" not in feed for feed in document["data"]["feeds"])
