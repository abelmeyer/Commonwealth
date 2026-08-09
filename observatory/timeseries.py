"""Point-in-time helpers for the Observatory (SPEC §13, Track Y).

Mirrors the two-timestamp discipline used across the project (CLAUDE.md,
``cornucopia/loaders/pit.py``) but is self-contained: this package owns no
Cornucopia data channels, so it defines its own minimal PIT contract rather
than importing cornucopia's. Wiring real market/macro data into this shape
is outside this package's scope (see the ``observatory`` package docstring).

Every input series is a ``DataFrame`` with three columns:

* ``known_ts`` — tz-aware UTC timestamp of when the value became knowable.
* ``event_ts`` — tz-aware UTC timestamp of when the value actually happened.
* ``value`` — the observed float.

**Every Observatory feature computes strictly on ``known_ts``.** A row with
``known_ts < event_ts`` claims we knew something before it happened, which
is impossible; ``validate_pit_frame`` refuses such frames rather than
silently using them.
"""
from __future__ import annotations

import pandas as pd

KNOWN_TS = "known_ts"
EVENT_TS = "event_ts"
VALUE = "value"

COLUMNS = (KNOWN_TS, EVENT_TS, VALUE)


class TwoTimestampViolation(ValueError):
    """A row claims ``known_ts < event_ts`` — knowledge before occurrence."""


def _require_utc(name: str, ts: pd.Timestamp) -> None:
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be tz-aware (UTC), got a naive timestamp")


def validate_pit_frame(df: pd.DataFrame, *, name: str = "series") -> pd.DataFrame:
    """Validate and canonicalize a PIT input frame.

    Returns a copy holding only ``COLUMNS``, sorted ascending by
    ``known_ts``. Raises on a missing column, a tz-naive timestamp column,
    or any two-timestamp violation — this function is the one place that
    trust in a caller-supplied frame is established; everything downstream
    assumes a frame that already passed it.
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
    """Rows knowable at or before ``eval_ts`` — the only rows a label may use.

    Re-sorts defensively (cheap at this package's data sizes) rather than
    trusting the caller already sorted it, matching ``PITLoader``'s "trust
    nothing upstream of it" posture.
    """
    _require_utc("eval_ts", eval_ts)
    sorted_df = df.sort_values(KNOWN_TS, kind="stable")
    return sorted_df[sorted_df[KNOWN_TS] <= eval_ts]


def trailing_window(df: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta) -> pd.DataFrame:
    """Rows with ``known_ts`` in ``(eval_ts - window, eval_ts]``."""
    known = as_of(df, eval_ts)
    return known[known[KNOWN_TS] > (eval_ts - window)]


def latest_value(df: pd.DataFrame, eval_ts: pd.Timestamp) -> float:
    """Latest known value at or before ``eval_ts``; NaN if none exists yet."""
    known = as_of(df, eval_ts)
    if known.empty:
        return float("nan")
    return float(known[VALUE].iloc[-1])
