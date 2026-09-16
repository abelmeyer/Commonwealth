"""The readers: what they do with a source that is missing, present, or broken.

Every one of these is a state the exporter will actually meet — a machine
without the recorder's report directory, a QC report truncated mid-write, a
manifest someone edited by hand. The tests exist because the *third* case is
the one that decides whether the dashboard is trustworthy: a reader that
swallows a corrupt report renders a healthy-looking machine.
"""
from __future__ import annotations

import pytest

from capitol.export import local_sources
from capitol.export.local_sources import SourceUnavailable

QC_REPORT = """# QC report — 2026-08-10

Window: 2026-08-09 00:00:00+00:00 → 2026-08-10 00:00:00+00:00
Result: **FAIL**

## MISSING expected feeds (no rows in window)
- KRAKEN l2_book SOL-USD

## Feeds

| venue | channel | symbol | rows | gaps | schema |
|---|---|---|---:|---:|---|
| KRAKEN | l2_book | BTC-USD | 128400 | 0 | ok |
| KRAKEN | trades | ETH-USD | 4021 | 2 | BREACH |
"""


# --------------------------------------------------------------------------
# QC reports
# --------------------------------------------------------------------------


def test_a_well_formed_qc_report_parses_fully(tmp_path):
    path = tmp_path / "2026-08-10.md"
    path.write_text(QC_REPORT, encoding="utf-8")

    record = local_sources.parse_qc_report(path, "data/qc/2026-08-10.md")

    assert record["parse_ok"] is True
    assert record["date"] == "2026-08-10"
    assert record["result"] == "FAIL"
    assert record["window_start"].startswith("2026-08-09")
    assert record["missing"] == ["KRAKEN l2_book SOL-USD"]
    assert len(record["feeds"]) == 2
    assert record["feeds"][0] == {
        "venue": "KRAKEN",
        "channel": "l2_book",
        "symbol": "BTC-USD",
        "rows": 128400,
        "findings": 0,
        "schema": "ok",
    }


def test_an_unparseable_report_is_its_own_alarm_state(tmp_path):
    """Never silence: a truncated report must come back flagged, not skipped,
    and must never be counted as a clean day."""
    path = tmp_path / "2026-08-10.md"
    path.write_text("# QC report — 2026-08-10\n\nWindow: a → b\n", encoding="utf-8")

    record = local_sources.parse_qc_report(path, "data/qc/2026-08-10.md")

    assert record["parse_ok"] is False
    assert record["result"] is None
    assert "Result" in record["parse_error"]


def test_a_report_with_no_recoverable_date_is_flagged(tmp_path):
    path = tmp_path / "latest.md"
    path.write_text("Result: **OK**\n", encoding="utf-8")
    record = local_sources.parse_qc_report(path, "data/qc/latest.md")
    assert record["parse_ok"] is False
    assert "date" in record["parse_error"]


def test_a_missing_qc_directory_is_unavailable_not_empty(tmp_path):
    with pytest.raises(SourceUnavailable, match="recorder node"):
        local_sources.read_qc_reports(tmp_path)


def test_an_existing_but_empty_qc_directory_reads_as_no_reports(tmp_path):
    (tmp_path / "data" / "qc").mkdir(parents=True)
    assert local_sources.read_qc_reports(tmp_path) == []


def test_qc_reports_come_back_oldest_first(tmp_path):
    qc = tmp_path / "data" / "qc"
    qc.mkdir(parents=True)
    for day in ("2026-08-03", "2026-08-01", "2026-08-02"):
        (qc / f"{day}.md").write_text(QC_REPORT.replace("2026-08-10", day), encoding="utf-8")
    dates = [r["date"] for r in local_sources.read_qc_reports(tmp_path)]
    assert dates == ["2026-08-01", "2026-08-02", "2026-08-03"]


# --------------------------------------------------------------------------
# Tribute manifests
# --------------------------------------------------------------------------


def test_a_manifest_that_fails_the_linter_is_kept_with_its_errors(tmp_path):
    """Dropping it would hide the broken record — and a broken manifest is
    precisely what the Capitol exists to surface."""
    manifests = tmp_path / "tributes" / "carry"
    manifests.mkdir(parents=True)
    (manifests / "T-0009-broken.md").write_text(
        "---\nid: T-0009\nname: broken\n---\n\nnothing else\n", encoding="utf-8"
    )

    records = local_sources.read_tribute_manifests(tmp_path)

    assert len(records) == 1
    assert records[0]["frontmatter"]["id"] == "T-0009"
    assert records[0]["lint_errors"], "an incomplete manifest must report errors"


