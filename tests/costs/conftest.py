"""Shared fixtures for the cost-stack tests.

Two kinds of data, per the code standards ("tests for every statistic against
synthetic cases with known answers"):

* tiny hand-built frames (``tests/costs/frames.py``) where every expected
  number is computable on paper — these carry the assertions;
* frames from ``tools/synth_market_data.py`` (Track E) — these carry the
  schema-contract and smoke coverage. Never live data.
"""
from __future__ import annotations

import pandas as pd
import pytest

from tests.costs.frames import simple_book_frame


@pytest.fixture
def simple_book() -> pd.DataFrame:
    return simple_book_frame()
