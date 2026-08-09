"""The real-data gate, callable from module scope by the tests that need it.

Kept out of ``conftest.py`` deliberately: a skip or an import error raised
while loading a conftest takes down collection for the entire directory, so
the always-running honesty checks in ``test_harness_selftest.py`` would
vanish along with the real-data tests — and a missing optional dependency
would read as a red CI run rather than a skip.

``pyarrow`` is not in ``requirements-core``/``requirements-dev`` (D-031), so
these gates fire in CI. Same pattern as ``tests/calibration/conftest.py``,
one directory level safer.
"""
from __future__ import annotations

import pytest


def require_real_fixtures() -> None:
    """Skip the CALLING MODULE unless the parquet reader and fixtures exist."""
    pytest.importorskip(
        "pyarrow", reason="pyarrow is not in requirements-dev (D-031); real-data tests skip"
    )
    from costs.calibrate_io import DEFAULT_FIXTURES_DIR

    if not DEFAULT_FIXTURES_DIR.exists():
        pytest.skip(
            f"fixtures/real/ not present at {DEFAULT_FIXTURES_DIR}",
            allow_module_level=True,
        )
