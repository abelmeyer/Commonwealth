"""PaperExecutionAdapter: no credentials, no network, no order ever placed.

Mirrors ``tests/mission_control/test_readonly_guard.py``'s technique: a
source scan for forbidden tokens, plus proof the scan can actually fail by
planting a violation into a throwaway copy (never the real file).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from districts.d2.execute import PAPER_STUB, PaperExecutionAdapter
from districts.protocol import Instrument

MODULE_PATH = Path("districts/d2/execute.py")

# Tokens that would indicate a network call or a credential ever reaching
# this module — CLAUDE.md: "NEVER add real exchange credentials"; "Exchange
# API keys: trading-scoped only... never request or store keys with
# withdrawal permission." A stub with zero network/credential surface can't
# violate either.
FORBIDDEN_TOKENS = (
    "requests.", "httpx.", "urllib.request", "socket.", "aiohttp",
    "os.environ", "getenv", "API_KEY", "SECRET", "alpaca_trade_api", "alpaca.",
)


def _forbidden_hits(source: str) -> "list[str]":
    return [tok for tok in FORBIDDEN_TOKENS if tok in source]


def test_module_has_no_network_or_credential_tokens():
    source = MODULE_PATH.read_text()
    assert _forbidden_hits(source) == [], (
        f"districts/d2/execute.py must not reference network/credential "
        f"APIs: found {_forbidden_hits(source)}"
    )


def test_guard_bites_on_a_planted_violation(tmp_path):
    real_source = MODULE_PATH.read_text()
    planted = real_source + "\n\nimport requests\nrequests.post('https://example.invalid')\n"
    planted_file = tmp_path / "execute.py"
    planted_file.write_text(planted)
    assert _forbidden_hits(planted_file.read_text()) == ["requests."]


def test_mode_is_the_stub_marker_not_paper_or_live():
    adapter = PaperExecutionAdapter()
    assert adapter.mode == PAPER_STUB
    assert adapter.mode not in ("paper", "live")


def test_submit_order_always_raises():
    adapter = PaperExecutionAdapter()
    instrument = Instrument(symbol="AAPL", venue="ALPACA", listed_ts=pd.Timestamp("2020-01-01", tz="UTC"))
    with pytest.raises(NotImplementedError):
        adapter.submit_order(instrument, side="buy", size=10.0)
    with pytest.raises(NotImplementedError):
        adapter.submit_order(instrument, side="sell", size=1.0, order_type="limit")
