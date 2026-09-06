"""Recorder gaps: intervals in which the Arena was blind (D-122 defect 1).

The problem, stated as an accounting error rather than a modelling choice
-------------------------------------------------------------------------
``arena.engine.Engine`` marks equity at whatever event comes next, whatever
the wall-clock distance to it. A position held from 02:20 on one day to
04:54 two days later — across a recorder outage in which not one tick was
delivered — is therefore credited with the ENTIRE price move over those two
days. Nobody could have traded that move: no exit could have fired inside a
blackout, no stop could have triggered, no mark existed to trigger it on.
Crediting it is not a conservative-or-aggressive cost assumption, it is a
P&L accounting error, and on ``fixtures/real/`` it is the dominant term:
5 of 622 BTC legs carry 28.8% of gross, and on SOL 4 gap-spanning legs carry
131% of gross while the other 175 legs are collectively negative (D-122).

What counts as a gap: the recorder's own tolerances, not a new number
--------------------------------------------------------------------
``cornucopia/qc`` already answers "was anything unexplained missing from
what landed on disk?" per channel, and D-103 already fixed the vocabulary
for the answer: a silence is ``interior`` (a real dropout), ``leading`` or
``trailing`` (touching the window edge, where the question is whether the
feed existed on the other side). This module reuses both — the words and
the numbers — rather than inventing a second gap language:

* ``book_l2`` → 60 s (``QCConfig.book_gap_seconds``). The book channel's
  continuity IS the recording-continuity signal the 72 h acceptance reads
  (D-042); a book feed silent for a minute is a recording gap.
* ``trades`` → 900 s (``QCConfig.trades_gap_seconds``). Trade sparsity is
  market behaviour, not a recorder fault. A quiet ten minutes is a quiet
  market.
* Kalshi channels → 600 s; everything slower (funding, open interest) →
  7200 s. Same table, same reasoning.

``tests/arena/test_gaps.py`` asserts these equal the QC defaults, so the two
cannot drift apart silently. They are duplicated as literals here rather
than imported because ``QCConfig`` is env-loaded (``QC_*`` / ``.env``): an
Arena run's gap classification must not depend on the operator's shell.

Which tolerance applies to which silence
----------------------------------------
A stream is a MERGE of channels, so the honest unit is "the recorder
delivered nothing at all". A silence in the merged stream is judged against
the TIGHTEST tolerance among the channels that were **in force** across it —
present in the stream both before it starts and after it ends. That
bracketing test is doing real work on ``fixtures/real/``: the committed
``book_l2`` frames begin ~1.2 days after the ``trades`` frames, so for the
first third of the fixture there is no book to be silent, and a 100-second
trades silence there is a quiet market (900 s tolerance), not an outage. In
the book-covered stretch the same 100 seconds is an outage (60 s). Applying
one flat threshold to the whole stream gets one of those two wrong: at 60 s
it invents 71 outages on SOL that are merely a thin tape, at 900 s it misses
real book dropouts. Measured on the committed fixture, this rule finds
exactly the five real outages on all three symbols.

If no channel is in force across a silence (the stream changes channel
coverage exactly there) the most permissive tolerance among the channels
present is used: refusing to call something an outage on the strength of a
coverage change is the reading that fabricates the least.

Only ``CONTINUITY_CHANNELS`` take part. A funding stream is silent between
settlements *by design*, and judging an eight-hourly cadence against a
two-hour tolerance would declare a blackout at every funding interval and
flatten the position each time — inventing forced trades out of a channel
working perfectly. A stream carrying no continuity channel therefore gets no
gap verdict at all, and says so rather than reporting a reassuring zero.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S

from arena.events import MarketEvent

#: Per-channel offline gap tolerances, mirroring ``cornucopia.qc.config``'s
#: defaults field for field (see module docstring for why they are literals).
CHANNEL_GAP_TOLERANCE: Mapping[str, pd.Timedelta] = {
    S.CHANNEL_BOOK: pd.Timedelta(seconds=60.0),
    S.CHANNEL_TRADES: pd.Timedelta(seconds=900.0),
    S.CHANNEL_KALSHI_BOOK: pd.Timedelta(seconds=600.0),
    S.CHANNEL_KALSHI_TRADES: pd.Timedelta(seconds=600.0),
}

#: Everything slower (funding, open interest) — ``QCConfig.slow_gap_seconds``.
SLOW_CHANNEL_GAP_TOLERANCE = pd.Timedelta(seconds=7200.0)

#: The channels whose silence means "the recorder stopped" rather than "this
#: number only changes every eight hours". Only these can establish that the
#: Arena was blind: a funding stream is silent between settlements by
#: design, and reading its cadence as an outage would flatten a position at
#: every funding interval on a funding-only stream. A stream carrying none
#: of these has no continuity signal at all, so no gap can be asserted from
#: it — which is reported (``GapReport.gap_detection_possible``) rather than
#: quietly treated as "no gaps".
CONTINUITY_CHANNELS: Tuple[str, ...] = (
    S.CHANNEL_BOOK,
    S.CHANNEL_TRADES,
    S.CHANNEL_KALSHI_BOOK,
    S.CHANNEL_KALSHI_TRADES,
)

# D-103's vocabulary, verbatim.
INTERIOR = "interior"
LEADING = "leading"
TRAILING = "trailing"


def channel_tolerance(channel: str) -> pd.Timedelta:
    """The recorder's own offline tolerance for one channel."""
    return CHANNEL_GAP_TOLERANCE.get(channel, SLOW_CHANNEL_GAP_TOLERANCE)


