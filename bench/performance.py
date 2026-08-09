"""Benched shadow performance — the only evidence a re-promotion may rest on.

SPEC §9: "Re-promotion requires benched shadow performance, not stale
backtests." This module is where that sentence becomes a structural property
rather than a discipline: **it computes from :class:`~bench.records.ShadowDay`
records and from nothing else.** It imports no Arena module, no sweep, no
Gamemaker statistic, no MLflow client — there is no path through this file
along which a backtested number could reach a re-promotion argument, and
``tests/bench/test_evidence_is_shadow_only.py`` enforces that by scanning the
imports and by proving the scan bites on a planted one.

## What is deliberately absent

* **No annualisation.** A twenty-day shadow record multiplied by √252 produces
  a Sharpe ratio that reads like a year of evidence. :attr:`sharpe_daily` is
  the per-day ratio, unannualised, and the day count sits next to it on the
  same object so nobody has to go looking for the denominator.
* **No deflation, and therefore no verdict.** DSR (RULES §2) deflates for the
  number of trials; nothing here does, because the Bench is not the gauntlet.
  A favourable shadow record is *evidence for* re-promotion, which is a human
  decision followed by whatever the operator requires — it is not a pass mark.
* **No percentage returns, and no drawdown in percent.** The paper book starts
  from zero cash (``execution.positions.PositionBook``), so there is no capital
  base to divide by. :attr:`max_drawdown` is in currency. Inventing a notional
  capital base to produce a percentage would make the number look comparable
  to the Arena's when it is not.
* **No risk-free rate.** Same reason: a Sharpe over a zero-cash paper book with
  an assumed rate is two assumptions dressed as one number.

## The one thing a reader must check first

:attr:`complete`. A day on which a held instrument had no reference price has
an *unknown* unrealized P&L, not a zero one (see :mod:`bench.records`), and a
series containing such a day has a hole in it. Every statistic below is still
computed — a monitoring page needs numbers even on an imperfect week — but
``complete`` is False, and :func:`bench.exit.review_bench` will not propose an
exit on an incomplete record unless the operator's policy explicitly permits
it. The same applies to :attr:`missing_days`: a calendar day inside the span
with no record at all is a gap in the evidence, counted rather than
interpolated.
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from bench.errors import ShadowPerformanceError
from bench.records import ShadowDay


@dataclass(frozen=True)
class ShadowPerformance:
    """A benched tribute's shadow record, summarised.

    Every field is derived from the daily records handed to
    :func:`shadow_performance`; nothing here is fetched, modelled or assumed.
    """

    tribute_id: str
    pod_id: str
    first_date: str
    last_date: str

    days: int
    calendar_days: int
    missing_days: int
    unmarked_days: int

    cumulative_net_pnl: float
    cumulative_realized_pnl: float
    cumulative_fees: float

    mean_daily_pnl: float
    stdev_daily_pnl: Optional[float]
    sharpe_daily: Optional[float]
    max_drawdown: float
    best_day: float
    worst_day: float

    winning_days: int
    losing_days: int
    flat_days: int
    traded_days: int
    silent_days: int
    fee_modelled_traded_days: int

    orders_offered: int
    orders_submitted: int
    orders_unpriceable: int
    orders_filled: int
    gate_denials: int

    equity_curve: Tuple[Tuple[str, float], ...]
    daily_pnl: Tuple[Tuple[str, float], ...]

    @property
    def complete(self) -> bool:
        """True when the series has no unmarked days and no calendar gaps.

        The two failure modes are different — an unmarked day is a day we
        cannot value, a missing day is a day we never recorded — and both put a
        hole in the same series, so one flag covers "this record is whole".
        """
        return self.unmarked_days == 0 and self.missing_days == 0

    @property
    def hit_rate(self) -> Optional[float]:
        """Winning days over days with a non-zero P&L. None when there are none.

        Flat days are excluded from the denominator rather than counted as
        losses: a day the strategy had no view is not a day it was wrong.
        """
        decided = self.winning_days + self.losing_days
        return self.winning_days / decided if decided else None

    @property
    def blocked_rate(self) -> Optional[float]:
        """Share of offered orders that never reached the market.

        Unpriceable orders plus gate denials, over every order the strategy
        offered. This is a measure of the shadow *environment*, not of the
        strategy: a record built while the kill switch was engaged, or while
        the book feed was down, is not evidence about the tribute at all, and
        this is the number that says so. None when nothing was offered.
        """
        if self.orders_offered <= 0:
            return None
        return (self.orders_unpriceable + self.gate_denials) / self.orders_offered

    @property
    def fill_rate(self) -> Optional[float]:
        if self.orders_submitted <= 0:
            return None
        return self.orders_filled / self.orders_submitted

    def summary_line(self) -> str:
        """One line for an alert or a log. Never the whole story, and says so."""
        sharpe = "n/a" if self.sharpe_daily is None else f"{self.sharpe_daily:.3f}"
        flag = "" if self.complete else "  [INCOMPLETE RECORD]"
        return (
            f"{self.tribute_id}: {self.days}d shadow {self.first_date}..{self.last_date}, "
            f"net {self.cumulative_net_pnl:+.2f} (fees {self.cumulative_fees:.2f}), "
            f"daily Sharpe {sharpe} (unannualised), maxDD {self.max_drawdown:.2f}{flag}"
        )


def shadow_performance(days: "Sequence[ShadowDay]") -> ShadowPerformance:
    """Summarise a benched tribute's daily records.

    Refuses, rather than repairs, four things: an empty record, records for
    more than one tribute, a repeated date, and records out of order. Each is a
    caller bug whose silent handling would produce a plausible number — merging
    two tributes' days, or collapsing a duplicate, gives an answer that looks
    exactly like a real one.

    Calendar gaps and unmarked days are **not** refused: they are facts about a
    real shadow record (a recorder outage, a feed with no price for a held
    instrument) and the honest response is to count them and mark the record
    incomplete, not to refuse to describe it.
    """
    ordered = tuple(days)
    if not ordered:
        raise ShadowPerformanceError(
            "no shadow days: a tribute with no recorded shadow trading has no shadow "
            "performance, and an empty summary would read as a flat one"
        )
    for day in ordered:
        if not isinstance(day, ShadowDay):
            raise ShadowPerformanceError(
                f"shadow performance is computed from ShadowDay records only, got "
                f"{type(day).__name__} — this is the RULES §9 'not stale backtests' "
                "boundary, and it is a type check on purpose"
            )

    tributes = {day.tribute_id for day in ordered}
    if len(tributes) != 1:
        raise ShadowPerformanceError(
            f"days span more than one tribute ({sorted(tributes)}); pooling shadow records "
            "would produce a performance figure belonging to nobody"
        )
    pods = {day.pod_id for day in ordered}
    if len(pods) != 1:
        raise ShadowPerformanceError(
            f"days span more than one pod ({sorted(pods)}); the pod is the mandate the "
            "orders were judged against, so two pods are two experiments"
        )

    dates = [day.date for day in ordered]
    if len(set(dates)) != len(dates):
        repeated = sorted({d for d in dates if dates.count(d) > 1})
        raise ShadowPerformanceError(
            f"repeated date(s) {repeated}: a day counted twice doubles its contribution to "
            "every statistic here. The journal refuses to write one; a caller assembling "
            "records by hand must not either"
        )
    if dates != sorted(dates):
        raise ShadowPerformanceError(
            "days are not in date order; sort them with bench.records.sort_days rather "
            "than relying on this function to guess the intended sequence"
        )

    pnl = [day.net_pnl for day in ordered]
    cumulative: "list[float]" = []
    running = 0.0
    for value in pnl:
        running += value
        cumulative.append(running)

    peak = cumulative[0]
    max_drawdown = 0.0
    for value in cumulative:
        # The peak starts at the first day's cumulative P&L, not at zero: a
        # record that is under water from day one has its drawdown measured
        # from its own high-water mark, the same convention allocator.ladder
        # uses (drawdown from the running peak, not from the worst point ever).
        peak = max(peak, value)
        max_drawdown = min(max_drawdown, value - peak)

    mean = sum(pnl) / len(pnl)
    stdev = _sample_stdev(pnl, mean)
    sharpe = mean / stdev if (stdev is not None and stdev > 0) else None

    first = _iso_date(dates[0])
    last = _iso_date(dates[-1])
    calendar_days = (last - first).days + 1

    return ShadowPerformance(
        tribute_id=next(iter(tributes)),
        pod_id=next(iter(pods)),
        first_date=dates[0],
        last_date=dates[-1],
        days=len(ordered),
        calendar_days=calendar_days,
        missing_days=calendar_days - len(ordered),
        unmarked_days=sum(1 for day in ordered if not day.mark_complete),
        cumulative_net_pnl=running,
        cumulative_realized_pnl=sum(day.realized_pnl for day in ordered),
        cumulative_fees=sum(day.fees for day in ordered),
        mean_daily_pnl=mean,
        stdev_daily_pnl=stdev,
        sharpe_daily=sharpe,
        max_drawdown=max_drawdown,
        best_day=max(pnl),
        worst_day=min(pnl),
        winning_days=sum(1 for value in pnl if value > 0),
        losing_days=sum(1 for value in pnl if value < 0),
        flat_days=sum(1 for value in pnl if value == 0),
        traded_days=sum(1 for day in ordered if day.traded),
        silent_days=sum(1 for day in ordered if day.orders_offered == 0),
        fee_modelled_traded_days=sum(1 for day in ordered if day.traded and day.fees_modelled),
        orders_offered=sum(day.orders_offered for day in ordered),
        orders_submitted=sum(day.orders_submitted for day in ordered),
        orders_unpriceable=sum(day.orders_unpriceable for day in ordered),
        orders_filled=sum(day.orders_filled for day in ordered),
        gate_denials=sum(day.gate_denials for day in ordered),
        equity_curve=tuple(zip(dates, cumulative)),
        daily_pnl=tuple(zip(dates, pnl)),
    )


def _sample_stdev(values: "Sequence[float]", mean: float) -> "Optional[float]":
    """Sample standard deviation (n-1). None for a single day.

    n-1 rather than n because these days are a sample of the tribute's
    behaviour, not the population of it — and because the smaller denominator
    gives the *larger* dispersion, which lowers the Sharpe. Where a choice is
    arbitrary, this package takes the one that flatters less.
    """
    if len(values) < 2:
        return None
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(variance)


def _iso_date(value: str) -> _dt.date:
    return _dt.date.fromisoformat(value)
