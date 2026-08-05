"""Feed gap / staleness detection.

The Phase 0 acceptance criterion is *72h of continuous L2 recording with zero
unexplained gaps on both nodes*. This detector is the online half of that: it
tracks the wall-clock age of every feed and flags any that has gone silent
longer than its channel's tolerance, so the recorder can alert (Slack,
``#recorder-gaps``) in real time. The nightly QC job is the offline half.

Pure and clock-injected for deterministic tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from . import schemas as S

# Slow channels legitimately idle for long stretches; don't cry wolf on them.
_SLOW_CHANNELS = frozenset({S.CHANNEL_FUNDING, S.CHANNEL_OPEN_INTEREST})


@dataclass(frozen=True)
class FeedKey:
    venue: str
    channel: str
    symbol: str


@dataclass
class StaleFeed:
    key: FeedKey
    last_seen: float
    age_seconds: float
    tolerance_seconds: float


@dataclass
class GapDetector:
    """Tracks last-seen wall-clock time per feed and reports stale ones."""

    now_fn: Callable[[], float]
    book_trade_tolerance: float
    slow_tolerance: float
    # Trades get their own bound because trade SPARSITY IS MARKET BEHAVIOUR, not
    # a recording fault: the first live night on the VPS fired ~40 "silent 30-85s"
    # alerts on ETH-USD/SOL-USD trades while the book channel never gapped once —
    # i.e. the feed was demonstrably healthy and the alert was measuring how quiet
    # the market was. Book continuity is the recording-continuity signal the 72h
    # acceptance actually reads; an alert that fires on a quiet market trains the
    # operator to ignore the channel that must be believed during a real outage.
    # None = fall back to book_trade_tolerance (pre-D-060 behaviour). The offline
    # QC side already made this distinction (qc/config.py: book 60s, trades 900s);
    # this brings the online detector in line with it.
    trade_tolerance: Optional[float] = None
    _last_seen: dict[FeedKey, float] = field(default_factory=dict)
    _counts: dict[FeedKey, int] = field(default_factory=dict)

    def observe(self, venue: str, channel: str, symbol: str) -> None:
        """Record that a message arrived for this feed (call from every callback)."""
        key = FeedKey(venue, channel, symbol)
        self._last_seen[key] = self.now_fn()
        self._counts[key] = self._counts.get(key, 0) + 1

    def tolerance_for(self, channel: str) -> float:
        if channel in _SLOW_CHANNELS:
            return self.slow_tolerance
        if channel == S.CHANNEL_TRADES and self.trade_tolerance is not None:
            return self.trade_tolerance
        return self.book_trade_tolerance

    def stale_feeds(self) -> list[StaleFeed]:
        """Return every feed whose silence now exceeds its tolerance."""
        now = self.now_fn()
        out: list[StaleFeed] = []
        for key, last in self._last_seen.items():
            tol = self.tolerance_for(key.channel)
            age = now - last
            if age > tol:
                out.append(StaleFeed(key=key, last_seen=last, age_seconds=age, tolerance_seconds=tol))
        return out

    def message_counts(self) -> dict[FeedKey, int]:
        return dict(self._counts)
