"""factors.timeseries: the PIT contract every exposure function trusts."""
from __future__ import annotations

import math

import pandas as pd
import pytest

from factors.errors import TwoTimestampViolation
from factors.timeseries import as_of, bucketed_returns, trailing_window, validate_pit_frame

from .helpers import EVAL_TS, pit_frame


def test_validate_pit_frame_sorts_by_known_ts():
    df = pd.DataFrame({
        "known_ts": [EVAL_TS, EVAL_TS - pd.Timedelta(hours=1)],
        "event_ts": [EVAL_TS, EVAL_TS - pd.Timedelta(hours=1)],
        "value": [2.0, 1.0],
    })
    out = validate_pit_frame(df)
    assert list(out["value"]) == [1.0, 2.0]


def test_validate_pit_frame_rejects_missing_column():
    df = pd.DataFrame({"known_ts": [EVAL_TS], "value": [1.0]})
    with pytest.raises(ValueError, match="missing required column"):
        validate_pit_frame(df)


def test_validate_pit_frame_rejects_naive_timestamp():
    df = pd.DataFrame({
        "known_ts": [pd.Timestamp("2026-01-01")],
        "event_ts": [pd.Timestamp("2026-01-01")],
        "value": [1.0],
    })
    with pytest.raises(ValueError, match="tz-aware"):
        validate_pit_frame(df)


def test_validate_pit_frame_rejects_known_before_event():
    df = pd.DataFrame({
        "known_ts": [EVAL_TS - pd.Timedelta(hours=1)],
        "event_ts": [EVAL_TS],
        "value": [1.0],
    })
    with pytest.raises(TwoTimestampViolation):
        validate_pit_frame(df)


def test_as_of_excludes_future_known_ts():
    df = validate_pit_frame(pit_frame([
        (pd.Timedelta(hours=-1), 1.0),
        (pd.Timedelta(hours=1), 2.0),
    ]))
    out = as_of(df, EVAL_TS)
    assert list(out["value"]) == [1.0]


def test_trailing_window_bounds_are_exclusive_lower_inclusive_upper():
    df = validate_pit_frame(pit_frame([
        (pd.Timedelta(hours=-1), 1.0),  # exactly at eval_ts - window: excluded
        (pd.Timedelta(minutes=-59), 2.0),  # just inside: included
        (pd.Timedelta(hours=0), 3.0),  # at eval_ts: included
    ]))
    out = trailing_window(df, EVAL_TS, pd.Timedelta(hours=1))
    assert list(out["value"]) == [2.0, 3.0]


def test_bucketed_returns_matches_hand_computed_pct_change():
    # Two 1h buckets: [0..1h) -> last value 100, [1h..2h) -> last value 110.
    df = validate_pit_frame(pit_frame([
        (pd.Timedelta(minutes=-119), 95.0),
        (pd.Timedelta(minutes=-100), 100.0),
        (pd.Timedelta(minutes=-30), 110.0),
    ], base=EVAL_TS))
    got = bucketed_returns(df, EVAL_TS, pd.Timedelta(hours=3), pd.Timedelta(hours=1))
    assert len(got) == 1
    assert got.iloc[0] == pytest.approx(110.0 / 100.0 - 1.0)


def test_bucketed_returns_never_imputes_a_missing_bucket():
    # Bucket at -3h has no observation; buckets at -2h and -1h do. The
    # missing bucket must be absent from the index, not filled with 0.
    df = validate_pit_frame(pit_frame([
        (pd.Timedelta(hours=-2, minutes=-30), 100.0),
        (pd.Timedelta(hours=-1, minutes=-30), 105.0),
    ], base=EVAL_TS))
    got = bucketed_returns(df, EVAL_TS, pd.Timedelta(hours=4), pd.Timedelta(hours=1))
    missing_bucket = EVAL_TS.floor("h") - pd.Timedelta(hours=3)
    assert missing_bucket not in got.index
    assert not (got == 0.0).any()


def test_bucketed_returns_empty_window_is_empty_series():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(hours=-100), 1.0)]))
    got = bucketed_returns(df, EVAL_TS, pd.Timedelta(hours=1), pd.Timedelta(minutes=10))
    assert got.empty


def test_bucketed_returns_needs_at_least_two_buckets():
    df = validate_pit_frame(pit_frame([(pd.Timedelta(minutes=-1), 100.0)]))
    got = bucketed_returns(df, EVAL_TS, pd.Timedelta(hours=1), pd.Timedelta(hours=1))
    assert got.empty
