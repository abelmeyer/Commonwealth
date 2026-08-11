"""``reconcile`` reports; a human and the allocator act.

Now that the package writes to disk, two claims need enforcing rather than
asserting:

1. **It still cannot take a trading action.** No network, no order calls, no
   live flag, and — the one that matters most for a package that now stores
   state — no stored record that could authorise anything. A halt is released
   by a human, and there is nothing here to release it with.
2. **Records are append-only, and the module that can rewrite a file cannot
   reach the records.** ``reconcile/journal.py`` writes runs and never opens a
   file itself; every record goes through ``village.ledger.AuditLedger``'s
   single ``O_APPEND`` write. ``reconcile/halt.py`` is the one module allowed
   to rewrite a file — the halt sidecar, a cache — and it cannot touch the
   journal, because it does not import anything that can append to it.

The scans are deliberately crude substring checks, following
``tests/village/test_no_execution_capability.py``: a crude check that runs on
every module on every commit catches the realistic failure (somebody adds an
exchange client, or a ``resolve_halt()`` helper) far better than a clever one
that is hard to trust. Each scan is paired with a planted-violation test that
doctors a COPY of the real source and asserts the scan trips, because a guard
that can never fail is not a guard, it is a comment.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE = REPO_ROOT / "reconcile"

#: Every module in the package, discovered rather than listed, so a new module
#: is covered the day it lands.
MODULES = tuple(sorted(str(p) for p in PACKAGE.rglob("*.py")))

#: The one module permitted to rewrite a file: the halt sidecar is a cache and
#: is replaced whole on every update. It is exempt from the destructive scan
#: and is held to a stricter rule instead (see the test below).
CACHE_MODULE = "halt.py"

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
    "flatten",
)

DESTRUCTIVE_TOKENS = (
    "os.remove",
    "os.unlink",
    ".unlink(",
    "os.truncate",
    ".truncate(",
    "shutil.rmtree",
    "shutil.move",
    "os.rename",
    "os.replace",
    "O_TRUNC",
    ".seek(",
    '"w"',
    "'w'",
    '"w+"',
    '"r+"',
    '"a+"',
)

LIVE_FLAG_TOKENS = (
    "live = True",
    "live=True",
    "live_trading = True",
    "live_trading=True",
    "LIVE = True",
    "enable_live",
    "go_live",
)

#: Names that would turn a record of a halt into a control over one. A halt is
#: released by a human plus the allocator; a record is evidence, and evidence
#: with a "clear" button is a control surface.
RELEASE_TOKENS = (
    "def resolve",
    "def clear_halt",
    "def acknowledge",
    "def override",
    "def approve",
    "def release_halt",
    "def unhalt",
    "def dismiss",
    "def delete",
    "def update_run",
    "def edit",
)


def _hits(source: str, tokens) -> "list[str]":
    return [token for token in tokens if token in source]


def test_the_scan_covers_the_whole_package():
    assert len(MODULES) >= 9, f"expected the full package, found {MODULES}"
    for expected in (
        "reconcile.py",
        "fills.py",
        "positions.py",
        "report.py",
        "tolerance.py",
        "runs.py",
        "journal.py",
        "halt.py",
        "errors.py",
    ):
        assert any(module.endswith(expected) for module in MODULES), expected


@pytest.mark.parametrize("path", MODULES)
@pytest.mark.parametrize(
    "tokens,label",
    [
        pytest.param(NETWORK_TOKENS, "network/subprocess", id="network"),
        pytest.param(ORDER_TOKENS, "order transmission", id="orders"),
        pytest.param(LIVE_FLAG_TOKENS, "live-trading flag", id="live_flag"),
        pytest.param(RELEASE_TOKENS, "halt-release", id="release"),
    ],
)
def test_no_module_contains_forbidden_calls(path, tokens, label):
    source = Path(path).read_text(encoding="utf-8")

    assert _hits(source, tokens) == [], f"{path} must contain no {label} calls"


@pytest.mark.parametrize("path", [m for m in MODULES if not m.endswith(CACHE_MODULE)])
def test_no_module_but_the_cache_can_rewrite_a_file(path):
    source = Path(path).read_text(encoding="utf-8")

    assert _hits(source, DESTRUCTIVE_TOKENS) == [], f"{path} must not rewrite or delete a file"


def test_the_module_that_can_rewrite_a_file_cannot_reach_the_records():
    """``halt.py`` replaces the sidecar in place, so it is held to the rule
    that makes that safe: it has no way to reach the append-only journal. It
    cannot import the ledger, the journal, or anything that appends."""
    source = (PACKAGE / CACHE_MODULE).read_text(encoding="utf-8")
    imports = [
        line.strip()
        for line in source.splitlines()
        if line.startswith("import ") or line.startswith("from ")
    ]

    assert imports, "expected to find the module's imports"
    for line in imports:
        assert "village" not in line, line
        assert "reconcile.journal" not in line, line
        assert "reconcile.runs" not in line, line
    assert "AuditLedger" not in source
    # The only ``append`` in the module is onto a local list, never onto a ledger.
    assert ".append(" not in source.replace("discrepancies.append(", "")


def test_the_journal_never_opens_a_file_itself():
    """The positive half of the append-only claim: the writer has exactly one
    way to write, and it is the ledger's ``O_APPEND`` path."""
    source = (PACKAGE / "journal.py").read_text(encoding="utf-8")

    assert "os.open(" not in source
    assert "open(" not in source.replace("could not be opened", "")
    assert "AuditLedger" in source


