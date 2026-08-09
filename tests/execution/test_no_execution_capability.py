"""``execution/`` simulates. It cannot reach a venue, and it cannot hold a key.

CLAUDE.md's hard safety invariants say no live-trading flag, no exchange
credentials, no network. This package is the one place in the repo whose whole
job is "act on a permission to trade", so the claim needs enforcing here rather
than asserting.

Three independent guards, each paired with a planted-violation test that proves
it can actually fail — a guard that cannot fail is a comment:

1. **Source scans.** Deliberately crude substring checks over every module, for
   network/subprocess calls, order-transmission calls, credential-shaped names,
   environment lookups, and live-trading flags. Crude and running on every
   commit beats clever and hard to trust; the realistic failure is somebody
   adding an exchange client, and a substring finds that.

2. **A structural check on every class.** No dataclass field, constructor
   parameter, slot or class attribute anywhere in the package has a
   credential-shaped name. This is the charter's "structurally unable to hold
   an API key": not "we do not populate one", but "there is no such field".

3. **A runtime check on the adapter.** ``PaperExecutionAdapter`` declares
   ``__slots__``, so ``adapter.api_key = ...`` raises ``AttributeError``. An
   attribute cannot be bolted on at runtime either.

This mirrors ``tests/village/test_no_execution_capability.py`` (the defensive
half) and ``tests/mission_control/test_readonly_guard.py`` (the read-only UI
layer). Same shape of guard, third time.
"""
from __future__ import annotations

import dataclasses
import importlib
import inspect
import io
import tokenize
from pathlib import Path

import pytest

PACKAGE = Path("execution")

#: Discovered, not listed: a hand-written list only guards the files somebody
#: remembered to add.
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
    "__import__",
)

#: Anything that reads as transmitting an order to a venue. This package's own
#: verb is ``submit``, which judges and simulates; none of these appear.
ORDER_TOKENS = (
    "place_order",
    "send_order",
    "route_order",
    "post_order",
    "transmit_order",
    "exchange_client",
    "rest_client",
    "private_endpoint",
)

#: Anything credential-shaped, in any casing, plus the environment lookups that
#: are how a key usually arrives without ever being written down.
CREDENTIAL_TOKENS = (
    "api_key",
    "apikey",
    "api_secret",
    "secret",
    "passphrase",
    "password",
    "private_key",
    "credential",
    "access_token",
    "bearer",
    "hmac",
    "os.environ",
    "getenv",
    "dotenv",
    "load_dotenv",
    "Authorization",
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
    "is_live = True",
)

#: Words that make an identifier read as somewhere a credential could live.
CREDENTIAL_WORDS = (
    "key",
    "secret",
    "token",
    "credential",
    "password",
    "passphrase",
    "auth",
)


def code_only(source: str) -> str:
    """Strip comments and docstrings, leaving the code the module executes.

    The scans run over this rather than over raw source, for a reason worth
    stating: this package's docstrings *describe* the things it must not do
    ("no ``api_key``", "no ``enable_live``"), and a guard that fired on its own
    documentation would force the documentation to be vague. The guard measures
    behaviour; the prose is free to be explicit about what the behaviour is not.

    The stripping is deliberately narrow — comments, and triple-quoted strings
    only. A short string literal survives, so a credential smuggled in as
    ``"api_key"`` is still caught. The one thing this cannot see is a
    credential hidden inside a triple-quoted string, which is not a realistic
    accident and is covered by review.
    """
    lines = source.splitlines(keepends=False)
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        stripped = token.type == tokenize.COMMENT or (
            token.type == tokenize.STRING
            and token.string.lstrip("rbfuRBFU")[:3] in ('"""', "'''")
        )
        if not stripped:
            continue
        (srow, scol), (erow, ecol) = token.start, token.end
        for row in range(srow - 1, erow):
            line = lines[row]
            start = scol if row == srow - 1 else 0
            end = ecol if row == erow - 1 else len(line)
            # Blanked in place rather than deleted: the surrounding code keeps
            # its exact layout, so a multi-token phrase like "import requests"
            # still reads as one substring to the scan.
            lines[row] = line[:start] + " " * (end - start) + line[end:]
    return "\n".join(lines)


def _hits(source: str, tokens) -> "list[str]":
    return [token for token in tokens if token in source]


def test_the_scan_covers_the_whole_package():
    """If the package moves or the glob breaks, fail loudly rather than
    silently guarding nothing."""
    assert len(MODULES) >= 6, f"expected the full package, found {MODULES}"
    for expected in ("paper.py", "books.py", "positions.py", "protocol.py", "messages.py"):
        assert any(module.endswith(expected) for module in MODULES), expected


@pytest.mark.parametrize("path", MODULES)
@pytest.mark.parametrize(
    "tokens,label",
    [
        pytest.param(NETWORK_TOKENS, "network/subprocess", id="network"),
        pytest.param(ORDER_TOKENS, "order transmission", id="orders"),
        pytest.param(CREDENTIAL_TOKENS, "credential or environment", id="credentials"),
        pytest.param(LIVE_FLAG_TOKENS, "live-trading flag", id="live_flag"),
    ],
)
def test_no_module_contains_forbidden_calls(path, tokens, label):
    source = code_only(Path(path).read_text(encoding="utf-8"))

    assert _hits(source, tokens) == [], f"{path} must contain no {label} references"


