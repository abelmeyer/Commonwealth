"""mentors.ratelimit — the SPEC §10 "max K submissions/week" cap.

All timing is driven by an explicit ``now`` the test controls; nothing here
touches the system clock, so the trailing-window boundary is exercised
exactly, not approximately.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mentors.errors import RateLimitExceeded  # noqa: E402
from mentors.ratelimit import RateLimiter  # noqa: E402

T0 = datetime(2026, 8, 9, 6, 0, 0)


def test_allows_up_to_the_cap():
    limiter = RateLimiter(max_per_window=3)
    for i in range(3):
        limiter.record(T0 + timedelta(minutes=i))  # should not raise


def test_raises_once_the_cap_is_spent():
    limiter = RateLimiter(max_per_window=3)
    for i in range(3):
        limiter.record(T0 + timedelta(minutes=i))
    with pytest.raises(RateLimitExceeded):
        limiter.record(T0 + timedelta(minutes=3))


def test_rejected_submission_is_not_counted():
    """A 4th call that raises must not have consumed a slot — record() is
    atomic: it either counts or raises, never both."""
    limiter = RateLimiter(max_per_window=1)
    limiter.record(T0)
    with pytest.raises(RateLimitExceeded):
        limiter.record(T0 + timedelta(hours=1))
    # still only the original submission on the books
    assert limiter.remaining(T0 + timedelta(hours=1)) == 0
    assert limiter.remaining(T0 + timedelta(days=8)) == 1


def test_window_is_trailing_not_a_calendar_reset():
    """The whole point per the module docstring: a submission at T0 must
    still count against the cap just under one window later, not reset at
    a fixed calendar boundary."""
    limiter = RateLimiter(max_per_window=1, window=timedelta(days=7))
    limiter.record(T0)
    with pytest.raises(RateLimitExceeded):
        limiter.record(T0 + timedelta(days=6, hours=23, minutes=59))


def test_slot_frees_up_once_the_window_has_fully_elapsed():
    limiter = RateLimiter(max_per_window=1, window=timedelta(days=7))
    limiter.record(T0)
    limiter.record(T0 + timedelta(days=7, seconds=1))  # should not raise


def test_remaining_reflects_the_current_window():
    limiter = RateLimiter(max_per_window=2, window=timedelta(days=7))
    assert limiter.remaining(T0) == 2
    limiter.record(T0)
    assert limiter.remaining(T0) == 1
    limiter.record(T0 + timedelta(hours=1))
    assert limiter.remaining(T0 + timedelta(hours=2)) == 0
    # 7d30m later: the T0 submission has aged out (>7d), the T0+1h one has not
    assert limiter.remaining(T0 + timedelta(days=7, minutes=30)) == 1


def test_exceeded_error_reports_a_useful_retry_after():
    limiter = RateLimiter(max_per_window=1, window=timedelta(days=7))
    limiter.record(T0)
    with pytest.raises(RateLimitExceeded) as excinfo:
        limiter.record(T0 + timedelta(days=1))
    exc = excinfo.value
    assert exc.max_per_window == 1
    # 7 days minus the 1 day that has already elapsed = 6 days left
    assert timedelta(days=5) < timedelta(seconds=exc.retry_after_seconds) < timedelta(days=7)


@pytest.mark.parametrize("bad_max", [0, -1])
def test_rejects_a_nonsense_cap(bad_max):
    with pytest.raises(ValueError):
        RateLimiter(max_per_window=bad_max)


def test_rejects_a_nonpositive_window():
    with pytest.raises(ValueError):
        RateLimiter(max_per_window=1, window=timedelta(0))
