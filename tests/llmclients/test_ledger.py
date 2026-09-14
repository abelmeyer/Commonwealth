"""The spend counter writes rows ``bursar.parser`` can actually read — the
whole point of "writes usage lines to ledger/ for the bursar" is that the
two sides agree on a format, so this test proves it with the real bursar
parser rather than re-implementing its expectations.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from bursar.parser import parse_ledger_dir, parse_ledger_file

from llmclients.config import ModelTier
from llmclients.ledger import record_usage


def test_record_usage_creates_month_file_with_header(tmp_path):
    path = record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 8, 9),
        model="claude-haiku-4-5",
        tier=ModelTier.CHEAP,
        input_tokens=100,
        output_tokens=50,
        cost_usd=Decimal("0.0004"),
    )
    assert path == tmp_path / "2026-08.md"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Ledger — 2026-08\n")
    assert "| date | category | amount_usd | notes |" in text


def test_record_usage_row_parses_via_bursar(tmp_path):
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 8, 9),
        model="claude-haiku-4-5",
        tier=ModelTier.CHEAP,
        input_tokens=1234,
        output_tokens=567,
        cost_usd=Decimal("0.0067"),
    )
    rows, errors = parse_ledger_file(tmp_path / "2026-08.md")
    assert errors == []
    assert len(rows) == 1
    row = rows[0]
    assert row.date == "2026-08-09"
    assert row.category == "llm_api"
    assert row.amount_usd == Decimal("0.0067")
    assert row.is_estimate is True
    assert "claude-haiku-4-5" in row.notes
    assert "1234 in" in row.notes
    assert "567 out" in row.notes


def test_record_usage_appends_without_disturbing_prior_rows(tmp_path):
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 8, 9),
        model="claude-haiku-4-5",
        tier=ModelTier.CHEAP,
        input_tokens=100,
        output_tokens=100,
        cost_usd=Decimal("0.001"),
    )
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 8, 10),
        model="claude-sonnet-5",
        tier=ModelTier.MID,
        input_tokens=200,
        output_tokens=200,
        cost_usd=Decimal("0.003"),
    )
    rows, errors = parse_ledger_dir(tmp_path)
    assert errors == []
    assert [r.date for r in rows] == ["2026-08-09", "2026-08-10"]
    assert [r.category for r in rows] == ["llm_api", "llm_api"]


def test_record_usage_crossing_a_month_boundary_writes_two_files(tmp_path):
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 7, 31),
        model="claude-haiku-4-5",
        tier=ModelTier.CHEAP,
        input_tokens=10,
        output_tokens=10,
        cost_usd=Decimal("0.0001"),
    )
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 8, 1),
        model="claude-haiku-4-5",
        tier=ModelTier.CHEAP,
        input_tokens=10,
        output_tokens=10,
        cost_usd=Decimal("0.0001"),
    )
    assert (tmp_path / "2026-07.md").exists()
    assert (tmp_path / "2026-08.md").exists()


def test_record_usage_carries_the_provider_in_the_note(tmp_path):
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 9, 14),
        model="router-alias",
        tier=ModelTier.CHEAP,
        input_tokens=10,
        output_tokens=10,
        cost_usd=Decimal("0.0001"),
        provider="omniroute",
    )
    rows, errors = parse_ledger_file(tmp_path / "2026-09.md")
    assert errors == []
    assert "router-alias via omniroute" in rows[0].notes


def test_record_usage_defaults_the_provider_to_anthropic(tmp_path):
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 9, 14),
        model="claude-haiku-4-5",
        tier=ModelTier.CHEAP,
        input_tokens=10,
        output_tokens=10,
        cost_usd=Decimal("0.0001"),
    )
    rows, _errors = parse_ledger_file(tmp_path / "2026-09.md")
    assert "via anthropic" in rows[0].notes


def test_record_usage_with_unknown_cost_writes_a_row_bursar_reports_rather_than_sums(tmp_path):
    """The honest-empty rule: ``cost_usd=None`` is the word ``unknown`` in
    the amount cell — bursar surfaces it as a parse error (visible, never
    dropped) instead of counting it as $0."""
    record_usage(
        ledger_dir=tmp_path,
        on_date=date(2026, 9, 14),
        model="free-tier/some-open-model",
        tier=ModelTier.CHEAP,
        input_tokens=10,
        output_tokens=10,
        cost_usd=None,
        provider="omniroute",
    )
    text = (tmp_path / "2026-09.md").read_text(encoding="utf-8")
    assert "| unknown |" in text
    assert "UNPRICED" in text
    assert "0.0000" not in text
    rows, errors = parse_ledger_file(tmp_path / "2026-09.md")
    assert rows == []
    assert len(errors) == 1
    assert "unparseable amount_usd 'unknown'" in errors[0].reason
