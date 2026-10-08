"""D-192: tools/stream_window.py's argument-shape validation and lazy imports.

The module must be importable — and its argparse logic testable — without
pyarrow or arcticdb installed (mirrors D-088's lazy-import pattern): neither
is a dependency of requirements-core.txt/requirements-dev.txt, and this file
is the only test that imports tools.stream_window as a module.
"""
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import stream_window  # noqa: E402


def test_module_imports_without_pyarrow_or_arcticdb():
    # If this test file collected at all, the import above already proved it;
    # this assertion just documents the property being relied on.
    assert not hasattr(stream_window, "pa")
    assert not hasattr(stream_window, "arcticdb")


def test_window_mode_requires_both_start_and_end():
    with pytest.raises(SystemExit):
        stream_window.parse_args(["--channel", "trades", "--start", "2025-07-05"])
    with pytest.raises(SystemExit):
        stream_window.parse_args(["--channel", "trades", "--end", "2025-07-06"])


def test_day_mode_requires_both_symbol_and_date():
    with pytest.raises(SystemExit):
        stream_window.parse_args(["--channel", "trades", "--symbol", "kraken.BTC-USD"])
    with pytest.raises(SystemExit):
        stream_window.parse_args(["--channel", "trades", "--date", "2025-07-05"])


def test_mutually_exclusive_modes_refused():
    with pytest.raises(SystemExit):
        stream_window.parse_args([
            "--channel", "trades", "--start", "2025-07-05", "--end", "2025-07-06",
            "--symbol", "kraken.BTC-USD", "--date", "2025-07-05",
        ])


def test_neither_mode_refused():
    with pytest.raises(SystemExit):
        stream_window.parse_args(["--channel", "trades"])


def test_window_mode_parses_cleanly():
    args = stream_window.parse_args([
        "--channel", "trades", "--start", "2025-07-05T00:00:00", "--end", "2025-07-06T00:00:00",
    ])
    assert args.channel == "trades"
    assert args.symbol is None and args.date is None


def test_day_mode_parses_cleanly():
    args = stream_window.parse_args([
        "--channel", "kalshi_book", "--symbol", "kalshi.KXHIGHNY-25JUL05-B69.5", "--date", "2025-07-05",
    ])
    assert args.channel == "kalshi_book"
    assert args.symbol == "kalshi.KXHIGHNY-25JUL05-B69.5"
    assert args.start is None and args.end is None


def test_main_reports_missing_library(monkeypatch, capsys):
    class FakeArctic:
        def has_library(self, name):
            return False

    monkeypatch.setattr(stream_window, "_open_library", lambda uri, channel: None)
    rc = stream_window.main([
        "--channel", "no_such_channel", "--symbol", "x.y", "--date", "2025-07-05",
    ])
    assert rc == 2
    assert "no such library" in capsys.readouterr().err


def test_day_mode_refuses_unknown_symbol(monkeypatch, capsys):
    class FakeLib:
        def list_symbols(self):
            return ["kraken.BTC-USD"]

    monkeypatch.setattr(stream_window, "_open_library", lambda uri, channel: FakeLib())
    rc = stream_window.main([
        "--channel", "trades", "--symbol", "not.a.real.symbol", "--date", "2025-07-05",
    ])
    assert rc == 2
    assert "no such symbol" in capsys.readouterr().err
