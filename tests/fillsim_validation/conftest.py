"""Session-scoped fixtures for the real-data half of Track AY.

**Nothing importable-at-collection-time may fail here.** A ``conftest.py``
that raises — including via ``pytest.importorskip`` — aborts collection for
the WHOLE directory, which would take ``test_harness_selftest.py`` down with
it and turn a missing optional dependency into a red CI run rather than a
skip. That is not hypothetical: the first draft of this file did exactly
that. The ``pyarrow`` / fixture-presence gate therefore lives in
``gate.py``, called at module scope by the two real-data test modules only,
and every import that needs the parquet reader happens lazily inside a
fixture body.

The measurement is heavy — one full book reconstruction per recorded order,
~1,250 of them — so it is session-scoped and computed once.
"""
from __future__ import annotations

import pytest


@pytest.fixture(scope="session")
def real_frames():
    """{symbol: (book_df, trades_df)} straight off the committed parquet."""
    from costs.calibrate_io import SYMBOLS, load_recorded_frames

    return {symbol: load_recorded_frames(symbol) for symbol in SYMBOLS}


@pytest.fixture(scope="session")
def measured(real_frames):
    """{symbol: per-sweep measurement frame} — the expensive step, done once."""
    from tests.fillsim_validation import harness as H

    return {
        symbol: H.measure(book_df, trades_df)
        for symbol, (book_df, trades_df) in real_frames.items()
    }


@pytest.fixture(scope="session")
def reports(measured):
    """{symbol: SymbolReport}."""
    from tests.fillsim_validation import harness as H

    return {symbol: H.summarize(symbol, frame) for symbol, frame in measured.items()}
