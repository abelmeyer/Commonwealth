"""Shared synthetic PIT-frame builders for the Observatory test suite."""
from __future__ import annotations

from typing import Iterable, Tuple

import pandas as pd

EVAL_TS = pd.Timestamp("2026-01-02T00:00:00", tz="UTC")


def pit_frame(offsets_and_values: Iterable[Tuple[pd.Timedelta, float]],
              *, base: pd.Timestamp = EVAL_TS) -> pd.DataFrame:
    """Build a valid PIT frame: known_ts == event_ts == base + offset.

    ``offsets_and_values`` need not be pre-sorted -- callers exercise that
    the engine/timeseries layer sorts for them.
    """
    rows = list(offsets_and_values)
    if not rows:
        return pd.DataFrame(
            {
                "known_ts": pd.Series([], dtype="datetime64[ns, UTC]"),
                "event_ts": pd.Series([], dtype="datetime64[ns, UTC]"),
                "value": pd.Series([], dtype="float64"),
            }
        )
    known_ts = [base + offset for offset, _ in rows]
    values = [v for _, v in rows]
    return pd.DataFrame({"known_ts": known_ts, "event_ts": known_ts, "value": values})


def hourly_flat(start_hours_back: int, end_hours_back: int, value: float,
                 *, base: pd.Timestamp = EVAL_TS) -> list:
    """(offset, value) pairs hourly from -start_hours_back to -end_hours_back inclusive."""
    return [
        (pd.Timedelta(hours=-h), value)
        for h in range(start_hours_back, end_hours_back - 1, -1)
    ]
