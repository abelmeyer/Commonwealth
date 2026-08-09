"""The fill-assumption spread: run both bounds, report the disagreement.

A backtest reports one number. That number is a joint claim about the
strategy *and* about how its orders filled, and only one of those two has
been tested. This module separates them, in the only way available without
live fills: run the same strategy over the same events under the optimistic
and the conservative fill model, and report the gap.

**The gap is the output.** Not the optimistic P&L (a strategy that is always
first in the queue), not the conservative P&L (one that is always last and
never helped by a cancellation) — the *interval*, and how much of the
headline result sits inside it. Two strategies with identical optimistic
Sharpe are not equally believable if one of them keeps its P&L under the
queue model and the other loses all of it: the second was never trading a
signal, it was trading a queue position it had assumed rather than earned.
Read ``pnl_retained`` as "the share of the optimistic result that survives
being pessimistic about fills" and ``pnl_spread`` as the P&L riding on the
fill assumption alone.

This is a *bound*, not an estimate, and it is worth being clear about which:
nothing here has been calibrated against real fills, because there are none
yet (D-095: every cost parameter in this project is still a documented
guess). What the spread gives you today is the width of your ignorance,
which is the honest thing to report while it stays unmeasured — and the
quantity that should shrink, and be checked, once live fills exist (SPEC
§12).

Both runs share one event list and one cost model but must NOT share a
strategy object: the reference strategies carry trailing-window state, and
reusing an instance would let the first run's history contaminate the
second. ``run_fill_spread`` therefore takes a *factory*, and the same
discipline applies to any caller building the two runs by hand.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from arena.costs import CostModel
from arena.engine import Engine, Strategy
from arena.events import MarketEvent
from arena.fills import QueueFillModel, TouchFillModel
from arena.latency import ZERO_LATENCY, LatencyModel
from arena.results import RunResult


@dataclass(frozen=True)
class FillSpread:
    """Two runs of one strategy, and the distance between them."""

    optimistic: RunResult
    conservative: RunResult

    @property
    def pnl_optimistic(self) -> float:
        return self.optimistic.ending_equity - self.optimistic.starting_cash

    @property
    def pnl_conservative(self) -> float:
        return self.conservative.ending_equity - self.conservative.starting_cash

    @property
    def pnl_spread(self) -> float:
        """P&L attributable to the fill assumption alone, optimistic minus queue."""
        return self.pnl_optimistic - self.pnl_conservative

    @property
    def pnl_retained(self) -> Optional[float]:
        """Share of the optimistic P&L that survives the queue model.

        ``None`` when the optimistic run made no money — the ratio would be
        meaningless (or infinite) and a metric that quietly returns 0.0 there
        reads as "lost everything" when it means "there was nothing to lose".
        1.0 means fills cost nothing; 0.0 means the entire result was the
        fill assumption; negative means the queue model turned the strategy
        into a loser.
        """
        if self.pnl_optimistic == 0:
            return None
        return self.pnl_conservative / self.pnl_optimistic

    @property
    def fill_rate_optimistic(self) -> float:
        return self.optimistic.fill_rate

    @property
    def fill_rate_conservative(self) -> float:
        return self.conservative.fill_rate

    @property
    def fill_rate_spread(self) -> float:
        """How many of the naive model's fills the queue model refuses."""
        return self.fill_rate_optimistic - self.fill_rate_conservative

    @property
    def notional_spread(self) -> float:
        return self.optimistic.total_notional - self.conservative.total_notional

    def as_dict(self) -> Dict[str, float]:
        """Flat, MLflow-loggable metrics (CLAUDE.md: every run logs a trial)."""
        return {
            "pnl_optimistic": self.pnl_optimistic,
            "pnl_conservative": self.pnl_conservative,
            "pnl_spread": self.pnl_spread,
            "pnl_retained": (
                float("nan") if self.pnl_retained is None else self.pnl_retained
            ),
            "fill_rate_optimistic": self.fill_rate_optimistic,
            "fill_rate_conservative": self.fill_rate_conservative,
            "fill_rate_spread": self.fill_rate_spread,
            "notional_optimistic": self.optimistic.total_notional,
            "notional_conservative": self.conservative.total_notional,
            "notional_spread": self.notional_spread,
            "turnover_optimistic": self.optimistic.turnover,
            "turnover_conservative": self.conservative.turnover,
            "unfilled_orders_optimistic": float(self.optimistic.unfilled_orders),
            "unfilled_orders_conservative": float(self.conservative.unfilled_orders),
        }

    def summary(self) -> str:
        """One human-readable paragraph — for run logs and tribute records."""
        retained = self.pnl_retained
        retained_txt = "n/a (optimistic P&L was zero)" if retained is None else f"{retained:.1%}"
        return (
            f"Fill-assumption spread over {self.optimistic.submitted_orders} orders: "
            f"P&L {self.pnl_optimistic:,.2f} optimistic vs "
            f"{self.pnl_conservative:,.2f} under the queue model "
            f"(spread {self.pnl_spread:,.2f}; retained {retained_txt}). "
            f"Fill rate {self.fill_rate_optimistic:.1%} -> "
            f"{self.fill_rate_conservative:.1%}."
        )


def fill_assumption_spread(
    optimistic: RunResult, conservative: RunResult
) -> FillSpread:
    """Pair two already-completed runs of the same strategy.

    Guards the one mistake that makes the whole comparison meaningless —
    comparing runs with different starting capital, which would put the two
    P&Ls on different scales and quietly change the sign of the spread.
    """
    if optimistic.starting_cash != conservative.starting_cash:
        raise ValueError(
            "the two runs must start from the same capital to be comparable: "
            f"{optimistic.starting_cash!r} vs {conservative.starting_cash!r}"
        )
    return FillSpread(optimistic=optimistic, conservative=conservative)


def run_fill_spread(
    events: List[MarketEvent],
    strategy_factory: Callable[[], Strategy],
    cost_model: CostModel,
    *,
    latency: Optional[LatencyModel] = None,
    cancel_ahead_fraction: float = 0.0,
    starting_cash: float = 1_000_000.0,
) -> FillSpread:
    """Run one strategy under both fill models and return the spread.

    ``latency`` applies identically to both runs, so the interval isolates
    the queue assumption rather than mixing it with a latency assumption.
    Vary latency by calling this twice, not by giving the two models
    different delays.
    """
    latency = latency if latency is not None else ZERO_LATENCY

    optimistic = Engine(
        events,
        strategy_factory(),
        cost_model,
        starting_cash=starting_cash,
        fill_model=TouchFillModel(latency=latency),
    ).run()
    conservative = Engine(
        events,
        strategy_factory(),
        cost_model,
        starting_cash=starting_cash,
        fill_model=QueueFillModel(
            latency=latency, cancel_ahead_fraction=cancel_ahead_fraction
        ),
    ).run()
    return fill_assumption_spread(optimistic, conservative)
