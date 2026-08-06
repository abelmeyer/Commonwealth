"""Sweep outputs in the shape the Gamemakers consume — no glue required.

* ``SweepResult.returns_matrix()`` is the T×N per-period returns matrix
  ``gamemaker.pbo.probability_of_backtest_overfitting`` takes directly:
  rows are the shared event clock (every cell runs the same event stream,
  so alignment is by construction), columns are finished cells.
* ``SweepResult.sharpe_variance()`` is the cross-cell variance of per-period
  Sharpe ratios — the ``sr_variance`` argument of
  ``gamemaker.deflation.deflated_sharpe_ratio``. Per-cell Sharpes are
  computed WITH ``gamemaker.deflation.sharpe_ratio`` (imported, not
  reimplemented) so the definition cannot drift from the one the DSR uses.
* ``CellResult.returns`` is the per-cell returns series the DSR takes.

Every planned cell appears in ``cells`` exactly once, whatever happened to
it — finished, failed, or abandoned — each carrying the MLflow ``run_id`` it
was registered under. The result object has no way to drop a cell; the
statistics methods skip non-finished cells but the record keeps them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

import numpy as np
import pandas as pd

from arena.results import RunResult

STATUS_FINISHED = "finished"
STATUS_FAILED = "failed"
STATUS_ABANDONED = "abandoned"


@dataclass(frozen=True)
class CellResult:
    """One cell of the sweep: its identity, outcome, and (if finished) output."""

    index: int  # position in the declared grid == sweep_cell_index param
    params: Mapping[str, Any]
    run_id: str  # the MLflow run this cell was registered under — every status has one
    status: str  # STATUS_FINISHED | STATUS_FAILED | STATUS_ABANDONED
    error: Optional[str] = None  # "<ExceptionType>: <message>" for failed cells
    run_result: Optional[RunResult] = None
    returns: Optional[pd.Series] = None  # per-period simple returns, index = known_ts
    sharpe: Optional[float] = None  # per-period Sharpe (gamemaker definition); None if undefined


@dataclass(frozen=True)
class SweepResult:
    """The whole sweep: one entry per planned cell, plus Gamemaker-ready views."""

    sweep_id: str
    planned_cells: int
    cells: Tuple[CellResult, ...]

    def __post_init__(self) -> None:
        if len(self.cells) != self.planned_cells:
            raise ValueError(
                f"result carries {len(self.cells)} cells but the declared grid had "
                f"{self.planned_cells} — every planned cell must appear exactly once"
            )

    def finished(self) -> Tuple[CellResult, ...]:
        return tuple(c for c in self.cells if c.status == STATUS_FINISHED)

    def by_status(self) -> Dict[str, int]:
        counts = {STATUS_FINISHED: 0, STATUS_FAILED: 0, STATUS_ABANDONED: 0}
        for cell in self.cells:
            counts[cell.status] += 1
        return counts

    def returns_for(self, index: int) -> pd.Series:
        """Per-period returns of one finished cell — the DSR's input series."""
        cell = self.cells[index]
        if cell.returns is None:
            raise ValueError(f"cell {index} has no returns (status={cell.status!r})")
        return cell.returns

    def returns_matrix(self) -> pd.DataFrame:
        """T×N matrix for ``gamemaker.pbo``: rows = shared clock, cols = finished cells.

        Column labels are grid cell indices, so a PBO in-sample winner maps
        straight back to ``cells[label].params``. Alignment is asserted, not
        assumed: every finished cell must sit on the identical known_ts
        sequence (guaranteed when all cells ran the same event stream).
        """
        done = self.finished()
        if not done:
            raise ValueError("no finished cells — nothing to build a returns matrix from")
        first = done[0].returns
        for cell in done[1:]:
            if len(cell.returns) != len(first) or not cell.returns.index.equals(first.index):
                raise ValueError(
                    f"cell {cell.index} returns are not aligned with cell "
                    f"{done[0].index} — cells did not share one event clock"
                )
        return pd.DataFrame({cell.index: cell.returns.to_numpy() for cell in done},
                            index=first.index.copy())

    def sharpes(self) -> pd.Series:
        """Per-period Sharpe per finished cell (index = grid cell index).

        Cells whose Sharpe is undefined (fewer than 2 returns, or zero
        variance — e.g. a strategy that never traded) are omitted; they
        remain in ``cells`` and in the trial count.
        """
        data = {c.index: c.sharpe for c in self.finished() if c.sharpe is not None}
        return pd.Series(data, dtype=float)

    def sharpe_variance(self) -> float:
        """Cross-cell sample variance of Sharpe ratios — the DSR's ``sr_variance``."""
        sharpes = self.sharpes()
        if len(sharpes) < 2:
            raise ValueError(
                f"need >= 2 finished cells with defined Sharpe for a variance, "
                f"got {len(sharpes)}"
            )
        return float(np.var(sharpes.to_numpy(), ddof=1))
