"""Point-in-time helpers for the factors package (SPEC §11, Track BA).

Self-contained on purpose, matching ``observatory.timeseries`` and
``allocator``'s own posture: this package owns no Cornucopia data channels,
so it defines its own minimal PIT contract rather than importing anyone
else's — each analytical package in this repo validates its own inputs
independently (CLAUDE.md's two-timestamp rule, enforced structurally here
rather than by convention).

Every single-asset input series is a ``DataFrame`` with three columns:

* ``known_ts`` — tz-aware UTC timestamp of when the value became knowable.
* ``event_ts`` — tz-aware UTC timestamp of when the value actually happened.
* ``value`` — the observed float.

**Every exposure function in this package computes strictly on
``known_ts``.** A row with ``known_ts < event_ts`` claims we knew something
before it happened, which is impossible; :func:`validate_pit_frame` refuses
such frames rather than silently using them.
"""
from __future__ import annotations

import pandas as pd

from .errors import TwoTimestampViolation

KNOWN_TS = "known_ts"
EVENT_TS = "event_ts"
VALUE = "value"

COLUMNS = (KNOWN_TS, EVENT_TS, VALUE)


def _require_utc(name: str, ts: pd.Timestamp) -> None:
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be tz-aware (UTC), got a naive timestamp")


def validate_pit_frame(df: pd.DataFrame, *, name: str = "series") -> pd.DataFrame:
    """Validate and canonicalize a PIT input frame.

    Returns a copy holding only ``COLUMNS``, sorted ascending by
    ``known_ts``. Raises on a missing column, a tz-naive timestamp column,
    or any two-timestamp violation — this is the one place trust in a
    caller-supplied frame is established; every exposure function assumes a
    frame that already passed it.
    """
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"{name} is missing required column(s): {missing}")
    out = df.loc[:, list(COLUMNS)].copy()
    for col in (KNOWN_TS, EVENT_TS):
        if not pd.api.types.is_datetime64_any_dtype(out[col]):
            raise ValueError(f"{name}.{col} must be a datetime64 column")
        if out[col].dt.tz is None:
            raise ValueError(f"{name}.{col} must be tz-aware (UTC), got a naive timestamp")
    leaks = out[out[KNOWN_TS] < out[EVENT_TS]]
    if not leaks.empty:
        raise TwoTimestampViolation(
            f"{name} has {len(leaks)} row(s) with known_ts < event_ts "
            f"(first offender known_ts={leaks[KNOWN_TS].iloc[0]!r} "
            f"event_ts={leaks[EVENT_TS].iloc[0]!r})"
        )
    return out.sort_values(KNOWN_TS, kind="stable").reset_index(drop=True)


def as_of(df: pd.DataFrame, eval_ts: pd.Timestamp) -> pd.DataFrame:
    """Rows knowable at or before ``eval_ts`` — the only rows an exposure may use."""
    _require_utc("eval_ts", eval_ts)
    sorted_df = df.sort_values(KNOWN_TS, kind="stable")
    return sorted_df[sorted_df[KNOWN_TS] <= eval_ts]


def trailing_window(df: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta) -> pd.DataFrame:
    """Rows with ``known_ts`` in ``(eval_ts - window, eval_ts]``."""
    known = as_of(df, eval_ts)
    return known[known[KNOWN_TS] > (eval_ts - window)]


def bucketed_returns(df: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta,
                      freq: pd.Timedelta) -> pd.Series:
    """A regularly-sampled simple-return series from a PIT price frame.

    Restricts to the trailing window (``known_ts <= eval_ts``, respecting
    the two-timestamp rule), floors each row's ``known_ts`` into ``freq``-
    wide buckets, takes the last known value per bucket (the value that was
    actually knowable by the bucket's close), and returns the simple
    percent-change series indexed by bucket start. Buckets with no
    observation are absent, never imputed — an empty stretch is missing
    data, not a zero return (matching ``allocator``'s "never impute a
    missing day" discipline, generalized to any bucket width).

    Needs at least two non-empty buckets; returns an empty ``Series``
    otherwise so callers can treat "not enough data" uniformly with NaN
    checks rather than catching an exception for an ordinary cold start.
    """
    window_df = trailing_window(df, eval_ts, window)
    if window_df.empty:
        return pd.Series(dtype="float64")
    bucketed = window_df.copy()
    bucketed["_bucket"] = bucketed[KNOWN_TS].dt.floor(freq)
    last_per_bucket = bucketed.sort_values(KNOWN_TS, kind="stable").groupby("_bucket")[VALUE].last()
    last_per_bucket = last_per_bucket.sort_index()
    if len(last_per_bucket) < 2:
        return pd.Series(dtype="float64")
    returns = last_per_bucket.pct_change().dropna()
    return returns
