"""The sweep loop: pre-register every cell, then run them (Track J).

Ordering invariant — the whole point of this module
---------------------------------------------------
**Every planned cell is registered as an MLflow trial (via
``cornucopia.trials.TrialRegistry``, kind ``sweep_cell``) before the first
cell executes.** Registration is the increment (``register_trial``: "call it
when the trial is COMMITTED to"), and declaring the grid is the commitment.
Consequences, in the only direction that is safe for N (RULES §2/§7):

* a cell whose strategy RAISES was already counted;
* an aborted sweep leaves its remaining cells counted (status
  ``abandoned`` in the result, trials in MLflow);
* a hard kill (SIGKILL, power loss) mid-execution leaves every planned cell
  counted, because registration finished before execution began;
* if registration itself fails partway, the sweep refuses to execute ANY
  cell — results without counted trials cannot exist. The already-registered
  cells stand as trials (N may only over-complete, never under-count).

The planned grid size is logged before the first cell runs and stamped on
every registered trial (``sweep_planned_cells``), together with ``sweep_id``
and ``sweep_cell_index`` — so an abandoned sweep is visible in MLflow as
"k of M cells share this sweep_id" forever. Pre-registration, applied to
sweeps.

Grid hygiene: the grid is immutable (``sweep.grid``), the harness snapshots
it at construction, exposes no method that accepts more cells, and ``run()``
fires at most once.

Execution assumptions are chosen here, not defaulted into (D-122 defect 2)
-------------------------------------------------------------------------
This harness used to build its ``Engine`` with no ``fill_model``, so every
cell silently took ``arena.fills.ImmediateFillModel`` — every order filled,
in full, at submission. For a pure-taker grid that is defensible; for a
passive one it is the single most flattering assumption a backtest can make,
and it was invisible in the output. ``fill_model_factory`` makes it a
decision: pass one and every cell gets its OWN instance (fill models carry
resting-order state, so a shared instance would leak one cell's working
orders into the next).

The default is unchanged — silently changing what every existing sweep
result meant would be worse than the omission — but it is now a named,
recorded default rather than an absence: every cell's ``RunResult`` carries
``fill_model``, and ``SweepHarness.fill_model_name`` states it up front.

Recorder gaps need no wiring here: ``arena.Engine``'s own default policy
flattens across a blackout, so every cell of every sweep inherits it (D-122
defect 1). A grid run over gapped recorded data therefore no longer credits
its cells with moves that happened while the recorder was dark, and each
cell's ``run_result.gap_report`` says how much was excluded.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Callable, Dict, List, Mapping, Optional

import pandas as pd

from arena.costs import CostModel
from arena.engine import Engine, Strategy
from arena.events import build_event_stream
from arena.fills import FillModel, ImmediateFillModel
from arena.gaps import POLICY_FLATTEN
from arena.results import RunResult
from cornucopia.trials import TrialRegistry
from gamemaker.deflation import sharpe_ratio

from sweep.grid import ParameterGrid
from sweep.results import (
    STATUS_ABANDONED,
    STATUS_FAILED,
    STATUS_FINISHED,
    CellResult,
    SweepResult,
)

log = logging.getLogger("sweep.harness")

ON_ERROR_CONTINUE = "continue"
ON_ERROR_ABORT = "abort"

StrategyFactory = Any  # Callable[[Dict[str, Any]], Strategy] — kept loose for duck-typing


def _per_period_returns(run_result: RunResult) -> pd.Series:
    """Simple returns between consecutive equity-curve rows (the shared event clock)."""
    curve = run_result.equity_curve
    equity = curve["equity"].to_numpy(dtype=float)
    returns = equity[1:] / equity[:-1] - 1.0
    return pd.Series(returns, index=pd.Index(curve["known_ts"].iloc[1:], name="known_ts"))


def _cell_sharpe(returns: pd.Series) -> Optional[float]:
    """Per-period Sharpe via the gamemaker definition; None where undefined."""
    try:
        return sharpe_ratio(returns)
    except ValueError:
        # <2 observations, zero variance (e.g. the strategy never traded), or
        # non-finite returns: no Sharpe, but the cell stays in the record and
        # was already counted as a trial.
        return None


class SweepHarness:
    """Runs one declared grid through ``arena.Engine``, every cell a trial.

    Args:
        grid: the declared cells (``sweep.grid.ParameterGrid``). Snapshotted
            here; nothing can be added afterwards.
        strategy_factory: callable taking one cell's params dict and returning
            an ``arena.Strategy``. Called once per cell, AFTER registration.
        frames: channel-name -> schema-shaped dataframe (synthetic or
            recorded), merged once into one known_ts-ordered event stream that
            every cell replays — the shared clock the Gamemakers align on.
        cost_model: the ``arena.CostModel`` callable. Wire the REAL cost stack
            via ``sweep.adapter.arena_cost_model`` (the Track J default usage);
            tests may inject fakes.
        registry: ``cornucopia.trials.TrialRegistry`` — THE counter. Inject a
            fake-client registry in tests.
        tribute_id / family / district / git_sha: trial identity (SPEC §16
            mandatory tags); ``kind`` is always ``sweep_cell``.
        data_start / data_end: ISO dates for the mandatory tags; by default
            derived from the event stream's known_ts span.
        starting_cash: per-cell Engine starting cash.
        on_error: ``"continue"`` (default) records the failed cell and keeps
            going; ``"abort"`` stops the sweep — remaining cells are recorded
            ``abandoned`` (they are already trials either way).
        sweep_id: stamp shared by all cells of this sweep; autogenerated by
            default, injectable for reproducible tests.
        fill_model_factory: zero-argument callable returning a FRESH
            ``arena.fills.FillModel`` per cell (e.g. ``QueueFillModel``).
            Required to be a factory rather than an instance because fill
            models hold resting-order state: one instance shared across
            cells would carry cell *k*'s working orders into cell *k+1* and
            fill them off the next cell's events. ``None`` (default) keeps
            the Engine's own default, the optimistic immediate model — see
            the module docstring.
        gap_policy: what every cell does about recorder blackouts
            (``arena.gaps``); defaults to the Engine's flatten policy.
    """

    def __init__(
        self,
        *,
        grid: ParameterGrid,
        strategy_factory: StrategyFactory,
        frames: Mapping[str, pd.DataFrame],
        cost_model: CostModel,
        registry: TrialRegistry,
        tribute_id: str,
        family: str,
        district: str,
        git_sha: str,
        data_start: Optional[str] = None,
        data_end: Optional[str] = None,
        starting_cash: float = 1_000_000.0,
        on_error: str = ON_ERROR_CONTINUE,
        sweep_id: Optional[str] = None,
        fill_model_factory: Optional[Callable[[], FillModel]] = None,
        gap_policy: str = POLICY_FLATTEN,
    ) -> None:
        if not isinstance(grid, ParameterGrid):
            raise TypeError(
                f"grid must be a sweep.ParameterGrid (declared up front), got {type(grid)!r}"
            )
        if on_error not in (ON_ERROR_CONTINUE, ON_ERROR_ABORT):
            raise ValueError(
                f"on_error must be {ON_ERROR_CONTINUE!r} or {ON_ERROR_ABORT!r}, got {on_error!r}"
            )
        self._grid = grid
        self._cells: List[Dict[str, Any]] = list(grid)  # the snapshot run() executes
        self._strategy_factory = strategy_factory
        self._cost_model = cost_model
        self._registry = registry
        self._tribute_id = tribute_id
        self._family = family
        self._district = district
        self._git_sha = git_sha
        self._starting_cash = starting_cash
        self._on_error = on_error
        self._sweep_id = sweep_id or uuid.uuid4().hex[:12]
        self._fill_model_factory = fill_model_factory
        self._gap_policy = gap_policy
        self._ran = False

        self._events = build_event_stream(frames)
        if not self._events:
            raise ValueError("frames produced an empty event stream — nothing to run cells on")
        known = [event.known_ts for event in self._events]
        self._data_start = data_start or min(known).date().isoformat()
        self._data_end = data_end or max(known).date().isoformat()

    @property
    def sweep_id(self) -> str:
        return self._sweep_id

    @property
    def planned_cells(self) -> int:
        return len(self._cells)

    @property
    def fill_model_name(self) -> str:
        """Which fill assumption every cell of this sweep will run under.

        Stated up front so a sweep's execution assumption is legible before
        it runs, not only recoverable afterwards from a cell's RunResult.
        """
        if self._fill_model_factory is None:
            return ImmediateFillModel.name
        return self._fill_model_factory().name

    @property
    def gap_policy(self) -> str:
        return self._gap_policy

    def run(self) -> SweepResult:
        """Register the whole grid, then execute it. Callable exactly once."""
        if self._ran:
            raise RuntimeError(
                "this sweep has already run — a grid runs exactly once; new cells "
                "mean a new grid, a new harness, and freshly registered trials"
            )
        self._ran = True

        planned = len(self._cells)
        log.info(
            "sweep %s: PLANNED grid size = %d cells (tribute=%s family=%s district=%s "
            "data=%s..%s fill_model=%s gap_policy=%s) — registering every cell "
            "before the first one runs",
            self._sweep_id, planned, self._tribute_id, self._family, self._district,
            self._data_start, self._data_end, self.fill_model_name, self._gap_policy,
        )

        run_ids = self._register_all(planned)
        return self._execute_all(run_ids)

    def _register_all(self, planned: int) -> List[str]:
        """Register every planned cell as a trial. Nothing executes before this ends.

        A registration failure propagates: the sweep then never executes any
        cell, so no result can exist for an uncounted trial. Cells registered
        before the failure stand — the counter only ever over-completes.
        """
        run_ids: List[str] = []
        for index, params in enumerate(self._cells):
            run_id = self._registry.register_trial(
                tribute_id=self._tribute_id,
                family=self._family,
                district=self._district,
                kind="sweep_cell",
                git_sha=self._git_sha,
                data_start=self._data_start,
                data_end=self._data_end,
                params={
                    **params,
                    "sweep_id": self._sweep_id,
                    "sweep_cell_index": index,
                    "sweep_planned_cells": planned,
                },
            )
            run_ids.append(run_id)
        log.info("sweep %s: all %d cells registered as trials", self._sweep_id, planned)
        return run_ids

    def _execute_all(self, run_ids: List[str]) -> SweepResult:
        cells: List[CellResult] = []
        aborted = False
        for index, params in enumerate(self._cells):
            if aborted:
                cells.append(CellResult(
                    index=index, params=params, run_id=run_ids[index],
                    status=STATUS_ABANDONED,
                    error="sweep aborted before this cell ran (on_error='abort')",
                ))
                continue
            try:
                cells.append(self._run_cell(index, params, run_ids[index]))
            except Exception as exc:  # noqa: BLE001 — a cell that errors is still a trial (RULES §7)
                log.warning("sweep %s: cell %d failed: %s", self._sweep_id, index, exc)
                cells.append(CellResult(
                    index=index, params=params, run_id=run_ids[index],
                    status=STATUS_FAILED, error=f"{type(exc).__name__}: {exc}",
                ))
                if self._on_error == ON_ERROR_ABORT:
                    aborted = True

        result = SweepResult(
            sweep_id=self._sweep_id, planned_cells=len(self._cells), cells=tuple(cells),
        )
        counts = result.by_status()
        log.info(
            "sweep %s: done — %d finished, %d failed, %d abandoned (all %d are trials)",
            self._sweep_id, counts[STATUS_FINISHED], counts[STATUS_FAILED],
            counts[STATUS_ABANDONED], len(self._cells),
        )
        return result

    def _run_cell(self, index: int, params: Dict[str, Any], run_id: str) -> CellResult:
        strategy: Strategy = self._strategy_factory(dict(params))
        engine = Engine(
            self._events,
            strategy,
            self._cost_model,
            starting_cash=self._starting_cash,
            # A fresh fill model per cell: these carry resting-order state,
            # and one instance shared across cells would fill cell k's
            # working orders off cell k+1's events.
            fill_model=(
                self._fill_model_factory() if self._fill_model_factory is not None else None
            ),
            gap_policy=self._gap_policy,
        )
        run_result = engine.run()
        returns = _per_period_returns(run_result)
        return CellResult(
            index=index, params=params, run_id=run_id, status=STATUS_FINISHED,
            run_result=run_result, returns=returns, sharpe=_cell_sharpe(returns),
        )
