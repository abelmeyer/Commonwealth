"""Fixtures for the Track V calibration tests (D-096/D-098).

Real recorded Kraken data only enters the test suite here, gated behind
``pyarrow`` (parquet reader, not in requirements-core) and the presence of
``fixtures/real/`` itself — both skip cleanly rather than failing a checkout
that lacks either, matching the established pattern in
``tests/tools/test_archive_store.py``.
"""
from __future__ import annotations

import pytest

pytest.importorskip("pyarrow")

from costs.calibrate_io import DEFAULT_FIXTURES_DIR, SYMBOLS, load_recorded_frames  # noqa: E402

if not DEFAULT_FIXTURES_DIR.exists():
    pytest.skip(f"fixtures/real/ not present at {DEFAULT_FIXTURES_DIR}", allow_module_level=True)


@pytest.fixture(params=SYMBOLS)
def symbol(request) -> str:
    return request.param


@pytest.fixture
def real_frames(symbol):
    return load_recorded_frames(symbol)