def test_a_manifest_with_no_frontmatter_still_appears(tmp_path):
    manifests = tmp_path / "tributes"
    manifests.mkdir(parents=True)
    (manifests / "T-0010-textonly.md").write_text("just prose\n", encoding="utf-8")

    records = local_sources.read_tribute_manifests(tmp_path)

    assert len(records) == 1
    assert records[0]["frontmatter"] == {}
    assert records[0]["lint_errors"]


def test_non_manifest_markdown_is_not_mistaken_for_a_tribute(tmp_path):
    manifests = tmp_path / "tributes"
    manifests.mkdir(parents=True)
    (manifests / "README.md").write_text("notes\n", encoding="utf-8")
    assert local_sources.read_tribute_manifests(tmp_path) == []


def test_the_real_repo_manifests_all_parse(repo_root):
    records = local_sources.read_tribute_manifests(repo_root)
    assert records, "the repo has committed manifests"
    assert all(record["frontmatter"].get("id") for record in records)


# --------------------------------------------------------------------------
# The committed evidence reports
# --------------------------------------------------------------------------


def test_the_fillsim_report_reads_from_the_real_repo(repo_root):
    report = local_sources.read_fillsim_report(repo_root)
    symbols = {row["symbol"]: row for row in report["symbols"]}
    assert set(symbols) == {"BTC-USD", "ETH-USD", "SOL-USD"}
    assert symbols["SOL-USD"]["verdict"] == "VALIDATED"
    assert symbols["BTC-USD"]["median_optimism_bps"] == 4.708
    assert symbols["BTC-USD"]["sweeps"] == 677
    assert "optimistic" in (report["headline"] or "")
    assert report["root_cause"]


def test_fillsim_columns_are_matched_by_header_not_by_position(tmp_path):
    """The study's Results table has twelve columns. Matching by position would
    survive a reordering while silently swapping "mean" for "% optimistic" —
    every number still present, every number about the wrong thing.
    """
    reordered = (
        "---\nheadline: x\n---\n\n## Results\n\n"
        "| symbol | % optimistic | sweeps | verdict | mean |\n"
        "|---|---|---|---|---|\n"
        "| BTC-USD | 77.4% | 677 | **VALIDATED** | +7.240 |\n"
    )
    root = tmp_path / "repo" / "tests" / "fillsim_validation"
    root.mkdir(parents=True)
    (root / "REPORT.md").write_text(reordered, encoding="utf-8")

    row = local_sources.read_fillsim_report(tmp_path / "repo")["symbols"][0]

    assert row["pct_optimistic"] == 77.4
    assert row["mean_optimism_bps"] == 7.24
    assert row["sweeps"] == 677
    assert "median_optimism_bps" not in row, "a column that is absent must be omitted, not zeroed"


def test_qc_edge_notes_are_carried_separately_from_findings(tmp_path):
    """D-103 edge gaps the audit itself judged informational. "We saw this and
    decided it was fine" is a different claim from "we saw nothing"."""
    path = tmp_path / "2026-08-10.md"
    path.write_text(
        QC_REPORT + "\n## Edge notes (informational, not findings — D-103)\n"
        "- KRAKEN trades BTC-USD: window edge (leading)\n",
        encoding="utf-8",
    )
    record = local_sources.parse_qc_report(path, "data/qc/2026-08-10.md")
    assert record["edge_notes"] == ["KRAKEN trades BTC-USD: window edge (leading)"]


def test_a_missing_fillsim_report_is_unavailable(tmp_path):
    with pytest.raises(SourceUnavailable, match="fill-sim"):
        local_sources.read_fillsim_report(tmp_path)


def test_the_redteam_register_is_reported_not_decided(repo_root):
    """The exporter never decides that a finding is closed — it reports that
    the register says so. Asserted against the register's live text so this
    test tracks the repo rather than freezing a state that has already moved
    once (H2 was open until D-120 closed it)."""
    report = local_sources.read_redteam_report(repo_root)
    states = {f["id"]: f["state"] for f in report["findings"] if f["id"]}
    text = (repo_root / "docs" / "redteam-report.md").read_text(encoding="utf-8")
    assert set(states) >= {"H1", "H2"}
    for ident, state in states.items():
        row = [line for line in text.splitlines() if line.startswith(f"| {ident} |")][0]
        assert state == ("closed" if "closed" in row.split("|")[3].lower() else "open"), ident


