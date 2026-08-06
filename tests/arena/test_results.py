"""RunResult.build: aggregate outputs, including the no-fills edge case."""
import pandas as pd

from arena.results import RunResult, _TRADE_LOG_COLUMNS


def test_build_with_no_fills():
    curve = [
        (pd.Timestamp("2026-01-01T00:00:00Z"), 1_000.0),
        (pd.Timestamp("2026-01-01T00:00:01Z"), 1_000.0),
    ]
    result = RunResult.build(equity_curve=curve, fills=[], starting_cash=1_000.0)
    assert result.turnover == 0.0
    assert result.total_notional == 0.0
    assert result.ending_equity == 1_000.0
    assert list(result.trade_log.columns) == _TRADE_LOG_COLUMNS
    assert result.trade_log.empty


def test_build_with_empty_equity_curve_falls_back_to_starting_cash():
    result = RunResult.build(equity_curve=[], fills=[], starting_cash=5_000.0)
    assert result.ending_equity == 5_000.0
    assert result.turnover == 0.0
