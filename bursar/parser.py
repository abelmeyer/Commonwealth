"""Parse the append-only markdown cost logs under ``ledger/``.

Each monthly file (``ledger/YYYY-MM.md``) holds a markdown table:

    | date | category | amount_usd | notes |
    |---|---|---:|---|
    | 2026-08-03 | llm_api | est. 15 | ... |

The ``amount_usd`` cell is sometimes prefixed with an estimate marker
(``est. 15``) rather than a bare number (D-012 gate feed, see
``ledger/README.md``: "Amounts are estimates unless marked invoiced.").
Parsing extracts the numeric amount and records whether the row was an
estimate; it never rejects a row solely for carrying that marker.

Malformed rows are never silently dropped and never raise: they are
collected as :class:`ParseError` and the caller decides what to do with
them (surface, log, count).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

VALID_CATEGORIES = frozenset({"llm_api", "infra", "market_data", "fees", "other"})

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_FILE_RE = re.compile(r"^\d{4}-\d{2}\.md$")
_AMOUNT_RE = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass(frozen=True)
class LedgerRow:
    """One parsed cost-log row."""

    source_file: str
    line_no: int
    date: str
    month: str  # YYYY-MM, derived from date
    category: str
    amount_usd: Decimal
    is_estimate: bool
    notes: str


@dataclass(frozen=True)
class ParseError:
    """A row that could not be parsed, reported rather than dropped."""

    source_file: str
    line_no: int
    raw_line: str
    reason: str


def _split_row(line: str) -> "list[str] | None":
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    body = stripped.strip("|")
    return [cell.strip() for cell in body.split("|")]


def _is_header_or_separator(cells: "list[str]") -> bool:
    if not cells:
        return True
    first = cells[0].lower()
    if first == "date":
        return True
    if all(re.fullmatch(r":?-+:?", c) for c in cells):
        return True
    return False


def _parse_amount(raw: str) -> "tuple[Decimal, bool] | None":
    match = _AMOUNT_RE.search(raw)
    if match is None:
        return None
    try:
        amount = Decimal(match.group(0))
    except InvalidOperation:
        return None
    is_estimate = "est" in raw.lower() and "invoiced" not in raw.lower()
    return amount, is_estimate


def parse_ledger_file(path: Path) -> "tuple[list[LedgerRow], list[ParseError]]":
    """Parse a single monthly ledger file.

    Returns ``(rows, errors)``. Never raises on malformed content — any row
    that fails to parse becomes a :class:`ParseError` and parsing continues
    with the next line.
    """
    rows: "list[LedgerRow]" = []
    errors: "list[ParseError]" = []
    text = path.read_text(encoding="utf-8")

    for line_no, line in enumerate(text.splitlines(), start=1):
        cells = _split_row(line)
        if cells is None:
            continue  # not a table row (heading, blank line, prose)
        if _is_header_or_separator(cells):
            continue

        if len(cells) != 4:
            errors.append(
                ParseError(
                    source_file=str(path),
                    line_no=line_no,
                    raw_line=line,
                    reason=f"expected 4 columns (date|category|amount_usd|notes), found {len(cells)}",
                )
            )
            continue

        date_raw, category_raw, amount_raw, notes = cells
        problems = []

        if not _DATE_RE.match(date_raw):
            problems.append(f"invalid date {date_raw!r} (expected YYYY-MM-DD)")

        category = category_raw.strip().lower()
        if category not in VALID_CATEGORIES:
            problems.append(
                f"unknown category {category_raw!r} (expected one of {sorted(VALID_CATEGORIES)})"
            )

        parsed_amount = _parse_amount(amount_raw)
        if parsed_amount is None:
            problems.append(f"unparseable amount_usd {amount_raw!r}")

        if problems:
            errors.append(
                ParseError(
                    source_file=str(path),
                    line_no=line_no,
                    raw_line=line,
                    reason="; ".join(problems),
                )
            )
            continue

        amount, is_estimate = parsed_amount
        rows.append(
            LedgerRow(
                source_file=str(path),
                line_no=line_no,
                date=date_raw,
                month=date_raw[:7],
                category=category,
                amount_usd=amount,
                is_estimate=is_estimate,
                notes=notes,
            )
        )

    return rows, errors


def parse_ledger_dir(ledger_dir: "str | Path") -> "tuple[list[LedgerRow], list[ParseError]]":
    """Parse every ``YYYY-MM.md`` file under ``ledger_dir``.

    Non-matching files (``README.md``, anything else) are skipped, not
    reported as errors — they are not cost logs.
    """
    ledger_dir = Path(ledger_dir)
    all_rows: "list[LedgerRow]" = []
    all_errors: "list[ParseError]" = []

    for path in sorted(ledger_dir.glob("*.md")):
        if not _MONTH_FILE_RE.match(path.name):
            continue
        rows, errors = parse_ledger_file(path)
        all_rows.extend(rows)
        all_errors.extend(errors)

    return all_rows, all_errors