def test_a_register_row_that_says_open_reports_open(tmp_path):
    """Proves the state is read, not hard-coded: the same parser over a
    synthetic register with an open row must say open."""
    docs = tmp_path / "docs"
    docs.mkdir(parents=True)
    (docs / "redteam-report.md").write_text(
        "---\ndate: 2026-01-01\n---\n\n## Findings to act on, in priority order\n\n"
        "| # | Finding | Severity today | Fix |\n|---|---|---|---|\n"
        "| H9 | something is broken | High | fix it |\n",
        encoding="utf-8",
    )
    findings = local_sources.read_redteam_report(tmp_path)["findings"]
    assert findings[0]["id"] == "H9"
    assert findings[0]["state"] == "open"


def test_unnumbered_redteam_rows_are_kept_with_a_null_id(repo_root):
    """The register's latent findings have no H-number. Dropping them would
    quietly shrink the board's open count."""
    report = local_sources.read_redteam_report(repo_root)
    assert any(f["id"] is None for f in report["findings"])


def test_a_missing_redteam_report_is_unavailable(tmp_path):
    with pytest.raises(SourceUnavailable, match="red-team"):
        local_sources.read_redteam_report(tmp_path)


def test_frontmatter_parsing_tolerates_prose_without_a_block():
    assert local_sources.parse_frontmatter("# just a heading\n") == {}
    assert local_sources.parse_frontmatter("---\nnot: [closed\n") == {}


def test_plain_value_never_invents_a_string_for_none():
    assert local_sources.plain_value(None) is None
    assert local_sources.plain_value([1, None]) == [1, None]
    assert local_sources.plain_value({"a": None}) == {"a": None}


# --------------------------------------------------------------------------
# Spend and the lookahead inventory
# --------------------------------------------------------------------------


def test_a_missing_ledger_is_unavailable(tmp_path):
    with pytest.raises(SourceUnavailable, match="ledger"):
        local_sources.read_spend_summary(tmp_path)


def test_the_real_ledger_summarises(repo_root):
    summary = local_sources.read_spend_summary(repo_root)
    assert "rows" in summary and "gate" in summary and "errors" in summary


def test_the_lookahead_inventory_is_files_not_results(repo_root, tmp_path):
    files = local_sources.read_lookahead_suite(repo_root)
    assert files and all(name.startswith("tests/lookahead/") for name in files)
    with pytest.raises(SourceUnavailable, match="lookahead"):
        local_sources.read_lookahead_suite(tmp_path)


def test_a_missing_fixtures_directory_makes_calibration_unavailable(tmp_path):
    """CI has neither the parquet reader nor a reason to measure; the trail must
    read 'unavailable', never 'no decisions were made'."""
    with pytest.raises(SourceUnavailable, match="fixtures"):
        local_sources.read_calibration_report(tmp_path)


# --------------------------------------------------------------------------
# The rulebook and the ledger extras (D-140 pages)
# --------------------------------------------------------------------------


def test_a_missing_rulebook_is_unavailable(tmp_path):
    with pytest.raises(SourceUnavailable):
        local_sources.read_rules_registry(tmp_path)


def test_the_real_rulebook_reads_as_a_slate(repo_root):
    registry = local_sources.read_rules_registry(repo_root)
    assert [h["id"] for h in registry["hypotheses"]][:4] == ["H1", "H2", "H3", "H4"]
    assert registry["amendments"][0]["number"] == 1
    assert registry["amendments"][0]["date"] == "2026-07-26"
    assert registry["amendments"][-1]["number"] == 7  # Amendment 7, 2026-09-16 (D-179)
    assert registry["amendments"][-1]["title"].startswith("D3 fills credited from backfilled")
    assert len(registry["holdout"]) == 3


def test_an_amendment_table_attributes_its_hypotheses(tmp_path):
    (tmp_path / "RULES.md").write_text(
        "# RULES\n\n**Status: BINDING — holdout locked 2026-01-01.**\n\n"
        "## 4. Pre-registered hypothesis slate\n\n"
        "| # | Hypothesis | District | Mechanism sketch | Predicted sign |\n|---|---|---|---|---|\n"
        "| H1 | One | D1 | because | up |\n\n"
        "## Amendment 2 — 2026-02-02 — Add H2\n\nA second idea.\n\n"
        "| id | hypothesis | district | mechanism (who pays) | predicted sign / kill |\n"
        "|---|---|---|---|---|\n| H2 | Two | D2 | someone | down |\n",
        encoding="utf-8",
    )
    registry = local_sources.read_rules_registry(tmp_path)
    assert [(h["id"], h["added_by"], h["registered"]) for h in registry["hypotheses"]] == [
        ("H1", "original slate", ""),
        ("H2", "Amendment 2", "2026-02-02"),
    ]
    assert registry["amendments"] == [
        {"number": 2, "date": "2026-02-02", "title": "Add H2", "summary": "A second idea."}
    ]
    assert registry["registered_at"] == "2026-01-01"


