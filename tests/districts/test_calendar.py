"""NYSECalendar: known holidays, weekends, the Juneteenth 2022 cutover."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from districts.d2.calendar import NYSECalendar, nyse_holidays

cal = NYSECalendar()


@pytest.mark.parametrize(
    "day,expected",
    [
        (date(2024, 1, 1), False),    # New Year's Day
        (date(2024, 7, 4), False),    # Independence Day
        (date(2024, 11, 28), False),  # Thanksgiving 2024 (4th Thursday)
        (date(2024, 3, 29), False),   # Good Friday 2024
        (date(2024, 12, 25), False),  # Christmas
        (date(2024, 1, 2), True),     # ordinary Tuesday
        (date(2024, 7, 5), True),     # day after July 4th
        (date(2024, 1, 6), False),    # Saturday
        (date(2024, 1, 7), False),    # Sunday
    ],
)
def test_is_session_known_dates(day, expected):
    assert cal.is_session(day) is expected


def test_juneteenth_only_a_holiday_from_2022():
    # 2022-06-19 is a Sunday -> observed Monday 2022-06-20.
    assert cal.is_session(date(2022, 6, 20)) is False
    # 2021-06-18 was an ordinary Friday: Juneteenth was not yet an NYSE holiday.
    assert cal.is_session(date(2021, 6, 18)) is True


def test_observed_holiday_shift_saturday_to_friday():
    # 2021-07-04 is a Sunday -> observed Monday 2021-07-05.
    assert cal.is_session(date(2021, 7, 5)) is False
    assert cal.is_session(date(2021, 7, 4)) is False  # Sunday anyway (weekend)
    assert cal.is_session(date(2021, 7, 2)) is True   # the Friday before is ordinary


def test_sessions_excludes_weekends_and_holidays():
    days = cal.sessions(date(2024, 12, 23), date(2024, 12, 27))
    # Dec 23 Mon, 24 Tue (session, half-day not modelled), 25 Wed (Christmas,
    # excluded), 26 Thu, 27 Fri.
    assert [d.date() for d in days] == [
        date(2024, 12, 23), date(2024, 12, 24), date(2024, 12, 26), date(2024, 12, 27),
    ]


def test_sessions_rejects_inverted_range():
    with pytest.raises(ValueError):
        cal.sessions(date(2024, 1, 5), date(2024, 1, 1))


def test_next_and_prev_session_skip_weekend():
    friday = date(2024, 1, 5)
    assert cal.next_session(friday).date() == date(2024, 1, 8)  # Monday
    monday = date(2024, 1, 8)
    assert cal.prev_session(monday).date() == date(2024, 1, 5)  # Friday


def test_next_session_skips_a_holiday_cluster():
    # Dec 24 2024 (Tue, session) -> next session skips Christmas (25th).
    assert cal.next_session(date(2024, 12, 24)).date() == date(2024, 12, 26)


def test_session_close_utc_converts_from_eastern():
    # 2024-01-02 is EST (UTC-5): 4pm ET -> 21:00 UTC.
    close = cal.session_close_utc(date(2024, 1, 2))
    assert close == pd.Timestamp("2024-01-02T21:00:00Z")
    # 2024-07-02 is EDT (UTC-4): 4pm ET -> 20:00 UTC.
    close_dst = cal.session_close_utc(date(2024, 7, 2))
    assert close_dst == pd.Timestamp("2024-07-02T20:00:00Z")


def test_nyse_holidays_count_includes_juneteenth_from_2022():
    assert len(nyse_holidays(2021)) == 9    # pre-Juneteenth
    holidays_2024 = nyse_holidays(2024)
    assert holidays_2024 == sorted(holidays_2024)
    assert len(holidays_2024) == 10         # + Juneteenth
