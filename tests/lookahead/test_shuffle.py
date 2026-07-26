"""Lookahead audit #2 — shuffle test (SPEC §5).

A strategy run on label-shuffled data must produce ~0 information coefficient;
a non-zero IC means the pipeline leaks. Activates in Phase 2 when a strategy /
IC harness exists; there is no strategy to shuffle-test yet.
"""
import pytest

pytest.skip(
    "Activates in Phase 2: no strategy / IC harness exists yet to shuffle-test.",
    allow_module_level=True,
)
