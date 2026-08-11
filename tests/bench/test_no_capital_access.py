"""``bench/`` observes and proposes. It cannot trade, kill, or hold a key.

CLAUDE.md's hard invariants and D-098 between them say four things about this
package, and asserting them is easy while building them is not. So each is a
scan or a structural check paired with a **planted-violation test that proves
it can fail** — a guard that cannot fail is a comment.

1. **No way off this machine, and nowhere to put a credential.** Same scans as
   ``tests/execution/test_no_execution_capability.py`` and
   ``tests/village/test_no_execution_capability.py``, third and fourth time.
2. **No second route to the market.** The only thing here that reaches an
   adapter is ``ShadowRunner``, and the adapter it accepts is the paper one by
   type. There is no other ``submit`` call in the package.
3. **No transition, ever.** ``lifecycle.states.transition`` APPLIES a lifecycle
   step; ``is_legal_transition`` only checks one. This package imports the
   second and never the first, and no object here carries a mutable status.
4. **Nothing writes except the append-only journal, through
   ``village.ledger``.** No ``open``, no ``write``, no CSV, no delete. A
   package that could write a shadow record any other way could write one that
   is not append-only.
"""
from __future__ import annotations

import dataclasses
import importlib
import inspect
import io
import re
import tokenize
from pathlib import Path

import pytest

PACKAGE = Path("bench")

#: Discovered, not listed: a hand-written list only guards the files somebody
#: remembered to add.
MODULES = tuple(sorted(str(p) for p in PACKAGE.rglob("*.py")))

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
    "xmlrpc",
    "import subprocess",
    "os.system",
    "os.popen",
    "os.exec",
    "__import__",
)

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

#: Applying a lifecycle step, writing a manifest, or moving capital. The Bench
#: produces documents; every one of these would make it produce consequences.
DISPOSITION_TOKENS = (
    "states.transition(",
    "from lifecycle.states import transition",
    "import transition",
    "def apply_exit",
    "def apply_proposal",
    "def kill_tribute",
    "def promote",
    "def demote",
    "set_status",
    "update_status",
    "allocate(",
    "place(",
)

#: Anything that writes outside ``village.ledger``'s single O_APPEND path.
WRITE_TOKENS = (
    "open(",
    ".write(",
    "write_text",
    "write_bytes",
    "to_csv",
    "to_parquet",
    "to_json",
    "shutil",
    "unlink",
    "os.remove",
    "os.rename",
    "mkdir",
)

CREDENTIAL_WORDS = ("key", "secret", "token", "credential", "password", "passphrase", "auth")