@dataclass(frozen=True)
class Gap:
    """One interval in which the Arena received nothing (D-103's shape).

    Field names, the ``kind`` vocabulary and ``seconds`` match
    ``cornucopia.qc.report.Gap`` so a gap can be read by anyone who has read
    a QC report. ``tolerance`` and ``channels_in_force`` are the extra
    fields the Arena needs to be able to defend the classification after the
    fact: which rule fired, and on whose authority.

    Every gap the Arena finds inside an event stream is ``interior`` by
    construction — a stream has no window beyond its own first and last
    event, so there is no edge for a leading/trailing silence to touch. The
    field exists anyway, spelled the same way, because a caller that DOES
    have an evaluation window (a funnel run over a declared period) can then
    classify the edges with the same vocabulary instead of a second one.
    """

    start: pd.Timestamp
    end: pd.Timestamp
    kind: str = INTERIOR
    tolerance: Optional[pd.Timedelta] = None
    channels_in_force: Tuple[str, ...] = ()

    @property
    def duration(self) -> pd.Timedelta:
        return self.end - self.start

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


def channel_coverage(
    events: Sequence[MarketEvent],
) -> Dict[str, Tuple[pd.Timestamp, pd.Timestamp]]:
    """First and last ``known_ts`` per channel in this stream."""
    coverage: Dict[str, Tuple[pd.Timestamp, pd.Timestamp]] = {}
    for event in events:
        first_last = coverage.get(event.channel)
        if first_last is None:
            coverage[event.channel] = (event.known_ts, event.known_ts)
        else:
            coverage[event.channel] = (first_last[0], event.known_ts)
    return coverage


def find_stream_gaps(
    events: Sequence[MarketEvent],
    *,
    tolerances: Optional[Mapping[str, pd.Timedelta]] = None,
) -> List[Gap]:
    """Every interval in ``events`` in which the recorder delivered nothing.

    ``events`` must be ``known_ts``-sorted (``arena.events.build_event_stream``
    guarantees it; the Engine re-asserts it). ``tolerances`` overrides the
    per-channel table for callers with a different recording contract — it is
    NOT a tuning knob for a backtest, and the Engine never exposes it as one.
    """
    if len(events) < 2:
        return []

    coverage = channel_coverage(events)
    resolve = (lambda ch: tolerances[ch]) if tolerances else channel_tolerance
    present = sorted(ch for ch in coverage if ch in CONTINUITY_CHANNELS)
    if not present:
        return []
    tightest = min(resolve(ch) for ch in present)
    permissive = max(resolve(ch) for ch in present)

    gaps: List[Gap] = []
    for before, after in zip(events, events[1:]):
        silence = after.known_ts - before.known_ts
        if silence <= tightest:
            # Shorter than the tightest tolerance in the stream: cannot be a
            # gap under any bracketing, and this is the overwhelmingly common
            # case, so it is checked first and cheaply.
            continue
        in_force = tuple(
            ch
            for ch in present
            if coverage[ch][0] <= before.known_ts and coverage[ch][1] >= after.known_ts
        )
        tolerance = (
            min(resolve(ch) for ch in in_force) if in_force else permissive
        )
        if silence > tolerance:
            gaps.append(
                Gap(
                    start=before.known_ts,
                    end=after.known_ts,
                    kind=INTERIOR,
                    tolerance=tolerance,
                    channels_in_force=in_force,
                )
            )
    return gaps


