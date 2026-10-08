"""The District 3 hold-to-settlement sweep: T-0008's runner (D-183 choice 3, D-203).

Plain English: T-0008 buys the favourite side of a 15-minute Kalshi crypto
market eight minutes before it closes and holds it until the market settles
at 100 or 0 cents. The Arena's engine prices trades that cross a spread and
are marked continuously; this trade has one entry, no exit order and a
payout decided by the venue. So this runner replays the candles through the
SAME strategy class the binding names, and prices every order it emits with
``costs.d3_settlement.settle_order`` (RULES Amendment 7) instead of the
Arena's cost stack.

**The counter comes first.** Every declared cell is registered with
``cornucopia.trials.TrialRegistry`` before the first candle is replayed —
the ordering ``sweep.harness`` and :class:`funnel.sweeps.MatrixSweepRunner`
already enforce. A cell that later produces nothing still counted.

**What the strategy can see.** Only the ``kalshi_candles`` channel, as one
stream sorted on ``known_ts`` (``arena.events.build_event_stream``). The
resolutions channel is never offered to it; it is read only by
``settle_order``, after the order exists, to credit the settlement — outcome
accounting, the same role funding accrual plays in D1. A resolution whose
``known_ts`` is not strictly after the entry bucket is refused (never
credited) and counted, because crediting it would mean the market had
settled before we could have entered.

**What a row of the returns matrix is.** One UTC day, by the day of the
settlement's ``known_ts`` (the day the P&L was realised). A cell's return
for a day is that day's settled P&L divided by the capital those positions
put at risk (entry price + fee per contract); a day on which the cell held
no settled position returns 0 (it held cash). Days span every UTC day the
candles cover, so all cells share one clock. Unresolved positions (no
resolution inside the window) are marked by ``settle_order`` and reported
separately, never mixed into the settled book (the manifest's exit rule);
voided markets are a wash and are counted, not returned.

**Label horizon.** A position lives at most one market (15 minutes) and is
booked on its settlement day, so its label spans at most one day boundary:
the purged-CV label horizon (and embargo floor) is 1 row.

**No holdout path.** The runner consumes the frames it is handed —
``funnel.data`` has already clamped them to the readable window — and has no
argument, attribute or branch through which holdout data could arrive
(RULES §1).
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from arena.engine import EventContext
from arena.events import build_event_stream
from arena.portfolio import Portfolio
from cornucopia.kalshi.backfill_schemas import (
    CHANNEL_KALSHI_CANDLES,
    CHANNEL_KALSHI_RESOLUTIONS_HIST,
)
from cornucopia.recorder import schemas as S
from cornucopia.trials import TrialRegistry
from costs.d3_settlement import RESULT_UNRESOLVED, RESULT_VOID, D3Settlement, settle_order
from sweep.grid import ParameterGrid

from funnel.sweeps import SweepOutcome, SweepRunner, TrialRef, _build_sweep_output

#: One row = one UTC day; a position's label spans at most one day boundary.
D3_LABEL_HORIZON_ROWS = 1

SOURCE = "d3 hold-to-settlement (costs.d3_settlement, RULES Amendment 7)"


def _utc(ts: Any) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


class D3SettlementSweepRunner(SweepRunner):
    """Runs a D3 hold-to-settlement tribute's declared grid.

    Args:
        grid: the declared, immutable ``sweep.ParameterGrid``.
        strategy_factory: ``(params, symbols) -> strategy`` — the binding's
            own factory, so the strategy is the shared package (no copy).
        symbols: the resolved market universe.
        frames: channel -> dataframe; must hold ``kalshi_candles`` and may
            hold ``kalshi_resolutions_hist``, both already clamped to the
            readable window by ``funnel.data``.
        registry: ``cornucopia.trials.TrialRegistry`` — THE counter.
        tribute_id / family / district / git_sha: trial identity.
        regime_labels: one label per UTC day, for SPEC §8 step 5 (omit →
            NOT_RUN, as for every other district today).
    """

    def __init__(
        self,
        *,
        grid: ParameterGrid,
        strategy_factory: Callable[[Mapping[str, Any], Sequence[str]], Any],
        symbols: Sequence[str],
        frames: Mapping[str, pd.DataFrame],
        registry: TrialRegistry,
        tribute_id: str,
        family: str,
        district: str,
        git_sha: str,
        regime_labels: Optional[Sequence[Any]] = None,
    ) -> None:
        candles = frames.get(CHANNEL_KALSHI_CANDLES)
        if candles is None or len(candles) == 0:
            raise ValueError(
                f"a D3 settlement sweep needs {CHANNEL_KALSHI_CANDLES!r} rows in the "
                "readable window; none were loaded"
            )
        if len(grid) < 1:
            raise ValueError("an empty grid is not a sweep")
        self.frames = dict(frames)
        self._grid = grid
        self._factory = strategy_factory
        self._symbols = tuple(symbols)
        self._registry = registry
        self._tribute_id = tribute_id
        self._family = family
        self._district = district
        self._git_sha = git_sha
        self._regime_labels = regime_labels
        self._ran = False

        known = candles[S.KNOWN_TS].map(_utc)
        self._days = pd.date_range(
            known.min().normalize(), known.max().normalize(), freq="D"
        )
        if len(self._days) < 2:
            raise ValueError(
                "a D3 settlement sweep needs candles on at least two UTC days — one "
                "row per day is the returns matrix, and a single row cannot be judged; "
                "refused before any trial is registered"
            )
        self._data_start = self._days[0].date().isoformat()
        self._data_end = self._days[-1].date().isoformat()

    # -- the walk -------------------------------------------------------------

    def run(self) -> SweepOutcome:
        if self._ran:
            raise RuntimeError(
                "this sweep has already run — a grid runs exactly once; new cells "
                "mean a new runner and freshly registered trials"
            )
        self._ran = True

        planned = len(self._grid)
        cells = [dict(cell) for cell in self._grid]

        # 1. The counter, before any result exists.
        trials: List[TrialRef] = []
        for index, params in enumerate(cells):
            run_id = self._registry.register_trial(
                tribute_id=self._tribute_id,
                family=self._family,
                district=self._district,
                kind="sweep_cell",
                git_sha=self._git_sha,
                data_start=self._data_start,
                data_end=self._data_end,
                params={**params, "sweep_cell_index": index, "sweep_planned_cells": planned},
            )
            trials.append(TrialRef(run_id=run_id, kind="sweep_cell", cell_index=index, params=params))

        # 2. The replay: candles only, one shared stream for every cell.
        candles = self.frames[CHANNEL_KALSHI_CANDLES]
        events = build_event_stream({CHANNEL_KALSHI_CANDLES: candles})
        by_market = {m: g for m, g in candles.groupby(S.SYMBOL, sort=False)}
        resolutions = self._resolutions()

        columns: List[pd.Series] = []
        finished: List[int] = []
        per_cell: List[Dict[str, Any]] = []
        for index, params in enumerate(cells):
            try:
                strategy = self._factory(params, list(self._symbols))
            except Exception as exc:  # noqa: BLE001 - a cell that cannot exist still counted
                per_cell.append(
                    {"params": dict(params), "status": "failed", "error": f"{type(exc).__name__}: {exc}"}
                )
                trials[index] = TrialRef(
                    run_id=trials[index].run_id, kind="sweep_cell", cell_index=index,
                    params=params, status="failed",
                )
                continue
            series, summary = self._run_cell(params, strategy, events, by_market, resolutions)
            columns.append(series)
            finished.append(index)
            per_cell.append(summary)

        if not columns:
            raise ValueError(
                f"none of the {planned} declared cells could be built — every one is "
                "still a registered trial; see per-cell errors: "
                + "; ".join(c.get("error", "") for c in per_cell[:3])
            )

        # A settlement booked after the last candle day extends that cell's
        # clock; every other cell held cash that day, so its return is 0.
        matrix = pd.concat(columns, axis=1).sort_index().fillna(0.0)
        matrix.columns = finished

        sweep_output = _build_sweep_output(
            matrix=matrix,
            param_grid=[cells[i] for i in finished],
            tribute_id=self._tribute_id,
            family=self._family,
            district=self._district,
            registry=self._registry,
            sr_variance=None,  # estimated by the gauntlet from these columns
            label_horizon_bars=D3_LABEL_HORIZON_ROWS,
            regime_labels=self._regime_labels,
        )
        chosen = per_cell[finished[sweep_output.selected_index]]
        return SweepOutcome(
            sweep_output=sweep_output,
            trials=tuple(trials),
            planned_cells=planned,
            n_trades=int(chosen["settled"]),
            total_return_pct=chosen["return_on_risk_pct"],
            data_start=self._data_start,
            data_end=self._data_end,
            label_horizon_bars=D3_LABEL_HORIZON_ROWS,
            embargo_bars=D3_LABEL_HORIZON_ROWS,
            returns_index=pd.DatetimeIndex(matrix.index),
            detail={
                "source": SOURCE,
                "n_configs": planned,
                "n_failed_cells": planned - len(finished),
                "row": "one UTC day, by the settlement's known_ts",
                "selected_cell": chosen,
                "per_cell": per_cell,
            },
        )

    # -- pieces ---------------------------------------------------------------

    def _resolutions(self) -> Dict[str, pd.Series]:
        frame = self.frames.get(CHANNEL_KALSHI_RESOLUTIONS_HIST)
        if frame is None or len(frame) == 0:
            return {}
        # One resolution per market; if the tape ever holds two, the earliest
        # known one is the settlement anyone could first have acted on.
        ordered = frame.sort_values(S.KNOWN_TS)
        return {m: g.iloc[0] for m, g in ordered.groupby(S.SYMBOL, sort=False)}

    def _run_cell(
        self,
        params: Mapping[str, Any],
        strategy: Any,
        events: Sequence[Any],
        by_market: Mapping[str, pd.DataFrame],
        resolutions: Mapping[str, pd.Series],
    ) -> Tuple[pd.Series, Dict[str, Any]]:
        portfolio = Portfolio(0.0)  # read-only context; the strategy never sizes off it
        settled: List[D3Settlement] = []
        counts: Counter = Counter()

        for event in events:
            ctx = EventContext(
                event=event, known_ts=event.known_ts, mid_prices={}, portfolio=portfolio
            )
            for order in strategy(ctx) or ():
                counts["orders"] += 1
                market = order.asset
                resolution = resolutions.get(market)
                if resolution is not None and not (
                    _utc(resolution[S.KNOWN_TS]) > _utc(order.known_ts)
                ):
                    counts["refused_settled_before_entry"] += 1
                    continue
                fill = settle_order(order, by_market.get(market, pd.DataFrame()), resolution)
                if fill is None:
                    counts["no_fill"] += 1
                elif fill.result == RESULT_UNRESOLVED:
                    counts["unresolved"] += 1
                elif fill.result == RESULT_VOID:
                    counts["void"] += 1
                else:
                    settled.append(fill)

        pnl = pd.Series(0.0, index=self._days)
        risk = pd.Series(0.0, index=self._days)
        wins = 0
        for fill in settled:
            day = _utc(fill.settle_known_ts).normalize()
            if day not in pnl.index:  # settled after the last candle day: still inside the window
                pnl.loc[day] = 0.0
                risk.loc[day] = 0.0
            pnl.loc[day] += fill.pnl_usd
            risk.loc[day] += fill.entry_price_cents / 100.0 * fill.contracts + fill.fee_usd
            wins += int(fill.pnl_usd > 0)
        pnl = pnl.sort_index()
        risk = risk.reindex(pnl.index)
        returns = (pnl / risk.where(risk > 0)).fillna(0.0)
        total_risk = float(risk.sum())
        summary = {
            "params": dict(params),
            "status": "finished",
            "orders": int(counts["orders"]),
            "settled": len(settled),
            "wins": wins,
            "unresolved": int(counts["unresolved"]),
            "void": int(counts["void"]),
            "no_fill": int(counts["no_fill"]),
            "refused_settled_before_entry": int(counts["refused_settled_before_entry"]),
            "pnl_usd": float(pnl.sum()),
            "capital_at_risk_usd": total_risk,
            "return_on_risk_pct": (float(pnl.sum()) / total_risk * 100.0) if total_risk > 0 else None,
        }
        return returns.rename(None), summary


__all__ = ["D3SettlementSweepRunner", "D3_LABEL_HORIZON_ROWS"]