@pytest.mark.parametrize(
    "planted,tokens",
    [
        pytest.param("\nimport requests\n", NETWORK_TOKENS, id="network"),
        pytest.param("\n_client.place_order(qty=1)\n", ORDER_TOKENS, id="orders"),
        pytest.param("\nself._api_key = os.environ['K']\n", CREDENTIAL_TOKENS, id="credentials"),
        pytest.param("\nlive_trading = True\n", LIVE_FLAG_TOKENS, id="live_flag"),
    ],
)
def test_the_scan_bites_on_a_planted_violation(tmp_path, planted, tokens):
    """Prove each scan can fail. The doctored source is written to a scratch
    file; the committed module is never touched."""
    real_source = Path("execution/paper.py").read_text(encoding="utf-8")
    planted_file = tmp_path / "paper.py"
    planted_file.write_text(real_source + planted, encoding="utf-8")

    assert _hits(code_only(planted_file.read_text(encoding="utf-8")), tokens) != []


def test_the_stripper_removes_prose_without_removing_code():
    """The one thing ``code_only`` must not do is hide a real violation.

    Same token, once in a docstring and once in code: the first is invisible to
    the scan, the second is not. If the stripper ever became greedy enough to
    swallow the second, every scan above would silently stop guarding.
    """
    prose = code_only('"""This module has no api_key anywhere."""\nx = 1\n')
    code = code_only('"""Nothing to see."""\napi_key = "abc"\n')

    assert _hits(prose, CREDENTIAL_TOKENS) == []
    assert _hits(code, CREDENTIAL_TOKENS) == ["api_key"]


# ------------------------------------------------------ the structural checks


def _package_classes():
    """Every class DEFINED in this package (imported ones are somebody else's
    contract, and are guarded by their own package's tests)."""
    found = []
    for path in MODULES:
        module_name = path[: -len(".py")].replace("/", ".")
        module = importlib.import_module(module_name)
        for name, obj in inspect.getmembers(module, inspect.isclass):
            if getattr(obj, "__module__", "") == module_name:
                found.append((module_name, name, obj))
    return found


def _identifiers(cls) -> "list[str]":
    names = list(getattr(cls, "__slots__", ()) or ())
    names += [field.name for field in dataclasses.fields(cls)] if dataclasses.is_dataclass(cls) else []
    names += [name for name in vars(cls) if not name.startswith("__")]
    try:
        names += list(inspect.signature(cls.__init__).parameters)
    except (TypeError, ValueError):  # pragma: no cover - builtins have no signature
        pass
    return names


def test_the_class_scan_found_the_classes_it_is_supposed_to_guard():
    names = {name for _, name, _ in _package_classes()}

    assert {"PaperExecutionAdapter", "PositionBook", "RecordedBookSource", "ExecutionOrder"} <= names


@pytest.mark.parametrize("module_name,class_name,cls", _package_classes(), ids=lambda p: str(p))
def test_no_class_has_anywhere_to_put_a_credential(module_name, class_name, cls):
    """The charter's structural claim: not "we leave the key field empty", but
    "there is no key field". A future live adapter has to ADD one under review
    rather than inherit a blank this package left for it."""
    offenders = [
        name
        for name in _identifiers(cls)
        for word in CREDENTIAL_WORDS
        if word in name.lower()
    ]

    assert offenders == [], f"{module_name}.{class_name} exposes {offenders}"


def test_the_class_scan_bites_on_a_planted_field():
    """Prove the structural check can fail, on a throwaway class."""

    @dataclasses.dataclass
    class _Doctored:
        api_key: str = ""

    offenders = [
        name
        for name in _identifiers(_Doctored)
        for word in CREDENTIAL_WORDS
        if word in name.lower()
    ]

    assert offenders != []


def test_the_adapter_cannot_grow_a_credential_at_runtime(adapter):
    """``__slots__`` makes the object structurally closed. Without it, "no key
    field" would be true of the source and false of the running process."""
    assert hasattr(type(adapter), "__slots__")

    with pytest.raises(AttributeError):
        adapter.api_key = "not-a-real-key"
    with pytest.raises(AttributeError):
        adapter.session = object()


def test_the_protocol_declares_no_connection_or_credential_step():
    """A protocol that declares ``connect()`` says every adapter has a
    connection, and the first thing a live adapter would do is fill it in."""
    from execution.protocol import ExecutionAdapter

    declared = {name for name in dir(ExecutionAdapter) if not name.startswith("_")}

    assert declared == {"submit", "cancel", "positions", "fills", "venue"}


def test_the_package_imports_nothing_outside_its_reviewed_dependencies():
    """A new third-party import here is a new way for this package to reach the
    world, and should be a deliberate, reviewed change rather than a quiet one.

    ``pandas`` is here because the recorded-book path is a DataFrame path; the
    project's own packages are here because reusing the Arena's accounting and
    the cost stack's book walk is the point (D-005, SPEC §6).
    """
    allowed_third_party = {"pandas"}
    project_packages = {"arena", "costs", "cornucopia", "execution", "village"}
    stdlib_prefixes = {
        "__future__",
        "dataclasses",
        "datetime",
        "itertools",
        "math",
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

    unexpected = imported - stdlib_prefixes - allowed_third_party - project_packages

    assert unexpected == set(), f"unreviewed imports in execution/: {sorted(unexpected)}"


def test_the_only_adapter_in_the_package_is_the_paper_one():
    """The live adapter is not this track's work and has no operator approval.
    If one ever lands here, this test is the thing that says so out loud."""
    adapters = [
        f"{module}.{name}"
        for module, name, cls in _package_classes()
        if name.endswith("Adapter") and name != "ExecutionAdapter"
    ]

    assert adapters == ["execution.paper.PaperExecutionAdapter"]
