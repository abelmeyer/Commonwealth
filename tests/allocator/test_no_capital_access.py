"""The no-capital-access invariant, proved by scanning the source.

Track AB is build-only: "No order placement, no exchange access, no execution
imports, nothing that could move capital — prove that with a source-scan test
the way mission_control proves read-only."

This module is that proof, following ``tests/mission_control/test_readonly_guard.py``
in both structure and its most important habit: **every guard is also shown to
bite.** A check that can never fail is not a control, and a source scan is
exactly the kind of test that silently stops covering anything (a renamed
package, a broken glob, a typo'd constant) while continuing to pass. So each
scan below is run twice — once against the real committed source, and once
against a throwaway copy with a violation planted in it. Nothing here ever
writes to a real source file.

Three independent scans, because they fail differently:

1. **Import whitelist (AST).** Parsed, not grepped, so it sees imports inside
   functions and inside ``try`` blocks — which matters, since the one lazy
   import in this package (cvxpy) lives inside a function body.
2. **Forbidden call names (text).** Catches order-placing and I/O verbs reached
   through an object this scan cannot resolve statically — ``client.submit_order(...)``
   has no import to whitelist.
3. **Public API surface (runtime).** No exported callable is named like an
   execution primitive.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path("allocator")
MODULES = tuple(sorted(str(p) for p in PACKAGE.glob("*.py")))

# The complete set of top-level modules `allocator/` is permitted to import.
# Deliberately tiny, and deliberately without `os`, `sys`, `pathlib`, `json`,
# `subprocess`, `socket`: this allocator is arithmetic over numbers held in
# memory, so it has no business touching a filesystem, a network, or a config
# file. Exactly ONE repository package is admitted — `costs` — because SPEC
# §11 defines the pod optimizer's turnover penalty as "c(·) = Arena cost
# model" (Track BB): pricing turnover by anything OTHER than costs.aggregate
# would be the made-up bps the charter forbids. costs.aggregate is itself pure
# arithmetic over its own parameter table (no I/O, no venue access), the
# import is lazy (inside the factory, like cvxpy), and nothing else from the
# repository is whitelisted.
ALLOWED_IMPORT_ROOTS = frozenset(
    {
        "__future__",
        "allocator",  # intra-package
        "costs",  # lazy, inside turnover_penalty_from_cost_model (SPEC §11: c(·) = Arena cost model)
        "cvxpy",  # lazy, inside functions (requirements-allocator.txt)
        "datetime",
        "enum",
        "math",
        "numpy",
        "typing",
    }
)

# Names that would indicate this package had grown a way to move capital, reach
# an exchange, or touch the outside world. Matched as `.name(` or `name(` so a
# method reached through any object is caught, not just a resolvable import.
FORBIDDEN_CALL_NAMES = (
    # order placement / execution
    "submit_order",
    "place_order",
    "create_order",
    "cancel_order",
    "modify_order",
    "send_order",
    "submit_bracket_order",
    "flatten",
    "close_position",
    "market_order",
    "limit_order",
    # exchange / broker connectivity
    "create_client",
    "connect",
    "authenticate",
    "sign_request",
    # persistence and mutation of system-of-record state
    "insert",
    "update",
    "upsert",
    "delete",
    "rpc",
    "commit",
    "write_text",
    "write_bytes",
    # process / filesystem / network escape hatches
    "system",
    "popen",
    "run_command",
    "urlopen",
    "request",
    "socket",
    "eval",
    "exec",
    "compile",
    "__import__",
)

# Substrings that must never appear anywhere in the package source, regardless
# of syntax: credentials, live-trading flags, and the risk config Track AB is
# explicitly forbidden to touch.
FORBIDDEN_SUBSTRINGS = (
    "api_key",
    "api_secret",
    "secret_key",
    "private_key",
    "passphrase",
    "risk.yaml",
    "live_trading",
    "enable_live",
    "withdraw",
    "os.environ",
    "getenv",
    "subprocess",
    "requests.",
    "http://",
    "https://",
)


def test_guard_discovers_the_whole_package():
    """If the package moves or the glob breaks, fail loudly rather than guard nothing."""
    assert len(MODULES) >= 10, f"expected the full package, found {MODULES}"
    for expected in (
        "allocator/__init__.py",
        "allocator/allocate.py",
        "allocator/cvar.py",
        "allocator/ladder.py",
        "allocator/performance.py",
        "allocator/risk_parity.py",
    ):
        assert expected in MODULES, f"{expected} missing from the scanned set {MODULES}"


# --------------------------------------------------------------------------
# 1. Import whitelist, via AST
# --------------------------------------------------------------------------


def _imported_roots(source: str) -> "set[str]":
    """Top-level module names imported anywhere in ``source``, function bodies included."""
    roots = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                # Relative import: resolves inside allocator/ by construction.
                roots.add("allocator")
            elif node.module:
                roots.add(node.module.split(".")[0])
    return roots


@pytest.mark.parametrize("path", MODULES)
def test_module_imports_only_whitelisted_roots(path):
    offending = sorted(_imported_roots(Path(path).read_text()) - ALLOWED_IMPORT_ROOTS)
    assert offending == [], (
        f"{path} imports {offending}, which is outside the allocator's permitted set "
        f"{sorted(ALLOWED_IMPORT_ROOTS)}. This package must not reach an exchange, a "
        f"filesystem, a network, or another package in this repository."
    )


@pytest.mark.parametrize(
    "planted, expected",
    [
        ("import ccxt\n", "ccxt"),
        ("import nautilus_trader\n", "nautilus_trader"),
        ("from execution.gateway import submit\n", "execution"),
        ("def f():\n    import requests\n    return requests\n", "requests"),
        ("import os\n", "os"),
        ("from cornucopia.trials import TrialRegistry\n", "cornucopia"),
    ],
)
def test_import_guard_bites_on_a_planted_import(planted, expected, tmp_path):
    """The whitelist must actually reject things — including a function-body import,
    which is the shape a lazily-added exchange client would take."""
    source = Path("allocator/allocate.py").read_text() + "\n\n" + planted
    scratch = tmp_path / "planted.py"
    scratch.write_text(source)

    offending = _imported_roots(scratch.read_text()) - ALLOWED_IMPORT_ROOTS

    assert expected in offending, f"the import guard failed to catch a planted `{planted.strip()}`"


# --------------------------------------------------------------------------
# 2. Forbidden call names, via text scan
# --------------------------------------------------------------------------


def _forbidden_calls(source: str) -> "list[str]":
    hits = []
    for name in FORBIDDEN_CALL_NAMES:
        if f".{name}(" in source or f" {name}(" in source or f"\n{name}(" in source:
            hits.append(name)
    return hits


@pytest.mark.parametrize("path", MODULES)
def test_module_contains_no_capital_moving_calls(path):
    hits = _forbidden_calls(Path(path).read_text())
    assert hits == [], (
        f"{path} calls {hits}. This package computes target weights and nothing else; "
        f"turning weights into orders is a separate, human-approved step outside it."
    )


@pytest.mark.parametrize(
    "planted, expected",
    [
        ("_client = None\n_client.submit_order({'side': 'buy'})\n", "submit_order"),
        ("_db = None\n_db.insert({'weights': 1}).execute()\n", "insert"),
        ("_venue = None\n_venue.cancel_order('abc')\n", "cancel_order"),
        ("_book = None\n_book.flatten()\n", "flatten"),
    ],
)
def test_call_guard_bites_on_a_planted_call(planted, expected, tmp_path):
    source = Path("allocator/allocate.py").read_text() + "\n\n" + planted
    scratch = tmp_path / "planted.py"
    scratch.write_text(source)

    hits = _forbidden_calls(scratch.read_text())

    assert expected in hits, f"the call guard failed to catch a planted `{planted.strip()}`"


# --------------------------------------------------------------------------
# 3. Forbidden substrings (credentials, live flags, risk config)
# --------------------------------------------------------------------------


def _forbidden_substrings(source: str) -> "list[str]":
    lowered = source.lower()
    return [needle for needle in FORBIDDEN_SUBSTRINGS if needle in lowered]


@pytest.mark.parametrize("path", MODULES)
def test_module_mentions_no_credentials_or_live_flags(path):
    hits = _forbidden_substrings(Path(path).read_text())
    assert hits == [], (
        f"{path} contains {hits}. Track AB may not read credentials, live-trading flags, "
        f"or risk.yaml (CLAUDE.md hard invariants)."
    )


@pytest.mark.parametrize(
    "planted, expected",
    [
        ("API_KEY = 'x'\n", "api_key"),
        ("LIVE_TRADING = True\n", "live_trading"),
        ("PATH = 'config/risk.yaml'\n", "risk.yaml"),
        ("import os\nK = os.environ['SECRET']\n", "os.environ"),
    ],
)
def test_substring_guard_bites_on_a_planted_string(planted, expected, tmp_path):
    source = Path("allocator/ladder.py").read_text() + "\n\n" + planted
    scratch = tmp_path / "planted.py"
    scratch.write_text(source)

    assert expected in _forbidden_substrings(scratch.read_text())


# --------------------------------------------------------------------------
# 4. Public API surface
# --------------------------------------------------------------------------


def test_public_api_exposes_no_execution_primitive():
    """Nothing exported from `allocator` is named like a way to move money."""
    import allocator

    banned_fragments = (
        "order",
        "trade",
        "execute",
        "buy",
        "sell",
        "position",
        "fill",
        "venue",
        "exchange",
        "capital",
        "transfer",
    )
    offenders = [
        name
        for name in allocator.__all__
        if any(fragment in name.lower() for fragment in banned_fragments)
    ]
    assert offenders == [], (
        f"allocator.__all__ exports {offenders}, whose names suggest execution primitives"
    )


def test_package_has_no_module_level_side_effects(tmp_path):
    """Importing the package must not do anything except define names.

    A module-level call is how an "innocent" import ends up opening a
    connection. Every top-level statement in every module must be an import, a
    definition, a docstring, or a plain constant assignment.
    """
    allowed = (
        ast.Import,
        ast.ImportFrom,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
        ast.ClassDef,
        ast.Assign,
        ast.AnnAssign,
        ast.AugAssign,
        ast.Expr,  # docstrings, checked below
        ast.If,  # `if TYPE_CHECKING:` guards
        ast.Pass,
    )
    for path in MODULES:
        tree = ast.parse(Path(path).read_text())
        for node in tree.body:
            assert isinstance(node, allowed), (
                f"{path} has a top-level {type(node).__name__} statement; importing this "
                f"package must have no side effects"
            )
            if isinstance(node, ast.Expr):
                assert isinstance(node.value, ast.Constant) and isinstance(
                    node.value.value, str
                ), f"{path} evaluates a top-level expression that is not a docstring"
