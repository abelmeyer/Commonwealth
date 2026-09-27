"""One door to R2 (D-194 §1, §4): tools/r2_budget.py is the only code that may
build an S3/R2 client, and every workflow holding the R2 secrets queues on
`concurrency: group: r2`.

Why a test and not a convention: Cloudflare has no spending cap, so the caps in
tools/r2_budget.py are the operator's only guarantee that R2 never bills them.
A second client anywhere — a boto3 call in an export script, `aws s3 cp` or
`rclone` in a workflow, pyarrow's S3FileSystem on an `s3://` path — would
upload, list and read without being counted, and the guarantee would be void.

If this test failed on your change, the fix is always the same: route the call
through the budgeted client instead of talking to R2 yourself —

    from tools.r2_budget import BudgetedR2
    with BudgetedR2.from_env() as r2:        # reads the R2_* env vars itself
        r2.put_bytes(key, data)              # ≤ 100 MB, one PutObject
        r2.get_bytes(key); r2.head(key); r2.list(prefix); r2.delete(key)

and in the workflow: `pip install -r requirements-r2.txt`, pass the four
`secrets.R2_*` as env, and declare at the top level

    concurrency:
      group: r2
      cancel-in-progress: false
"""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DOOR = "tools/r2_budget.py"
# The door itself and its own tests (which name boto3 to test it).
EXEMPT = {DOOR, "tests/tools/test_r2_single_door.py", "tests/tools/test_r2_budget.py",
          "tests/tools/test_r2_boto3.py"}

FORBIDDEN_MODULES = {"boto3", "botocore", "boto", "aioboto3", "aiobotocore", "s3fs",
                     "minio", "obstore", "cloudpathlib", "s3transfer"}
# Credentials may be read only by the door (workflows pass them as env).
CREDENTIAL_NAMES = re.compile(r"\bR2_(ACCOUNT_ID|ACCESS_KEY_ID|SECRET_ACCESS_KEY)\b")
TEXT_PATTERNS = [
    (re.compile(r"\b(boto3|botocore|aioboto3|aiobotocore|s3fs|s3transfer)\b"), "an S3 client library"),
    (re.compile(r"\brclone\b"), "rclone"),
    (re.compile(r"\baws\s+s3(api)?\b"), "the aws CLI"),
    (re.compile(r"r2\.cloudflarestorage\.com"), "the R2 endpoint"),
    (re.compile(r"\bs3://"), "an s3:// URL"),
    (re.compile(r"\bS3FileSystem\b"), "pyarrow/fsspec S3FileSystem"),
]
PY_STRING_PATTERNS = [
    (re.compile(r"r2\.cloudflarestorage\.com"), "the R2 endpoint"),
    (re.compile(r"\bs3://"), "an s3:// URL"),
    (re.compile(r"^\s*(rclone|aws\s+s3(api)?)\b"), "a shell-out to rclone / the aws CLI"),
]

FIX = (
    "D-194: tools/r2_budget.py is the ONLY door to Cloudflare R2 — the free-tier caps live "
    "there and nowhere else. Replace this with the budgeted client:\n"
    "    from tools.r2_budget import BudgetedR2\n"
    "    with BudgetedR2.from_env() as r2:\n"
    "        r2.put_bytes(key, data)   # also get_bytes / head / list / delete\n"
    "and remove the direct client, library, CLI or endpoint reference. "
    "See tests/tools/test_r2_single_door.py's docstring and docs/runbook.md "
    "'Cloudflare R2 stays free (D-194)'."
)


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        names = out.splitlines()
    except (OSError, subprocess.CalledProcessError):
        names = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if ".git" not in p.parts]
    return [n for n in names if (ROOT / n).is_file()]


def _suffix(name):
    return Path(name).suffix.lower()


def scanned(suffixes):
    return [n for n in tracked_files() if _suffix(n) in suffixes and n not in EXEMPT]


