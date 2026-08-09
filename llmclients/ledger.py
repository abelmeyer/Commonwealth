"""The spend counter's write side: one ``llm_api`` row per completion, in
the exact markdown-table shape ``bursar.parser`` reads (``ledger/README.md``:
``| date | category | amount_usd | notes |``).

This module never reads or aggregates the ledger — only appends to it,
matching the ledger's own append-only convention (CLAUDE.md §7: "Append
only; never edit past lines"). ``bursar/`` owns interpreting what
accumulates here; this module's only job is to write a row bursar's parser
can read.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from llmclients.config import ModelTier

_HEADER = "| date | category | amount_usd | notes |\n|---|---|---:|---|\n"
_MONTH_FILE_FORMAT = "%Y-%m"
_ROW_DATE_FORMAT = "%Y-%m-%d"


def _month_file(ledger_dir: "str | Path", on_date: date) -> Path:
    return Path(ledger_dir) / f"{on_date.strftime(_MONTH_FILE_FORMAT)}.md"


def record_usage(
    *,
    ledger_dir: "str | Path",
    on_date: date,
    model: str,
    tier: ModelTier,
    input_tokens: int,
    output_tokens: int,
    cost_usd: Decimal,
) -> Path:
    """Append one ``llm_api`` spend row to ``ledger/YYYY-MM.md``.

    Creates the monthly file with its table header if this is the first
    entry of the month (matching the shape of the hand-written files
    already under ``ledger/``). Returns the path written, so a caller or
    test can inspect it.
    """
    path = _month_file(ledger_dir, on_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new_file = not path.exists()
    note = (
        f"{tier.value} tier, {model}, {input_tokens} in / {output_tokens} out tokens "
        f"(llmclients adapter, sticker-rate estimate)"
    )
    row = f"| {on_date.strftime(_ROW_DATE_FORMAT)} | llm_api | est. {cost_usd:.4f} | {note} |\n"
    with open(path, "a", encoding="utf-8") as fh:
        if is_new_file:
            fh.write(f"# Ledger — {on_date.strftime(_MONTH_FILE_FORMAT)}\n\n")
            fh.write(_HEADER)
        fh.write(row)
    return path
