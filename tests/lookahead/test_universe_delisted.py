"""Lookahead audit #3 — universe / survivorship test (SPEC §5).

Assert ``universe(asof)`` contains delisted names for a historical ``asof`` date,
so backtests are not silently survivorship-biased. Activates in Phase 1 when the
point-in-time universe functions exist (primarily D2 equities; D1 also gets a
PIT universe). No universe function exists yet.
"""
import pytest

pytest.skip(
    "Activates in Phase 1: point-in-time universe functions (incl. delisted) do not exist yet.",
    allow_module_level=True,
)