def code_only(source: str) -> str:
    """Strip comments and docstrings, leaving the code the module executes.

    The scans run over this rather than raw source because this package's
    docstrings *describe* what it must not do ("no ``enable_live``", "nothing
    here transitions anything"), and a guard that fired on its own
    documentation would force the documentation to be vague. The stripping is
    narrow — comments and triple-quoted strings only — so a short string
    literal survives and a credential smuggled in as ``"api_key"`` is caught.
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
            lines[row] = line[:start] + " " * (end - start) + line[end:]
    return "\n".join(lines)


def _hits(source: str, tokens) -> "list[str]":
    return [token for token in tokens if token in source]


def test_the_scan_covers_the_whole_package():
    """If the package moves or the glob breaks, fail loudly rather than
    silently guarding nothing."""
    assert len(MODULES) >= 8, f"expected the full package, found {MODULES}"
    for expected in (
        "shadow.py",
        "records.py",
        "journal.py",
        "performance.py",
        "exit.py",
        "report.py",
        "clock.py",
    ):
        assert any(module.endswith(expected) for module in MODULES), expected


@pytest.mark.parametrize("path", MODULES)
@pytest.mark.parametrize(
    "tokens,label",
    [
        pytest.param(NETWORK_TOKENS, "network/subprocess", id="network"),
        pytest.param(ORDER_TOKENS, "order transmission", id="orders"),
        pytest.param(CREDENTIAL_TOKENS, "credential or environment", id="credentials"),
        pytest.param(LIVE_FLAG_TOKENS, "live-trading flag", id="live_flag"),
        pytest.param(DISPOSITION_TOKENS, "lifecycle disposition", id="disposition"),
        pytest.param(WRITE_TOKENS, "direct file write", id="writes"),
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
        pytest.param(
            "\nfrom lifecycle.states import transition\n", DISPOSITION_TOKENS, id="disposition"
        ),
        pytest.param("\nPath('x').write_text('y')\n", WRITE_TOKENS, id="writes"),
    ],
)
def test_the_scan_bites_on_a_planted_violation(tmp_path, planted, tokens):
    """Prove each scan can fail. The doctored source is written to a scratch
    file; the committed module is never touched."""
    real_source = Path("bench/shadow.py").read_text(encoding="utf-8")
    planted_file = tmp_path / "shadow.py"
    planted_file.write_text(real_source + planted, encoding="utf-8")

    assert _hits(code_only(planted_file.read_text(encoding="utf-8")), tokens) != []


def test_the_stripper_removes_prose_without_removing_code():
    prose = code_only('"""This module never calls place_order."""\nx = 1\n')
    code = code_only('"""Nothing to see."""\nplace_order()\n')

    assert _hits(prose, ORDER_TOKENS) == []
    assert _hits(code, ORDER_TOKENS) == ["place_order"]


# ------------------------------------------------------ the structural checks


def _package_classes():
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
    names += (
        [field.name for field in dataclasses.fields(cls)] if dataclasses.is_dataclass(cls) else []
    )
    names += [name for name in vars(cls) if not name.startswith("__")]
    try:
        names += list(inspect.signature(cls.__init__).parameters)
    except (TypeError, ValueError):  # pragma: no cover - builtins have no signature
        pass
    return names


def test_the_class_scan_found_the_classes_it_is_supposed_to_guard():
    names = {name for _, name, _ in _package_classes()}

    assert {"ShadowRunner", "ShadowDay", "ShadowJournal", "ExitPolicy", "ExitProposal"} <= names


@pytest.mark.parametrize("module_name,class_name,cls", _package_classes(), ids=lambda p: str(p))
def test_no_class_has_anywhere_to_put_a_credential(module_name, class_name, cls):
    offenders = [
        name for name in _identifiers(cls) for word in CREDENTIAL_WORDS if word in name.lower()
    ]

    assert offenders == [], f"{module_name}.{class_name} exposes {offenders}"


def test_the_class_scan_bites_on_a_planted_field():
    @dataclasses.dataclass
    class _Doctored:
        api_key: str = ""

    offenders = [
        name for name in _identifiers(_Doctored) for word in CREDENTIAL_WORDS if word in name.lower()
    ]

    assert offenders != []


def test_the_only_thing_that_reaches_an_adapter_is_the_runner():
    """One route to the market. A second ``.submit(`` anywhere in the package
    would be a path that did not have to be a ``PaperExecutionAdapter``."""
    callers = [
        path
        for path in MODULES
        if ".submit(" in code_only(Path(path).read_text(encoding="utf-8"))
    ]

    assert callers == ["bench/shadow.py"]


def test_no_object_in_the_package_carries_a_mutable_tribute_status():
    """A status field is a status somebody will set. The proposal names a
    *target* status and the tribute's real one lives in its manifest, which this
    package never touches."""
    from bench.exit import ExitProposal

    fields = {field.name for field in dataclasses.fields(ExitProposal)}

    assert "status" not in fields
    assert {"from_status", "to_status"} <= fields
    assert not hasattr(ExitProposal, "apply")


def test_the_runners_public_surface_is_observation_only():
    from bench.shadow import ShadowRunner

    public = {name for name in dir(ShadowRunner) if not name.startswith("_")}

    assert public == {"run", "finalize", "preview_open_day", "tribute_id", "pod_id", "open_date"}


def test_the_package_imports_nothing_outside_its_reviewed_dependencies():
    """A new import here is a new way for the Bench to reach something, and
    should be a deliberate, reviewed change.

    There is no third-party dependency at all: the runner works in plain Python
    over objects the Arena and the execution layer hand it, so nothing in this
    package can be broken by a wheel-availability problem (D-088's skipped-suite
    failure mode cannot happen here).
    """
    project_packages = {"arena", "bench", "execution", "lifecycle", "village"}
    stdlib_prefixes = {
        "__future__",
        "collections",
        "dataclasses",
        "datetime",
        "math",
        "pathlib",
        "typing",
    }

    imported = set()
    for path in MODULES:
        for line in code_only(Path(path).read_text(encoding="utf-8")).splitlines():
            line = line.strip()
            if line.startswith("import "):
                imported.add(line[len("import ") :].split()[0].split(".")[0])
            elif line.startswith("from ") and " import " in line:
                imported.add(line[len("from ") :].split()[0].split(".")[0])

    unexpected = imported - stdlib_prefixes - project_packages

    assert unexpected == set(), f"unreviewed imports in bench/: {sorted(unexpected)}"


def test_the_journal_writes_only_through_the_audit_ledger():
    """``village.ledger`` is the one append-only writer in the repo, and its
    O_APPEND-only property is enforced by its own package's tests. Writing a
    shadow record any other way would be writing one that is merely *usually*
    appended to."""
    source = code_only(Path("bench/journal.py").read_text(encoding="utf-8"))

    assert "self._ledger.append(" in source
    assert _hits(source, WRITE_TOKENS) == []


# ----------------------------------------------- no reach into private state


#: ``root.…._private`` where ``root`` is anything other than a bare ``self``.
#: ``self._day`` is this package's own state; ``adapter._positions`` is another
#: package's, reached around its public surface.
PRIVATE_REACH_RE = re.compile(
    r"(?<![\w.])([A-Za-z_][A-Za-z0-9_]*)((?:\.[A-Za-z_][A-Za-z0-9_]*)*)\._([A-Za-z][A-Za-z0-9_]*)"
)


def _private_reaches(source: str) -> "list[str]":
    return [
        match.group(0)
        for match in PRIVATE_REACH_RE.finditer(source)
        if match.group(1) != "self" or match.group(2)
    ]


@pytest.mark.parametrize("path", MODULES)
def test_no_module_reaches_into_another_objects_private_state(path):
    """Turning-point C6, closing the exception D-113 recorded.

    ``bench.shadow`` used to read ``adapter._positions`` and
    ``position_book._portfolio`` to prove the stack shares one accounting path.
    The identity check was right and it failed closed, but it was asserted
    against a private name: ``execution`` could rename either attribute without
    any signal that a caller depended on it, and the coupling was invisible
    from the ``execution`` side. Both are now public accessors
    (``PaperExecutionAdapter.position_book``, ``PositionBook.portfolio``), and
    this scan is what stops the reach coming back — here or in any other module
    of the package.
    """
    source = code_only(Path(path).read_text(encoding="utf-8"))

    assert _private_reaches(source) == [], (
        f"{path} reaches into private state; if it needs something, the object that owns "
        "it should expose it publicly (C6)"
    )


@pytest.mark.parametrize(
    "planted",
    [
        pytest.param("\nledger = adapter._positions\n", id="foreign_object"),
        pytest.param("\nledger = self._adapter._positions\n", id="through_own_attribute"),
        pytest.param("\nledger = position_book._portfolio\n", id="the_original_C6_reach"),
    ],
)
def test_the_private_reach_scan_bites_on_a_planted_violation(tmp_path, planted):
    """Including the exact two lines this task removed — a guard that cannot
    fail is a comment."""
    real_source = Path("bench/shadow.py").read_text(encoding="utf-8")
    planted_file = tmp_path / "shadow.py"
    planted_file.write_text(real_source + planted, encoding="utf-8")

    assert _private_reaches(code_only(planted_file.read_text(encoding="utf-8"))) != []


def test_the_private_reach_scan_does_not_fire_on_the_packages_own_state():
    """``self._x`` and ``self._x.public`` are this package's own business; a scan
    that flagged them would be unusable and would be turned off."""
    assert _private_reaches("self._day = None\nx = self._day.date\n") == []
