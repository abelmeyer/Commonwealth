"""observatory.timeseries: the two-timestamp contract for PIT input frames."""
from __future__ import annotations

import pandas as pd
import pytest

from observatory.timeseries import (
    TwoTimestampViolation,
    as_of,
    latest_value,
    trailing_window,
    validate_pit_frame,
)

BASE = pd.Timestamp("2026-01-02T00:00:00", tz="UTC")


def _frame(rows):
    known_ts, event_ts, value = zip(*rows)
    return pd.DataFrame({"known_ts": known_ts, "event_ts": event_ts, "value": value})


def test_missing_column_rejected():
    df = pd.DataFrame({"known_ts": [BASE], "value": [1.0]})
    with pytest.raises(ValueError, match="missing required column"):
        validate_pit_frame(df)


def test_tz_naive_rejected():
    naive = pd.Timestamp("2026-01-02T00:00:00")
    df = _frame([(naive, naive, 1.0)])
    with pytest.raises(ValueError, match="tz-aware"):
        validate_pit_frame(df)


def test_known_before_event_rejected():
    known = BASE
    event = BASE + pd.Timedelta(seconds=1)  # claims we knew it 1s before it happened
    df = _frame([(known, event, 1.0)])
    with pytest.raises(TwoTimestampViolation, match="known_ts < event_ts"):
        validate_pit_frame(df)


def test_known_equal_or_after_event_is_fine():
    df = _frame(
        [
            (BASE, BASE, 1.0),
            (BASE + pd.Timedelta(seconds=1), BASE, 2.0),  # known strictly after event: fine
        ]
    )
    out = validate_pit_frame(df)
    assert list(out["value"]) == [1.0, 2.0]


def test_validate_sorts_by_known_ts():
    df = _frame(
        [
            (BASE + pd.Timedelta(hours=2), BASE + pd.Timedelta(hours=2), 3.0),
            (BASE, BASE, 1.0),
            (BASE + pd.Timedelta(hours=1), BASE + pd.Timedelta(hours=1), 2.0),
        ]
    )
    out = validate_pit_frame(df)
    assert list(out["value"]) == [1.0, 2.0, 3.0]


def test_as_of_excludes_future_known_ts():
    df = _frame(
        [
            (BASE - pd.Timedelta(hours=1), BASE - pd.Timedelta(hours=1), 1.0),
            (BASE, BASE, 2.0),
            (BASE + pd.Timedelta(hours=1), BASE + pd.Timedelta(hours=1), 3.0),
        ]
    )
    out = as_of(df, BASE)
    assert list(out["value"]) == [1.0, 2.0]


def test_as_of_requires_tz_aware_eval_ts():
    df = _frame([(BASE, BASE, 1.0)])
    with pytest.raises(ValueError, match="tz-aware"):
        as_of(df, pd.Timestamp("2026-01-02T00:00:00"))


def test_trailing_window_is_half_open():
    df = _frame(
        [
            (BASE - pd.Timedelta(hours=1), BASE - pd.Timedelta(hours=1), 1.0),  # excluded: at the edge
            (BASE - pd.Timedelta(minutes=30), BASE - pd.Timedelta(minutes=30), 2.0),
            (BASE, BASE, 3.0),  # included: the eval instant itself
        ]
    )
    out = trailing_window(df, BASE, pd.Timedelta(hours=1))
    assert list(out["value"]) == [2.0, 3.0]


def test_latest_value_empty_is_nan():
    df = _frame([(BASE + pd.Timedelta(hours=1), BASE + pd.Timedelta(hours=1), 1.0)])
    assert pd.isna(latest_value(df, BASE))


def test_latest_value_picks_most_recent_known():
    df = _frame(
        [
            (BASE - pd.Timedelta(hours=1), BASE - pd.Timedelta(hours=1), 1.0),
            (BASE, BASE, 2.0),
        ]
    )
    assert latest_value(df, BASE) == 2.0
