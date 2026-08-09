"""The SPEC §10 Mentor rate limit: "max K submissions/week — prevents
grammar-mining."

A rolling window, not a calendar-week counter that resets at midnight
Monday: a fixed reset lets a Mentor submit K on Sunday night and another K
on Monday morning, doubling the effective rate right at the boundary a
fixed window is supposed to enforce. A trailing-window check has no such
edge.

The clock is always caller-supplied (a ``now`` parameter) — this module
never calls ``datetime.now()`` itself, so a test drives time deterministically
and production wiring decides what clock to use.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List

from mentors.errors import RateLimitExceeded

DEFAULT_WINDOW = timedelta(days=7)


@dataclass
class RateLimiter:
    """Caps submissions to ``max_per_window`` within any trailing ``window``.

    ``record(now)`` is the only mutator, and it is atomic: either the
    submission is under the cap and gets counted, or it raises
    :class:`~mentors.errors.RateLimitExceeded` and nothing is recorded. There
    is no separate "check" step to race against — a caller cannot check,
    decide it is safe, and record after the window has moved on.
    """

    max_per_window: int
    window: timedelta = DEFAULT_WINDOW
    _submissions: "List[datetime]" = field(default_factory=list, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.max_per_window < 1:
            raise ValueError("max_per_window must be >= 1")
        if self.window <= timedelta(0):
            raise ValueError("window must be positive")

    def _prune(self, now: datetime) -> None:
        cutoff = now - self.window
        self._submissions = [ts for ts in self._submissions if ts > cutoff]

    def remaining(self, now: datetime) -> int:
        """Submissions still available in the window ending at ``now``."""
        self._prune(now)
        return max(0, self.max_per_window - len(self._submissions))

    def record(self, now: datetime) -> None:
        """Count one submission at ``now``.

        Raises :class:`~mentors.errors.RateLimitExceeded` — naming how long
        until a slot frees up — instead of recording it, if the window is
        already full.
        """
        self._prune(now)
        if len(self._submissions) >= self.max_per_window:
            oldest = min(self._submissions)
            retry_after = (oldest + self.window - now).total_seconds()
            raise RateLimitExceeded(
                max_per_window=self.max_per_window,
                window_days=self.window.days,
                retry_after_seconds=max(0.0, retry_after),
            )
        self._submissions.append(now)
