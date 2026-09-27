"""D-187: record the 15-minute series' books only at T minus the entry lead.

Why this exists. At the 2-minute cadence every open 15-minute crypto market
(KXBTC15M, KXETH15M, KXSOL15M) had its whole book written every cycle, and on
2026-09-14..16 those snapshots filled 25 GB of the droplet's disk in two days
(operator-log 2026-09-22). The only consumer of those books is T-0008, whose
entry rule reads exactly one of them per market: "the last recorded book
snapshot with known_ts at or before T minus lead_minutes (8) before the
settlement time" (tributes/calibration/T-0008-kalshi-15m-favourite.md). Every
other snapshot of a 15-minute market is tape nobody reads.

The rule, for a market in a lead-book series with close instant ``C``:

    D = C - lead                         (the decision time the snapshot stands for)
    record iff  D - window < known_ts <= D,   window = poll_seconds + slack

* ``known_ts <= D`` is checked on the RECEIPT time — the instant the book came
  back, which is what ``normalize_book`` stamps as ``known_ts`` — never on the
  time the request was sent. A book that arrives after D is discarded, so no
  snapshot recorded for a market was ever taken after its decision time.
* ``window = poll_seconds + slack``: the poller visits each market once per
  cycle, cycles start at least ``poll_seconds`` apart, and a market's position
  inside the cycle drifts by request latency. The last poll at or before D is
  therefore always inside the window as long as consecutive visits to the same
  market are at most ``poll_seconds + slack`` apart. A narrower window
  (exactly ``poll_seconds``) would lose the market whenever a visit ran late;
  the cost of the slack is that roughly ``slack / poll_seconds`` of markets get
  two snapshots in the window instead of one (both at or before D). T-0008's
  rule then reads the later one, which is the one it would have read from the
  full-cadence tape. The cap below makes "at most two" structural.
* A market whose window passed without a recorded snapshot, although this
  process saw it before the window opened, is counted as MISSED and logged —
  a thin tape must be visible, never silent.

The close instant comes from the ticker first (the same parse T-0008's
strategy uses to define T, so the snapshot and the strategy agree on what "T"
is), falling back to the market payload's ``close_time``. A market whose close
cannot be read gets no book at all, and is counted.

Pure functions and a small stateful tracker; the poller owns the I/O.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import pandas as pd

#: Kalshi's ticker clock (D-183 integrator's note: ``KXBTC15M-26SEP151530-30``
#: closes 15:30 US Eastern). Duplicated from
#: ``tributes.calibration.kalshi_15m_favourite`` rather than imported — the
#: recorder must not depend on a tribute — and pinned equal by a test.
KALSHI_CLOCK = "America/New_York"

#: Never more than this many book snapshots per market (see module docstring).
MAX_SNAPSHOTS_PER_MARKET = 2

RECORD = "record"
EARLY = "early"
LATE = "late"


def close_from_ticker(ticker: str) -> Optional[pd.Timestamp]:
    """``SERIES-YYMONDDHHMM-MM`` → the close instant in UTC, else ``None``."""
    parts = str(ticker).split("-")
    if len(parts) != 3:
        return None
    _series, close_part, minute_part = parts
    try:
        parsed = datetime.strptime(close_part, "%y%b%d%H%M")
    except ValueError:
        return None
    if not (minute_part.isdigit() and int(minute_part) == parsed.minute):
        return None
    return pd.Timestamp(parsed).tz_localize(KALSHI_CLOCK).tz_convert("UTC")


def close_from_payload(market: "dict[str, Any]") -> Optional[pd.Timestamp]:
    raw = market.get("close_time")
    if not raw:
        return None
    try:
        ts = pd.Timestamp(raw)
    except (ValueError, TypeError):
        return None
    if pd.isna(ts):
        return None
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def close_instant(market: "dict[str, Any]") -> Optional[pd.Timestamp]:
    """The market's close: ticker first (T-0008's own reading), payload second."""
    return close_from_ticker(str(market.get("ticker") or "")) or close_from_payload(market)


def classify(known_epoch: float, close: pd.Timestamp, lead_seconds: float, window_seconds: float) -> str:
    """Where one instant sits relative to a market's lead window.

    ``EARLY``: before the window opens. ``RECORD``: inside
    ``(D - window, D]``. ``LATE``: after D — a book stamped here must never be
    recorded as the T-minus-lead snapshot.
    """
    decision = close.timestamp() - lead_seconds
    if known_epoch > decision:
        return LATE
    if known_epoch <= decision - window_seconds:
        return EARLY
    return RECORD


@dataclass
class LeadBookTracker:
    """Per-process memory of which lead-book markets were recorded or missed."""

    series: "frozenset[str]"
    lead_seconds: float
    window_seconds: float
    taken: "dict[str, int]" = field(default_factory=dict)
    first_seen_early: "set[str]" = field(default_factory=set)
    missed: "set[str]" = field(default_factory=set)
    closes: "dict[str, float]" = field(default_factory=dict)

    def applies_to(self, series: str) -> bool:
        return series in self.series

    def before_fetch(self, ticker: str, close: pd.Timestamp, now_epoch: float) -> str:
        """Should the book be fetched now? Also books the MISSED count."""
        self.closes[ticker] = close.timestamp()
        where = classify(now_epoch, close, self.lead_seconds, self.window_seconds)
        if where == EARLY:
            self.first_seen_early.add(ticker)
            return EARLY
        if where == LATE:
            return LATE
        if self.taken.get(ticker, 0) >= MAX_SNAPSHOTS_PER_MARKET:
            return LATE  # already have what the rule needs; treat as done
        return RECORD

    def after_fetch(self, ticker: str, close: pd.Timestamp, receipt_epoch: float) -> bool:
        """True iff the fetched book may be recorded (receipt at or before D)."""
        if classify(receipt_epoch, close, self.lead_seconds, self.window_seconds) == LATE:
            return False
        self.taken[ticker] = self.taken.get(ticker, 0) + 1
        return True

    def newly_missed(self, ticker: str) -> bool:
        """Called once a market is past D: True the first time it counts as missed."""
        if ticker in self.taken or ticker in self.missed or ticker not in self.first_seen_early:
            return False
        self.missed.add(ticker)
        return True

    def prune(self, now_epoch: float, keep_seconds: float = 86400.0) -> None:
        """Forget markets that closed more than a day ago (bounded memory)."""
        old = [t for t, c in self.closes.items() if c < now_epoch - keep_seconds]
        for t in old:
            self.closes.pop(t, None)
            self.taken.pop(t, None)
            self.first_seen_early.discard(t)
            self.missed.discard(t)