def blind_time(gaps: Iterable[Gap]) -> pd.Timedelta:
    """Total wall-clock time inside the given gaps."""
    total = pd.Timedelta(0)
    for gap in gaps:
        total += gap.duration
    return total


# --------------------------------------------------------------------------
# What the Engine does about a gap
# --------------------------------------------------------------------------

#: Close every open position at the last price known before the blackout and
#: re-open it at the first refreshed price after it. The default.
POLICY_FLATTEN = "flatten"
#: Refuse to evaluate a stream containing a gap at all.
POLICY_REFUSE = "refuse"
#: Mark straight through the blackout — the pre-D-122 behaviour, kept so a
#: result produced under it can still be reproduced, and still reported.
POLICY_IGNORE = "ignore"

GAP_POLICIES = (POLICY_FLATTEN, POLICY_REFUSE, POLICY_IGNORE)


class GapRefusedError(RuntimeError):
    """Raised under ``POLICY_REFUSE`` when a stream contains a recorder gap."""


@dataclass(frozen=True)
class GapLeg:
    """One position carried into one blackout, and what happened to it.

    ``blind_pnl_usd`` is the number the fix exists to remove: the
    mark-to-market move the old Engine would have credited to this position
    for sitting through the blackout, measured as
    ``qty * (price_after - price_before)``. It is reported, not discarded —
    a leg that quietly vanishes from a P&L is its own dishonesty, and the
    size of what was excluded is the only way a reader can judge whether the
    exclusion mattered.
    """

    gap: Gap
    asset: str
    qty: float  # signed position held into the blackout
    price_before: float
    price_after: Optional[float] = None
    reentry_ts: Optional[pd.Timestamp] = None
    blind_pnl_usd: Optional[float] = None

    @property
    def reentered(self) -> bool:
        return self.price_after is not None


@dataclass(frozen=True)
class GapReport:
    """Recorder gaps in one Arena run, and what the policy did about them.

    Attached to every ``arena.results.RunResult``. It is present even under
    ``POLICY_IGNORE`` and even when there are no gaps, because "this run
    contains no blackouts" is a fact worth asserting rather than an absence
    a reader has to infer from silence.
    """

    policy: str = POLICY_FLATTEN
    gaps: Tuple[Gap, ...] = ()
    span: pd.Timedelta = pd.Timedelta(0)
    legs: Tuple[GapLeg, ...] = ()
    cancelled_orders: int = 0
    unpriced_legs: int = 0
    forced_cost_usd: float = 0.0
    #: Continuity channels present in the stream. Empty means no verdict was
    #: possible — NOT that the recording was continuous.
    continuity_channels: Tuple[str, ...] = ()

    @property
    def gap_detection_possible(self) -> bool:
        return bool(self.continuity_channels)

    @property
    def n_gaps(self) -> int:
        return len(self.gaps)

    @property
    def blind_time(self) -> pd.Timedelta:
        return blind_time(self.gaps)

    @property
    def recorded_fraction(self) -> float:
        """Share of the run's wall-clock span in which the recorder was alive."""
        total = self.span.total_seconds()
        if total <= 0:
            return 1.0
        return max(0.0, (total - self.blind_time.total_seconds()) / total)

    @property
    def flattened_legs(self) -> int:
        return len(self.legs)

    @property
    def reentered_legs(self) -> int:
        return sum(1 for leg in self.legs if leg.reentered)

    @property
    def pending_reentries(self) -> int:
        return sum(1 for leg in self.legs if not leg.reentered)

    @property
    def blind_pnl_excluded_usd(self) -> float:
        """Total mark-to-market move refused across all blackouts."""
        return float(sum(leg.blind_pnl_usd or 0.0 for leg in self.legs))

    def summary(self) -> str:
        if not self.gap_detection_possible:
            return (
                "recorder gaps: NOT ASSESSED — the stream carries no continuity "
                f"channel ({', '.join(CONTINUITY_CHANNELS)}), so blackouts cannot "
                "be distinguished from a slow channel's own cadence"
            )
        if not self.gaps:
            return "recorder gaps: none"
        return (
            f"recorder gaps: {self.n_gaps} interior, {self.blind_time} blind "
            f"({self.recorded_fraction * 100:.1f}% of {self.span} recorded); "
            f"policy={self.policy}; {self.flattened_legs} positions flattened "
            f"({self.reentered_legs} re-entered, {self.pending_reentries} not), "
            f"{self.cancelled_orders} working orders pulled; "
            f"blind P&L excluded {self.blind_pnl_excluded_usd:+,.2f} USD; "
            f"forced-trade cost {self.forced_cost_usd:,.2f} USD"
        )
