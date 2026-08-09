"""A US equity trading calendar (SPEC §4 ``District.calendar()``).

Computes NYSE-style sessions procedurally (weekdays minus a fixed federal +
market holiday set, with the standard Saturday-observed-Friday /
Sunday-observed-Monday shift) rather than a hardcoded date table, so it works
for any year without maintenance.

**Known limitation, stated rather than hidden**: this covers the *regular*
holiday calendar only. It does NOT model early closes (half days before
Independence Day / after Thanksgiving / Christmas Eve) or one-off ad hoc
closures (e.g. 9/11, hurricane closures, the 2012 Hurricane Sandy shutdown) —
those are not derivable from a rule and would need a maintained exception
table. For District 2's purpose (daily-bar cross-sectional/factor breadth,
SPEC §4), full-day session membership is what matters; a strategy sensitive to
early-close timing would need that exception table added here first.

Juneteenth (June 19) is included only from 2022 onward — NYSE added it as a
market holiday starting in 2022; a calendar that back-applies it to earlier
years would silently misstate historical trading days, the same listing-
lookahead-adjacent failure mode SPEC §5 audit #3 guards against for universe
membership.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import List

import pandas as pd
from dateutil.easter import easter


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """The n-th (1-indexed) occurrence of ``weekday`` (Mon=0) in ``month``/``year``."""
    d = date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    d += timedelta(days=offset + 7 * (n - 1))
    return d


def _last_weekday(year: int, month: int, weekday: int) -> date:
    """The last occurrence of ``weekday`` in ``month``/``year``."""
    if month == 12:
        d = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        d = date(year, month + 1, 1) - timedelta(days=1)
    offset = (d.weekday() - weekday) % 7
    return d - timedelta(days=offset)


def _observed(d: date) -> date:
    """Saturday holiday -> observed Friday; Sunday holiday -> observed Monday."""
    if d.weekday() == 5:  # Saturday
        return d - timedelta(days=1)
    if d.weekday() == 6:  # Sunday
        return d + timedelta(days=1)
    return d


def nyse_holidays(year: int) -> List[date]:
    """NYSE regular-calendar holidays for ``year`` (see module docstring for scope)."""
    holidays = [
        _observed(date(year, 1, 1)),                       # New Year's Day
        _nth_weekday(year, 1, 0, 3),                        # MLK Day (3rd Monday Jan)
        _nth_weekday(year, 2, 0, 3),                        # Washington's Birthday (3rd Monday Feb)
        easter(year) - timedelta(days=2),                   # Good Friday
        _last_weekday(year, 5, 0),                          # Memorial Day (last Monday May)
        _observed(date(year, 7, 4)),                        # Independence Day
        _nth_weekday(year, 9, 0, 1),                        # Labor Day (1st Monday Sep)
        _nth_weekday(year, 11, 3, 4),                       # Thanksgiving (4th Thursday Nov)
        _observed(date(year, 12, 25)),                      # Christmas
    ]
    if year >= 2022:
        holidays.append(_observed(date(year, 6, 19)))       # Juneteenth (added 2022)
    return sorted(holidays)


def _to_date(ts: "date | pd.Timestamp") -> date:
    if isinstance(ts, pd.Timestamp):
        if ts.tzinfo is not None:
            ts = ts.tz_convert("UTC")
        return ts.date()
    if isinstance(ts, datetime):
        return ts.date()
    if isinstance(ts, date):
        return ts
    raise TypeError(f"unsupported date-like value: {ts!r}")


class NYSECalendar:
    """``TradingCalendar`` (districts.protocol) over the NYSE regular holiday set."""

    def _holiday_set(self, start_year: int, end_year: int) -> set:
        days = set()
        for y in range(start_year, end_year + 1):
            days.update(nyse_holidays(y))
        return days

    def is_session(self, date_: "date | pd.Timestamp") -> bool:
        d = _to_date(date_)
        if d.weekday() >= 5:  # Sat/Sun
            return False
        return d not in self._holiday_set(d.year, d.year)

    def sessions(self, start: "date | pd.Timestamp", end: "date | pd.Timestamp") -> List[pd.Timestamp]:
        start_d, end_d = _to_date(start), _to_date(end)
        if end_d < start_d:
            raise ValueError(f"end {end_d} precedes start {start_d}")
        holidays = self._holiday_set(start_d.year, end_d.year)
        out = []
        d = start_d
        while d <= end_d:
            if d.weekday() < 5 and d not in holidays:
                out.append(pd.Timestamp(d, tz="UTC"))
            d += timedelta(days=1)
        return out

    def next_session(self, date_: "date | pd.Timestamp") -> pd.Timestamp:
        d = _to_date(date_) + timedelta(days=1)
        while not self.is_session(d):
            d += timedelta(days=1)
        return pd.Timestamp(d, tz="UTC")

    def prev_session(self, date_: "date | pd.Timestamp") -> pd.Timestamp:
        d = _to_date(date_) - timedelta(days=1)
        while not self.is_session(d):
            d -= timedelta(days=1)
        return pd.Timestamp(d, tz="UTC")

    def session_close_utc(self, date_: "date | pd.Timestamp") -> pd.Timestamp:
        """4:00pm America/New_York on a session date, converted to UTC.

        Used as the ``event_ts`` convention for a daily bar (districts.d2.schemas):
        a full-day OHLC bar is only true as of the closing bell.
        """
        d = _to_date(date_)
        naive_close = pd.Timestamp(d.year, d.month, d.day, 16, 0, 0)
        return naive_close.tz_localize("America/New_York").tz_convert("UTC")
