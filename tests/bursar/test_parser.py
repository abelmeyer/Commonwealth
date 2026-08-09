from decimal import Decimal
from pathlib import Path

from bursar.parser import parse_ledger_dir, parse_ledger_file


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_parses_well_formed_rows(tmp_path):
    f = _write(
        tmp_path / "2026-08.md",
        "# Ledger — 2026-08\n\n"
        "| date | category | amount_usd | notes |\n"
        "|---|---|---:|---|\n"
        "| 2026-08-03 | llm_api | est. 15 | some notes |\n"
        "| 2026-08-05 | infra | 6 | VPS |\n",
    )
    rows, errors = parse_ledger_file(f)
    assert errors == []
    assert len(rows) == 2

    row0 = rows[0]
    assert row0.date == "2026-08-03"
    assert row0.month == "2026-08"
    assert row0.category == "llm_api"
    assert row0.amount_usd == Decimal("15")
    assert row0.is_estimate is True
    assert row0.notes == "some notes"

    row1 = rows[1]
    assert row1.category == "infra"
    assert row1.amount_usd == Decimal("6")
    assert row1.is_estimate is False


def test_invoiced_amount_is_not_flagged_as_estimate(tmp_path):
    f = _write(
        tmp_path / "2026-08.md",
        "| date | category | amount_usd | notes |\n"
        "|---|---|---:|---|\n"
        "| 2026-08-03 | llm_api | invoiced 42.50 | Anthropic invoice |\n",
    )
    rows, errors = parse_ledger_file(f)
    assert errors == []
    assert rows[0].amount_usd == Decimal("42.50")
    assert rows[0].is_estimate is False


def test_malformed_rows_are_reported_not_dropped(tmp_path):
    f = _write(
        tmp_path / "2026-08.md",
        "| date | category | amount_usd | notes |\n"
        "|---|---|---:|---|\n"
        "| not-a-date | llm_api | 10 | bad date |\n"
        "| 2026-08-03 | not_a_category | 10 | bad category |\n"
        "| 2026-08-03 | llm_api | not-a-number | bad amount |\n"
        "| 2026-08-03 | llm_api | 5 |\n"
        "| 2026-08-04 | infra | 3 | this one is fine |\n",
    )
    rows, errors = parse_ledger_file(f)

    assert len(rows) == 1
    assert rows[0].date == "2026-08-04"

    assert len(errors) == 4
    assert "invalid date" in errors[0].reason
    assert "unknown category" in errors[1].reason
    assert "unparseable amount_usd" in errors[2].reason
    assert "columns" in errors[3].reason
    for err in errors:
        assert err.source_file == str(f)


def test_malformed_lines_never_crash_parsing(tmp_path):
    f = _write(
        tmp_path / "2026-08.md",
        "| totally || broken | pipes | here | extra |\n"
        "|garbage|\n"
        "| 2026-08-04 | infra | 3 | fine row |\n",
    )
    rows, errors = parse_ledger_file(f)
    assert len(rows) == 1
    assert len(errors) == 2


def test_non_table_lines_and_prose_are_ignored(tmp_path):
    f = _write(
        tmp_path / "2026-08.md",
        "# Ledger — 2026-08\n\nSome prose about the month.\n\n"
        "| date | category | amount_usd | notes |\n"
        "|---|---|---:|---|\n"
        "| 2026-08-04 | infra | 3 | fine row |\n",
    )
    rows, errors = parse_ledger_file(f)
    assert len(rows) == 1
    assert errors == []


def test_parse_ledger_dir_only_reads_month_files(tmp_path):
    _write(
        tmp_path / "README.md",
        "| date | category | amount_usd | notes |\n"
        "|---|---|---:|---|\n"
        "| 2099-01-01 | llm_api | 999 | should never be read |\n",
    )
    _write(
        tmp_path / "2026-08.md",
        "| date | category | amount_usd | notes |\n"
        "|---|---|---:|---|\n"
        "| 2026-08-04 | infra | 3 | fine row |\n",
    )
    _write(
        tmp_path / "2026-09.md",
        "| date | category | amount_usd | notes |\n"
        "|---|---|---:|---|\n"
        "| 2026-09-01 | llm_api | 20 | more |\n",
    )
    rows, errors = parse_ledger_dir(tmp_path)
    assert errors == []
    assert {r.month for r in rows} == {"2026-08", "2026-09"}
    assert len(rows) == 2
