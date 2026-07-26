"""Lookahead audit #1 — future-NaN test (SPEC §5).

Set all data with ``known_ts > t`` to NaN and assert every feature value at ``t``
is unchanged. This proves no feature reaches into the future through the
pipeline. It activates in Phase 1 when the first feature transforms exist; there
is nothing to audit yet (the recorder only stores raw data, it computes no
features).
"""
import pytest

pytest.skip(
    "Activates in Phase 1: no feature transforms exist yet to audit (recorder is raw ingestion).",
    allow_module_level=True,
)
