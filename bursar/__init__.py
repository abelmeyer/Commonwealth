"""Bursar — parses the append-only cost logs under ``ledger/`` and aggregates
LLM/API/infra/data/fee spend for the D-012 hardware decision gate.

Read-only with respect to ``ledger/``: every function in this package takes
already-read text or file paths and returns parsed/aggregated data. Nothing
here writes back to ``ledger/``.
"""
from bursar.parser import LedgerRow, ParseError, parse_ledger_dir, parse_ledger_file
from bursar.aggregate import CategoryMonthTotal, aggregate_rows
from bursar.gate import GateStatus, GATE_THRESHOLD_USD, GATE_CONSECUTIVE_MONTHS, evaluate_gate
from bursar.report import mission_control_summary

__all__ = [
    "LedgerRow",
    "ParseError",
    "parse_ledger_dir",
    "parse_ledger_file",
    "CategoryMonthTotal",
    "aggregate_rows",
    "GateStatus",
    "GATE_THRESHOLD_USD",
    "GATE_CONSECUTIVE_MONTHS",
    "evaluate_gate",
    "mission_control_summary",
]
