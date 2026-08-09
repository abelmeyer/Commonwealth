"""Shared synthetic PIT-frame builders for the factors test suite."""
from __future__ import annotations

from typing import Iterable, Tuple

import pandas as pd

EVAL_TS = pd.Timestamp("2026-01-02T00:00:00", tz="UTC")


def pit_frame(offsets_and_values: Iterable[Tuple[pd.Timedelta, float]],
              *, base: pd.Timestamp = EVAL_TS) -> pd.DataFrame:
    """Build a valid PIT frame: known_ts == event_ts == base + offset.

    ``offsets_and_values`` need not be pre-sorted -- callers exercise that
    the timeseries layer sorts for them.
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


def regular_price_frame(prices, *, freq: pd.Timedelta, start: pd.Timestamp) -> pd.DataFrame:
    """A price PIT frame sampled every ``freq`` starting at ``start``."""
    ts = [start + i * freq for i in range(len(prices))]
    return pd.DataFrame({"known_ts": ts, "event_ts": ts, "value": list(prices)})