def test_a_missing_ledger_has_no_extras(tmp_path):
    with pytest.raises(SourceUnavailable):
        local_sources.read_ledger_extras(tmp_path)


# --------------------------------------------------------------------------
# RULES §5 — the regime tilt table (Observatory page)
# --------------------------------------------------------------------------


def test_a_missing_rulebook_has_no_tilt_table(tmp_path):
    with pytest.raises(SourceUnavailable, match="RULES"):
        local_sources.read_regime_tilt_table(tmp_path)


def test_a_rulebook_with_no_section_5_is_unavailable(tmp_path):
    (tmp_path / "RULES.md").write_text(
        "# RULES\n\n**Status: BINDING — holdout locked 2026-01-01.**\n\n"
        "## 4. Pre-registered hypothesis slate\n\nnothing here matters for this test.\n",
        encoding="utf-8",
    )
    with pytest.raises(SourceUnavailable, match="5. Regime tilt table"):
        local_sources.read_regime_tilt_table(tmp_path)


def test_the_real_rulebook_quotes_its_tilt_table_verbatim(repo_root):
    """The numbers this reads must match RULES §5's own prose exactly — this
    reader is not allowed to retype them (CONTRACT: 'do not retype numbers')."""
    tilt = local_sources.read_regime_tilt_table(repo_root)
    assert tilt["rows"] == [
        {"regime": "Risk-on / low vol", "gross": "100%", "family_tilts": "neutral"},
        {"regime": "Stress / deleveraging", "gross": "60%",
         "family_tilts": "carry −50%, reversal +25%"},
        {"regime": "Chop / low trend", "gross": "85%", "family_tilts": "momentum −30%"},
    ]
    assert tilt["persistence_days_required"] == 5
    assert tilt["min_days_between_rotations"] == 14
    assert tilt["max_rotations_per_window"] == 1
    assert tilt["is_placeholder"] is True
    assert "placeholders" in tilt["placeholder_note"].lower()
    assert "persist" in tilt["hysteresis_text"].lower()


def test_a_tilt_table_missing_its_hysteresis_numbers_is_unavailable(tmp_path):
    """A table with no persistence/rotation-cap prose must not silently borrow
    the allocator's own defaults — that would be exactly the retyping
    CONTRACT forbids, just done in Python instead of in the schema."""
    (tmp_path / "RULES.md").write_text(
        "# RULES\n\n**Status: BINDING — holdout locked 2026-01-01.**\n\n"
        "## 5. Regime tilt table\n\n"
        "| Regime | Gross | Family tilts |\n|---|---|---|\n"
        "| Calm | 100% | neutral |\n",
        encoding="utf-8",
    )
    with pytest.raises(SourceUnavailable, match="persistence/rotation-cap"):
        local_sources.read_regime_tilt_table(tmp_path)


def test_a_finalised_tilt_table_is_not_flagged_as_a_placeholder(tmp_path):
    """The day a Phase 7 amendment removes the ⟦bracket⟧, this reader must
    say so on its own — the flag comes from RULES.md's own text, not from a
    guess made here."""
    (tmp_path / "RULES.md").write_text(
        "# RULES\n\n**Status: BINDING — holdout locked 2026-01-01.**\n\n"
        "## 5. Regime tilt table (finalised, Amendment 9)\n\n"
        "Regime label must persist ≥ 5 trading days before any tilt; structural "
        "rotations ≤ 1 per 2 weeks.\n\n"
        "| Regime | Gross | Family tilts |\n|---|---|---|\n"
        "| Calm | 100% | neutral |\n",
        encoding="utf-8",
    )
    tilt = local_sources.read_regime_tilt_table(tmp_path)
    assert tilt["is_placeholder"] is False
    assert tilt["placeholder_note"] == ""
    assert tilt["rows"] == [{"regime": "Calm", "gross": "100%", "family_tilts": "neutral"}]


def test_the_real_ledger_lists_its_rows_newest_first(repo_root):
    extras = local_sources.read_ledger_extras(repo_root)
    dates = [line["date"] for line in extras["lines"]]
    assert dates == sorted(dates, reverse=True)
    assert all(line["file"].startswith("ledger/") for line in extras["lines"])
    names = [s["name"] for s in extras["subscriptions"]]
    assert any(n.startswith("VPS") for n in names)
    free = [s for s in extras["subscriptions"] if s["name"] == "GitHub"][0]
    assert "amount_usd" not in free, "a free plan carries no amount, never a zero"
