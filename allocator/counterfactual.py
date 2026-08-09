"""The dynamic-vs-static counterfactual (SPEC §11, mandatory).

SPEC §11: "**Counterfactual line (mandatory):** dynamic allocator vs. static
equal-risk, plotted permanently in Mission Control. If dynamic adds nothing,
that is the finding and it ships."

**Why this is walk-forward and not a one-shot comparison.** The tempting
implementation is to allocate once over the whole live sample under each policy
and compare. That number is worthless: the dynamic policy's performance scaling
reads the *entire* sample's Sharpe and then "allocates" over the same sample it
just read. It would show the dynamic allocator winning on data it has already
seen — the in-sample overfit this whole project exists to refuse, reintroduced
at the last mile, in the artifact meant to police it.

So the comparison walks forward. At each rebalance date t, both policies see
only observations with ``known_ts <= t``, produce weights, and are scored on
period t+1's realised returns, which neither has seen. The resulting equity
curves are honest out-of-sample lines and can be plotted directly.

This module scores allocations against *already-settled live returns*. It moves
no capital and simulates no fills — the returns being weighted are the pods'
own realised, reconciled numbers, not a re-simulation of their strategies.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from allocator.errors import InsufficientLiveTrackError, PolicyError
from allocator.performance import (
    LiveTrackRecord,
    live_track_record,
    require_live_track_records,
    scenarios_from_live,
)
from allocator.policy import AllocationPolicy
from allocator.regime import RegimeObservation

DEFAULT_MIN_HISTORY = 60


def _truncate(record: LiveTrackRecord, cutoff: _dt.date) -> "Optional[LiveTrackRecord]":
    """A copy of ``record`` holding only observations known on or before ``cutoff``.

    Rebuilt through the public factory, so a truncated record is subject to
    exactly the same live-evidence checks as the original — there is no
    privileged construction path here either.
    """
    kept = [o for o in record.observations if o.known_ts <= cutoff]
    if not kept:
        return None
    return live_track_record(record.pod_id, kept, record.periods_per_year)


class CounterfactualLine:
    """One arm of the comparison: its out-of-sample return path."""

    __slots__ = ("name", "dates", "returns", "policy")

    def __init__(
        self,
        name: str,
        dates: "Tuple[_dt.date, ...]",
        returns: np.ndarray,
        policy: AllocationPolicy,
    ) -> None:
        self.name = name
        self.dates = dates
        self.returns = returns
        self.policy = policy

    def equity_curve(self) -> np.ndarray:
        return np.cumprod(1.0 + self.returns)

    def total_return(self) -> float:
        if self.returns.size == 0:
            raise InsufficientLiveTrackError(f"{self.name}: no out-of-sample periods")
        return float(self.equity_curve()[-1] - 1.0)

    def annualised_sharpe(self, periods_per_year: int) -> "Optional[float]":
        if self.returns.size < 2:
            return None
        sd = float(np.std(self.returns, ddof=1))
        if sd == 0.0:
            return None
        return float(np.mean(self.returns) / sd * math.sqrt(periods_per_year))

    def max_drawdown(self) -> float:
        if self.returns.size == 0:
            raise InsufficientLiveTrackError(f"{self.name}: no out-of-sample periods")
        # High-water mark starts at committed capital, same reasoning as
        # LiveTrackRecord.drawdown_series: measuring from the first already-moved
        # equity point understates a line that loses from the outset.
        equity = np.concatenate(([1.0], self.equity_curve()))
        peaks = np.maximum.accumulate(equity)
        return float(np.min(equity[1:] / peaks[1:] - 1.0))

    def __repr__(self) -> str:
        return f"CounterfactualLine(name={self.name!r}, periods={self.returns.size})"


class DynamicVsStatic:
    """The mandatory SPEC §11 comparison, including its null result."""

    __slots__ = ("dynamic", "static", "periods_per_year", "settled_ts")

    def __init__(
        self,
        dynamic: CounterfactualLine,
        static: CounterfactualLine,
        periods_per_year: int,
        settled_ts: "Tuple[_dt.date, ...]",
    ) -> None:
        self.dynamic = dynamic
        self.static = static
        self.periods_per_year = periods_per_year
        self.settled_ts = settled_ts

    def series(self) -> "Tuple[Dict[str, object], ...]":
        """The per-date rows Mission Control's dynamic-vs-static line consumes.

        One row per out-of-sample period, JSON-serialisable, stable field
        names (this tuple of keys is the contract; changing it is a Mission
        Control change, not a refactor):

        * ``known_ts`` — ISO date on which the row's returns SETTLED. The
          equity point is plotted at the date it became knowable, never at
          the decision date, because a chart is as capable of look-ahead as a
          backtest is.
        * ``decision_ts`` — ISO date of the decision that earned the return
          (the walk-forward cutoff), for drill-down.
        * ``dynamic_return`` / ``static_return`` — that period's realised
          portfolio return per arm.
        * ``dynamic_equity`` / ``static_equity`` — compounded from 1.0.
        * ``dynamic_minus_static`` — the equity gap, the line's headline. A
          gap of ~0 forever is the SPEC §11 null result and ships as-is.
        """
        dynamic_equity = self.dynamic.equity_curve()
        static_equity = self.static.equity_curve()
        rows = []
        for i, settled in enumerate(self.settled_ts):
            rows.append(
                {
                    "known_ts": settled.isoformat(),
                    "decision_ts": self.dynamic.dates[i].isoformat(),
                    "dynamic_return": float(self.dynamic.returns[i]),
                    "static_return": float(self.static.returns[i]),
                    "dynamic_equity": float(dynamic_equity[i]),
                    "static_equity": float(static_equity[i]),
                    "dynamic_minus_static": float(dynamic_equity[i] - static_equity[i]),
                }
            )
        return tuple(rows)

    @property
    def total_return_difference(self) -> float:
        return self.dynamic.total_return() - self.static.total_return()

    def verdict(self) -> str:
        """One line, written so that "it adds nothing" is a sayable outcome."""
        diff = self.total_return_difference
        dyn_sharpe = self.dynamic.annualised_sharpe(self.periods_per_year)
        sta_sharpe = self.static.annualised_sharpe(self.periods_per_year)
        if abs(diff) < 1e-9:
            return (
                "dynamic and static are identical out of sample — the overlays never bound "
                "on this data. Ship the finding."
            )
        sharpe_note = ""
        if dyn_sharpe is not None and sta_sharpe is not None:
            sharpe_note = f"; annualised Sharpe {sta_sharpe:.3f} -> {dyn_sharpe:.3f}"
        if diff > 0.0:
            return (
                f"dynamic adds {diff:.4%} of out-of-sample total return over static "
                f"equal-risk{sharpe_note}"
            )
        return (
            f"dynamic COSTS {-diff:.4%} of out-of-sample total return against static "
            f"equal-risk{sharpe_note}. That is the finding and it ships (SPEC §11)."
        )

    def as_table(self) -> "Dict[str, Dict[str, Optional[float]]]":
        return {
            "dynamic": {
                "total_return": self.dynamic.total_return(),
                "sharpe": self.dynamic.annualised_sharpe(self.periods_per_year),
                "max_drawdown": self.dynamic.max_drawdown(),
            },
            "static": {
                "total_return": self.static.total_return(),
                "sharpe": self.static.annualised_sharpe(self.periods_per_year),
                "max_drawdown": self.static.max_drawdown(),
            },
        }

    def __repr__(self) -> str:
        return f"DynamicVsStatic(verdict={self.verdict()!r})"


def walk_forward_weights(
    records: "Sequence[LiveTrackRecord]",
    policy: AllocationPolicy,
    min_history: int = DEFAULT_MIN_HISTORY,
    regime_history: "Sequence[RegimeObservation]" = (),
) -> "Tuple[Tuple[_dt.date, ...], List[Dict[str, float]], np.ndarray]":
    """Weights chosen at each date from history only, and the next period's returns.

    Returns ``(dates, weights_per_date, realised_next_returns)`` where
    ``realised_next_returns[i]`` is the portfolio return earned by
    ``weights_per_date[i]`` over the period *after* ``dates[i]``.

    ``regime_history`` makes the walk regime-aware: at each decision date the
    allocator sees only observations with ``as_of <= cutoff`` — the same
    truncation the live records get — and the rotation state
    ``(current_regime, last_rotation_on)`` is carried forward across decision
    dates exactly as a live deployment would carry it, advancing only when the
    hysteresis gate actually rotates. Feeding the full regime history to every
    date would let early decisions see later regimes, which is the same
    look-ahead ``_truncate`` exists to prevent on returns.
    """
    # Imported here, not at module scope: allocate.py imports nothing from this
    # module, and keeping the edge one-way avoids a circular import.
    from allocator.allocate import allocate

    recs = require_live_track_records(records)
    if not isinstance(min_history, int) or isinstance(min_history, bool) or min_history < 2:
        raise PolicyError(f"min_history must be an int of at least 2, got {min_history!r}")
    regimes = tuple(regime_history)
    for obs in regimes:
        if type(obs) is not RegimeObservation:
            raise PolicyError(
                f"regime_history must contain RegimeObservation instances, got "
                f"{type(obs).__name__}"
            )

    scenarios = scenarios_from_live(recs)
    calendar = scenarios.known_ts
    panel = scenarios.matrix()
    pod_ids = scenarios.pod_ids

    if len(calendar) <= min_history:
        raise InsufficientLiveTrackError(
            f"walk-forward needs more than min_history={min_history} joint observations, "
            f"got {len(calendar)}. Either the pods are too young to evaluate an allocator on "
            "or min_history is set beyond the data."
        )

    dates: "List[_dt.date]" = []
    chosen: "List[Dict[str, float]]" = []
    realised: "List[float]" = []
    current_regime: "Optional[str]" = None
    last_rotation_on: "Optional[_dt.date]" = None

    for idx in range(min_history - 1, len(calendar) - 1):
        cutoff = calendar[idx]
        truncated = [_truncate(rec, cutoff) for rec in recs]
        if any(t is None for t in truncated):
            continue
        visible_regimes = [o for o in regimes if o.as_of <= cutoff]
        result = allocate(
            [t for t in truncated if t is not None],
            policy=policy,
            regime_history=visible_regimes,
            current_regime=current_regime,
            last_rotation_on=last_rotation_on,
            as_of=cutoff,
        )
        if result.regime_decision.rotated:
            current_regime = result.regime_decision.effective_regime
            last_rotation_on = visible_regimes[-1].as_of
        weights = result.weights
        next_returns = panel[idx + 1]
        portfolio_return = float(
            sum(weights.get(pod, 0.0) * next_returns[j] for j, pod in enumerate(pod_ids))
        )
        dates.append(cutoff)
        chosen.append(dict(weights))
        realised.append(portfolio_return)

    return tuple(dates), chosen, np.array(realised, dtype=float)


def compare_dynamic_vs_static(
    records: "Sequence[LiveTrackRecord]",
    dynamic_policy: "Optional[AllocationPolicy]" = None,
    min_history: int = DEFAULT_MIN_HISTORY,
    regime_history: "Sequence[RegimeObservation]" = (),
) -> DynamicVsStatic:
    """The SPEC §11 mandatory line: dynamic allocator vs static equal-risk.

    The static arm is :meth:`AllocationPolicy.static_baseline` — risk parity
    with performance scaling, regime tilts and the drawdown ladder all switched
    off. Both arms are walked forward over identical dates, so the difference
    between them is attributable to the overlays and nothing else.

    ``regime_history`` reaches the DYNAMIC arm only: the static arm is the
    regime-blind benchmark, so whatever the rotation overlay earns or costs, it
    has to show up against a line that never saw a regime label.
    """
    dynamic = AllocationPolicy() if dynamic_policy is None else dynamic_policy
    if type(dynamic) is not AllocationPolicy:
        raise PolicyError(f"dynamic_policy must be an AllocationPolicy, got {type(dynamic).__name__}")
    static = AllocationPolicy.static_baseline()

    recs = require_live_track_records(records)
    periods = {r.periods_per_year for r in recs}
    if len(periods) != 1:
        raise PolicyError(f"all pods must share one annualisation convention, got {sorted(periods)}")

    dyn_dates, _, dyn_returns = walk_forward_weights(
        recs, dynamic, min_history, regime_history=regime_history
    )
    sta_dates, _, sta_returns = walk_forward_weights(recs, static, min_history)
    if dyn_dates != sta_dates:  # pragma: no cover - identical calendars by construction
        raise PolicyError("dynamic and static arms walked different calendars; comparison invalid")

    # Each decision's return settles at the NEXT joint observation date; the
    # series plots equity there, where it first became knowable.
    calendar = scenarios_from_live(recs).known_ts
    position = {date: i for i, date in enumerate(calendar)}
    settled = tuple(calendar[position[date] + 1] for date in dyn_dates)

    return DynamicVsStatic(
        dynamic=CounterfactualLine("dynamic", dyn_dates, dyn_returns, dynamic),
        static=CounterfactualLine("static equal-risk", sta_dates, sta_returns, static),
        periods_per_year=periods.pop(),
        settled_ts=settled,
    )
