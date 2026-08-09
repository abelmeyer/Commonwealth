"""``village`` is defensive only: it can refuse an order, never send one.

CLAUDE.md's hard safety invariants and SPEC §12 both turn on this package being
incapable of moving capital. Incapable, not merely uninterested — so the claim
is enforced by scanning every module in the package for the calls that would be
required to act on a decision, and by proving the scan can actually fail.

The scans are deliberately crude substring checks over source text. A crude
check that runs on every module on every commit catches the realistic failure
(somebody adds an exchange client to this package) far better than a clever one
that is hard to trust. Each scan is paired with a planted-violation test that
writes a doctored COPY of the real source to a scratch file — never the real
one — and asserts the scan trips on it. A guard that can never fail is not a
guard, it is a comment.

This mirrors ``tests/mission_control/test_readonly_guard.py``, which proves the
same shape of property for the read-only UI layer (D-045/D-019/D-030).
"""
from __future__ import annotations

from pathlib import Path

import pytest

PACKAGE = Path("village")

#: Every module in the package, discovered rather than listed. A hand-written
#: list only guards the files somebody remembered to add; discovery covers a new
#: module the day it lands.
MODULES = tuple(sorted(str(p) for p in PACKAGE.rglob("*.py")))

#: Anything that could carry an order off this machine.
NETWORK_TOKENS = (
    "import socket",
    "import requests",
    "import httpx",
    "import aiohttp",
    "import urllib",
    "urllib.request",
    "http.client",
    "websocket",
    "websockets",
    "ccxt",
    "nautilus",
    "import smtplib",
    "import ftplib",
    "xmlrpc",
    "import subprocess",
    "os.system",
    "os.popen",
    "os.exec",
    "eval(",
    "exec(",
    "__import__",
)

#: Anything that reads as transmitting, amending or cancelling an order.
ORDER_TOKENS = (
    "place_order",
    "submit_order",
    "send_order",
    "create_order",
    "new_order",
    "cancel_order",
    "amend_order",
    "modify_order",
    "market_order",
    "post_order",
    "execute_order",
    "route_order",
)

#: Anything that could delete or rewrite the kill switch or the audit ledger.
DESTRUCTIVE_TOKENS = (
    "os.remove",
    "os.unlink",
    ".unlink(",
    "os.truncate",
    ".truncate(",
    "shutil.rmtree",
    "shutil.move",
    "os.rename",
    "O_TRUNC",
    ".seek(",
    'open(str(self._path), "w"',
    "'w'",
    '"w"',
    '"w+"',
    '"r+"',
    '"a"',
)

#: Anything that would set a live-trading flag.
LIVE_FLAG_TOKENS = (
    "live = True",
    "live=True",
    "live_trading = True",
    "live_trading=True",
    "LIVE = True",
    "enable_live",
    "go_live",
)


def _hits(source: str, tokens) -> "list[str]":
    return [token for token in tokens if token in source]


def test_the_scan_covers_the_whole_package():
    """If the package moves or the glob breaks, fail loudly rather than
    silently guarding nothing."""
    assert len(MODULES) >= 8, f"expected the full package, found {MODULES}"
    for expected in ("gate.py", "ledger.py", "killswitch.py", "mandate.py", "limits.py"):
        assert any(module.endswith(expected) for module in MODULES), expected


@pytest.mark.parametrize("path", MODULES)
@pytest.mark.parametrize(
    "tokens,label",
    [
        pytest.param(NETWORK_TOKENS, "network/subprocess", id="network"),
        pytest.param(ORDER_TOKENS, "order transmission", id="orders"),
        pytest.param(DESTRUCTIVE_TOKENS, "destructive file access", id="destructive"),
        pytest.param(LIVE_FLAG_TOKENS, "live-trading flag", id="live_flag"),
    ],
)
def test_no_module_contains_forbidden_calls(path, tokens, label):
    source = Path(path).read_text(encoding="utf-8")

    assert _hits(source, tokens) == [], f"{path} must contain no {label} calls"


@pytest.mark.parametrize(
    "planted,tokens",
    [
        pytest.param("\nimport requests\n", NETWORK_TOKENS, id="network"),
        pytest.param("\n_client.place_order(qty=1)\n", ORDER_TOKENS, id="orders"),
        pytest.param("\nos.remove('HALT_TRADING')\n", DESTRUCTIVE_TOKENS, id="destructive"),
        pytest.param("\nlive_trading = True\n", LIVE_FLAG_TOKENS, id="live_flag"),
    ],
)
def test_the_scan_bites_on_a_planted_violation(tmp_path, planted, tokens):
    """Prove each scan can fail. The doctored source is written to a scratch
    file; the committed module is never touched."""
    real_source = Path("village/gate.py").read_text(encoding="utf-8")
    planted_file = tmp_path / "gate.py"
    planted_file.write_text(real_source + planted, encoding="utf-8")

    assert _hits(planted_file.read_text(encoding="utf-8"), tokens) != []


def test_the_ledger_writer_uses_append_only_flags():
    """The positive half of the append-only claim: the ONE write path in this
    package opens with ``O_APPEND`` and without ``O_TRUNC``.

    The negative half — that no other write mode appears anywhere — is the
    ``destructive`` scan above.
    """
    source = Path("village/ledger.py").read_text(encoding="utf-8")

    assert "os.O_APPEND" in source
    assert "os.O_TRUNC" not in source
    assert source.count("os.open(") == 1


def test_the_package_imports_nothing_outside_its_own_walls():
    """``village`` depends on the standard library, PyYAML, and itself. A new
    third-party import here is a new way for this package to reach the world,
    and should be a deliberate, reviewed change rather than a quiet one."""
    allowed_third_party = {"yaml"}
    stdlib_prefixes = {
        "__future__",
        "collections",
        "dataclasses",
        "datetime",
        "hashlib",
        "json",
        "math",
        "os",
        "pathlib",
        "typing",
        "typing_extensions",
    }

    imported = set()
    for path in MODULES:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("import "):
                imported.add(line[len("import ") :].split()[0].split(".")[0])
            elif line.startswith("from ") and " import " in line:
                imported.add(line[len("from ") :].split()[0].split(".")[0])

    unexpected = imported - stdlib_prefixes - allowed_third_party - {"village"}

    assert unexpected == set(), f"unreviewed imports in village/: {sorted(unexpected)}"


def test_the_gate_returns_a_decision_and_nothing_else():
    """The gate's only output is an inert verdict object. There is no callback,
    no handler, and no hook it could hand an approved order to."""
    from village.gate import PreTradeGate

    public = {name for name in dir(PreTradeGate) if not name.startswith("_")}

    assert public == {"evaluate"}