def test_the_cache_writer_is_an_atomic_replace_not_an_in_place_edit():
    source = (PACKAGE / CACHE_MODULE).read_text(encoding="utf-8")

    assert "os.replace(" in source
    assert source.count("os.open(") == 1
    assert "os.fsync(" in source


@pytest.mark.parametrize(
    "planted,tokens",
    [
        pytest.param("\nimport requests\n", NETWORK_TOKENS, id="network"),
        pytest.param("\n_client.place_order(qty=1)\n", ORDER_TOKENS, id="orders"),
        pytest.param("\nlive_trading = True\n", LIVE_FLAG_TOKENS, id="live_flag"),
        pytest.param("\ndef resolve(self, run_id):\n    pass\n", RELEASE_TOKENS, id="release"),
        pytest.param("\nos.remove(self._path)\n", DESTRUCTIVE_TOKENS, id="destructive"),
    ],
)
def test_the_scan_bites_on_a_planted_violation(tmp_path, planted, tokens):
    """Prove each scan can fail. The doctored source is written to a scratch
    file; the committed module is never touched."""
    real_source = (PACKAGE / "journal.py").read_text(encoding="utf-8")
    planted_file = tmp_path / "journal.py"
    planted_file.write_text(real_source + planted, encoding="utf-8")

    assert _hits(planted_file.read_text(encoding="utf-8"), tokens) != []


def test_the_journal_exposes_reads_writes_and_queries_and_nothing_else():
    """Pinned so a helpfully-named ``resolve()`` cannot appear later without
    this failing. A reconciliation record is never edited; a later clean run is
    a new record, not a correction."""
    from reconcile import ReconciliationJournal

    public = {name for name in dir(ReconciliationJournal) if not name.startswith("_")}

    assert public == {
        "all_statuses_from_journal",
        "current_status",
        "halted_scopes",
        "index",
        "index_agrees_with_journal",
        "index_is_fresh",
        "index_path",
        "ledger",
        "last_run",
        "path",
        "rebuild_index",
        "reconcile_and_record",
        "record",
        "recorded_run_ids",
        "runs",
        "scopes",
        "status_from_journal",
        "verify",
    }


def test_a_stored_record_carries_no_field_that_could_authorise_anything():
    """The record says what disagreed and that trading must halt. It carries
    no approval, no allocation, no size, no instruction — there is nothing in
    it for a downstream consumer to act on except the halt itself."""
    import datetime as dt
    from decimal import Decimal

    from reconcile import (
        FillRecord,
        ReconciliationJournal,
        ReconciliationScope,
    )

    forbidden = (
        "approved",
        "approval",
        "authorised",
        "authorized",
        "allocation",
        "order",
        "size",
        "notional",
        "resume",
        "released",
        "acknowledged",
        "override",
    )

    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        journal = ReconciliationJournal(Path(directory) / "audit.jsonl")
        run = journal.reconcile_and_record(
            (
                FillRecord(
                    venue_fill_id="v1",
                    symbol="BTC-USD",
                    side="buy",
                    qty=Decimal("1"),
                    price=Decimal("100"),
                ),
            ),
            (),
            scope=ReconciliationScope(
                "kraken",
                "pod-a",
                dt.datetime(2026, 8, 10, 13, tzinfo=dt.timezone.utc),
                dt.datetime(2026, 8, 10, 14, tzinfo=dt.timezone.utc),
            ),
            run_ts=dt.datetime(2026, 8, 10, 14, tzinfo=dt.timezone.utc),
        )

    keys = set(run.as_record())

    assert keys & set(forbidden) == set(), sorted(keys & set(forbidden))
    assert run.halt_trading is True


def test_the_package_imports_nothing_outside_its_own_walls():
    """``reconcile`` depends on the standard library, itself, and ``village``
    for the one thing it deliberately does not reimplement: the append-only
    hash-chained ledger. A new third-party import here is a new way for this
    package to reach the world and should be a reviewed change."""
    allowed_third_party: "set[str]" = set()
    stdlib_prefixes = {
        "__future__",
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "hashlib",
        "json",
        "os",
        "pathlib",
        "typing",
    }

    imported = set()
    for path in MODULES:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("import "):
                imported.add(line[len("import ") :].split()[0].split(".")[0])
            elif line.startswith("from ") and " import " in line:
                imported.add(line[len("from ") :].split()[0].split(".")[0])

    unexpected = imported - stdlib_prefixes - allowed_third_party - {"reconcile", "village"}

    assert unexpected == set(), f"unreviewed imports in reconcile/: {sorted(unexpected)}"