def py_violations(name, source):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found = []
    for node in ast.walk(tree):
        mods = []
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods = [node.module]
            if any(a.name == "S3FileSystem" for a in node.names):
                found.append((node.lineno, "imports S3FileSystem"))
        elif isinstance(node, ast.Call):
            fn = node.func
            fname = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if fname in ("import_module", "__import__") and node.args \
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                mods = [node.args[0].value]
            elif isinstance(fn, ast.Attribute) and fn.attr in ("client", "resource") and node.args \
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value == "s3":
                found.append((node.lineno, "constructs an S3 client (`.client('s3')`)"))
            # subprocess([...,"aws","s3",...]) / (["rclone", ...])
            for arg in node.args:
                if isinstance(arg, (ast.List, ast.Tuple)):
                    words = [e.value for e in arg.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                    if words[:1] == ["rclone"] or words[:2] in (["aws", "s3"], ["aws", "s3api"]):
                        found.append((node.lineno, f"shells out to {' '.join(words[:2])}"))
        for m in mods:
            if m.split(".")[0] in FORBIDDEN_MODULES:
                found.append((node.lineno, f"imports {m}"))
        if isinstance(node, (ast.Name, ast.Attribute)):
            ident = node.id if isinstance(node, ast.Name) else node.attr
            if ident == "S3FileSystem":
                found.append((node.lineno, "uses S3FileSystem"))
        # String literals in tests are fixtures, not calls (e.g. an s3:// URI
        # handed to a fake store); imports and client construction still count.
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and not name.startswith("tests/"):
            for rx, what in PY_STRING_PATTERNS:
                if rx.search(node.value):
                    found.append((node.lineno, f"names {what}"))
            if CREDENTIAL_NAMES.search(node.value):
                found.append((node.lineno, "reads an R2 credential (only tools/r2_budget.py may)"))
    return found


def text_violations(source):
    found = []
    for i, line in enumerate(source.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for rx, what in TEXT_PATTERNS:
            if rx.search(line):
                found.append((i, f"references {what}"))
    return found


def _report(violations):
    lines = [f"  {name}:{line}: {why}" for name, line, why in violations]
    return "R2 used outside the single door:\n" + "\n".join(lines) + "\n\n" + FIX


def test_the_door_exists_and_the_scan_sees_the_repo():
    assert (ROOT / DOOR).is_file()
    assert len(scanned({".py"})) > 100, "the scan found almost no files — it would pass by seeing nothing"
    assert scanned({".yml", ".yaml"}), "no workflow files seen"


def test_no_python_outside_the_door_talks_to_s3():
    bad = []
    for name in scanned({".py"}):
        for line, why in py_violations(name, (ROOT / name).read_text(encoding="utf-8", errors="replace")):
            bad.append((name, line, why))
    assert not bad, _report(bad)


def test_no_shell_or_workflow_talks_to_s3():
    bad = []
    for name in scanned({".sh", ".yml", ".yaml"}):
        for line, why in text_violations((ROOT / name).read_text(encoding="utf-8", errors="replace")):
            bad.append((name, line, why))
    assert not bad, _report(bad)


def test_s3_client_libraries_are_pinned_only_in_requirements_r2():
    bad = []
    for name in tracked_files():
        base = Path(name).name
        if not (base.startswith("requirements") and base.endswith(".txt")) or base == "requirements-r2.txt":
            continue
        for i, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
            pkg = re.split(r"[<>=!~\[;\s]", line.strip(), 1)[0].lower()
            if pkg in FORBIDDEN_MODULES:
                bad.append((name, i, f"pins {pkg} (only requirements-r2.txt may)"))
    assert not bad, _report(bad)


def _concurrency_group(doc):
    conc = doc.get("concurrency") if isinstance(doc, dict) else None
    if isinstance(conc, str):
        return conc
    if isinstance(conc, dict):
        return conc.get("group")
    return None


def test_every_workflow_with_r2_secrets_queues_on_group_r2():
    bad = []
    for name in tracked_files():
        if not name.startswith(".github/workflows/") or _suffix(name) not in (".yml", ".yaml"):
            continue
        text = (ROOT / name).read_text(encoding="utf-8")
        if not re.search(r"secrets\.R2_", text):
            continue
        group = _concurrency_group(yaml.safe_load(text))
        if group != "r2":
            bad.append((name, 1, f"holds secrets.R2_* but its top-level concurrency group is {group!r}"))
    assert not bad, (
        "\n".join(f"  {n}: {w}" for n, _, w in bad)
        + "\n\nD-194 §4: every workflow holding the R2 secrets must declare, at the top level,\n"
          "    concurrency:\n      group: r2\n      cancel-in-progress: false\n"
          "so two runs can never both pass the budget check (the ledger and the storage tally "
          "are read-modify-write).")


# --- the scanner itself, on known inputs ------------------------------------------
@pytest.mark.parametrize("src", [
    "import boto3",
    "from botocore.config import Config",
    "import s3fs",
    "importlib.import_module('boto3')",
    "session.client('s3')",
    "subprocess.run(['aws', 's3', 'cp', 'a', 'b'])",
    "subprocess.run(('rclone', 'copy'))",
    "from pyarrow.fs import S3FileSystem",
    "fs = pyarrow.fs.S3FileSystem()",
    "pd.read_parquet('s3://tape/x.parquet')",
    "url = f'https://{acct}.r2.cloudflarestorage.com'",
    "os.environ['R2_SECRET_ACCESS_KEY']",
])
def test_scanner_catches_python_bypasses(src):
    assert py_violations("x.py", src)


@pytest.mark.parametrize("src", [
    'FORBIDDEN = {"boto3", "openai"}',        # naming a library to forbid it
    "# we used to use boto3 here",
    "bucket = os.environ['R2_BUCKET']",
    "from tools.r2_budget import BudgetedR2",
])
def test_scanner_passes_innocent_python(src):
    assert not py_violations("x.py", src)


@pytest.mark.parametrize("src,hit", [
    ("run: aws s3 cp x s3://b/x", True),
    ("run: rclone copy a r2:b", True),
    ("run: pip install boto3", True),
    ("  # rclone is not used; see D-194", False),
    ("run: python3 -m tools.r2_budget usage", False),
])
def test_scanner_on_shell_and_yaml(src, hit):
    assert bool(text_violations(src)) is hit


def test_concurrency_parser():
    assert _concurrency_group(yaml.safe_load("concurrency:\n  group: r2\n")) == "r2"
    assert _concurrency_group(yaml.safe_load("concurrency: r2\n")) == "r2"
    assert _concurrency_group(yaml.safe_load("concurrency:\n  group: droplet\n")) == "droplet"
    assert _concurrency_group(yaml.safe_load("on: push\n")) is None
