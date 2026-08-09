"""Session-wide safety net: nothing in ``tests/llmclients`` may write to the
real, git-tracked ``ledger/`` directory.

``AnthropicClientConfig`` defaults ``ledger_dir`` to that path (so a
live-enabled production client writes real spend there), which means any
test that builds a client without overriding ``ledger_dir`` would silently
mutate a committed file. This fixture catches that regression by failing
the test, rather than relying on every test author remembering to pass a
``tmp_path`` — the same class of bug that produced 60+ accidental rows in
``ledger/2026-08.md`` during this track's own development and had to be
reverted.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Dict

import pytest

from llmclients.config import DEFAULT_LEDGER_DIR


def _fingerprint(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}
    return {
        str(child.relative_to(path)): hashlib.sha256(child.read_bytes()).hexdigest()
        for child in sorted(path.rglob("*"))
        if child.is_file()
    }


@pytest.fixture(autouse=True)
def _real_ledger_directory_is_untouched():
    before = _fingerprint(DEFAULT_LEDGER_DIR)
    yield
    after = _fingerprint(DEFAULT_LEDGER_DIR)
    assert after == before, (
        "a test in tests/llmclients wrote to the real ledger/ directory — "
        "every AnthropicClient built in a test must pass an explicit "
        "ledger_dir pointing at a temp directory, never the config default"
    )
