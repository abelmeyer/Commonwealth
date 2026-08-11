"""Session-wide safety nets for red-team pass II.

Two things every test in this package must be unable to do, because several of
them deliberately drive code paths whose whole point is that they touch the
outside world:

1. **No socket may open.** ``tests/redteam_ii/test_llmclients_live_gate.py``
   proves that a directly-constructed ``AnthropicClient`` reaches
   ``urllib.request.urlopen`` with the live flag off. That test must observe
   the call, not make it — so ``urlopen`` is replaced for the whole package and
   a test that wants to watch it installs its own spy on top.
2. **No write to the committed ``ledger/`` directory.** Same reason
   ``tests/llmclients/conftest.py`` guards it (60+ accidental rows once had to
   be reverted): the spend tests here drive ``record_usage`` on purpose.
"""
from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path
from typing import Dict

import pytest

from llmclients.config import DEFAULT_LEDGER_DIR


class NetworkAccessAttempted(AssertionError):
    """Raised instead of opening a socket from this test package."""


@pytest.fixture(autouse=True)
def _no_sockets(monkeypatch):
    def _refuse(*args, **kwargs):  # pragma: no cover - the point is that it never runs
        raise NetworkAccessAttempted(
            "a test in tests/redteam_ii reached urllib.request.urlopen for real"
        )

    monkeypatch.setattr(urllib.request, "urlopen", _refuse)


def _fingerprint(path: Path) -> "Dict[str, str]":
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
    assert _fingerprint(DEFAULT_LEDGER_DIR) == before, (
        "a test in tests/redteam_ii wrote to the committed ledger/ directory"
    )
