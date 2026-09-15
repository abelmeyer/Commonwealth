"""Getting from a declared parameter grid to something the Gamemakers can judge.

SPEC §8 steps 2-6 take a T×N returns matrix (``gamemaker.gauntlet.SweepOutput``).
Producing one means running a sweep, and running a sweep means registering
trials — the one number the whole tournament's honesty rests on. This module
is the seam between those two facts, and it enforces the same ordering
invariant ``sweep.harness`` does: **every planned cell is a registered trial
before any result exists**.

Two runners ship here, both satisfying :class:`SweepRunner`:

:class:`ArenaSweepRunner`
    The real path. Wraps ``sweep.SweepHarness``, which replays one shared
    event stream through ``arena.Engine`` for every cell against the injected
    cost model, and pre-registers the whole grid through
    ``cornucopia.trials.TrialRegistry`` before the first cell runs.

:class:`MatrixSweepRunner`
    For a tribute whose per-period returns were produced outside the Arena —
    the synthetic rehearsal tributes in :mod:`funnel.rehearsal`, and any
    externally-computed return series. It buys no exemption from the counter:
    it registers every column as a ``sweep_cell`` trial, all of them, before
    it returns anything.

Neither runner knows what the locked holdout is. They consume the frames or
the matrix the caller hands over and nothing else; there is no argument, no
attribute and no branch in this module through which holdout data could
arrive (RULES §1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from cornucopia.trials import TrialRegistry
from gamemaker.gauntlet import SweepOutput, column_sharpes
from sweep.grid import ParameterGrid
from sweep.harness import SweepHarness
from sweep.results import SweepResult

from funnel.errors import UncountedTrialsError


@dataclass(frozen=True)
class TrialRef:
    """One registered trial, as it lands on the tribute record.

    ``run_id`` is the MLflow run the trial was registered under. Every cell of
    every sweep gets one, whatever happened to the cell afterwards — a failed
    or abandoned cell raised the bar for everyone exactly like a finished one
    (RULES §7).
    """

    run_id: str
    kind: str  # cornucopia.trials.TRIAL_KINDS
    cell_index: int
    params: Mapping[str, Any] = field(default_factory=dict)
    status: str = "registered"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_id": self.run_id,
            "kind": self.kind,
            "cell_index": self.cell_index,
            "params": dict(self.params),
            "status": self.status,
        }


@dataclass(frozen=True)
class SweepOutcome:
    """Everything the funnel needs from a sweep, in one object.

    ``sweep_output`` is the Gamemakers' input. The rest is what the
    Prosecutor's dossier needs and the Gamemakers do not carry: how many
    trades the judged configuration actually took, what it returned, the
    window it ran over, and the fold geometry in bars.
    """

    sweep_output: SweepOutput
    trials: Tuple[TrialRef, ...]
    planned_cells: int
    n_trades: int
    data_start: str
    data_end: str
    total_return_pct: Optional[float] = None
    label_horizon_bars: Optional[int] = None
    embargo_bars: Optional[int] = None
    detail: Mapping[str, Any] = field(default_factory=dict)
    #: The returns matrix's own row index (the sweep's shared event clock),
    #: preserved alongside ``sweep_output`` — whose ``returns_matrix`` is a
    #: bare ndarray with no index of its own (``gamemaker.gauntlet.SweepOutput``
    #: is deliberately index-free; the Gamemakers never need row timestamps).
    #: Downstream report-only consumers that DO need them (SPEC §11 factor
    #: attribution, D-010) read this rather than re-deriving a clock from
    #: ``data_start``/``data_end``, which are dates, not the per-row index.
    returns_index: Optional[pd.DatetimeIndex] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "trials", tuple(self.trials))
        if len(self.trials) != self.planned_cells:
            raise UncountedTrialsError(
                f"{self.planned_cells} cells were planned but {len(self.trials)} "
                "trials were registered — a sweep may never produce a result the "
                "counter did not see (CLAUDE.md: the trial counter is sacred)"
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "planned_cells": self.planned_cells,
            "n_trials_registered": len(self.trials),
            "n_trades": self.n_trades,
            "total_return_pct": self.total_return_pct,
            "data_start": self.data_start,
            "data_end": self.data_end,
            "label_horizon_bars": self.label_horizon_bars,
            "embargo_bars": self.embargo_bars,
            "selected_index": self.sweep_output.selected_index,
            "selected_params": self.sweep_output.selected_params,
            "trials": [t.to_dict() for t in self.trials],
            "detail": dict(self.detail),
        }


class SweepRunner:
    """The seam the funnel calls. ``run()`` returns a :class:`SweepOutcome`.

    Subclass or duck-type; the funnel only calls ``run()`` and reads the
    attributes documented on :class:`SweepOutcome`.
    """

    #: Frames the funnel should audit at the data door, when the runner has
    #: any. ``None`` means the runner is not frame-based, and the funnel
    #: records the data-integrity stage as not applicable rather than passed.
    frames: Optional[Mapping[str, pd.DataFrame]] = None

    def run(self) -> SweepOutcome:  # pragma: no cover - interface
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Shared construction of the Gamemakers' input
# ---------------------------------------------------------------------------


def build_label_times(index: pd.Index, horizon_bars: int) -> pd.Series:
    """Label intervals for the purged CV: t0 = row time, t1 = ``horizon_bars`` later.

    The label horizon is expressed in bars rather than wall-clock because the
    returns matrix is on the sweep's own event clock, which is not uniform.
    The last ``horizon_bars`` rows have their label clipped to the final
    observation — their label genuinely cannot extend past the data, and
    pretending otherwise would invent future information at exactly the point
    the purge is meant to protect.
    """
    if horizon_bars < 1:
        raise ValueError(f"horizon_bars must be >= 1, got {horizon_bars!r}")
    if len(index) < 2:
        raise ValueError("need at least 2 rows to build label intervals")
    positions = np.minimum(np.arange(len(index)) + horizon_bars, len(index) - 1)
    return pd.Series(index.to_numpy()[positions], index=index)


def select_best_in_sample(sharpes: np.ndarray) -> int:
    """The configuration a sweep picks: the best in-sample Sharpe.

    This is deliberately the naive rule, because it is the real one — it is
    what a researcher does, and it is precisely the behaviour CSCV/PBO (SPEC
    §8 step 4) exists to price. Selecting a "robust" cell here would quietly
    launder the selection bias the gauntlet is trying to measure.
    """
    finite = np.isfinite(sharpes)
    if not finite.any():
        raise ValueError("no configuration has a defined Sharpe ratio to select from")
    masked = np.where(finite, sharpes, -np.inf)
    return int(np.argmax(masked))


def select_on_train_refit(matrix: Any):
    """A ``gamemaker.gauntlet.RefitFold`` that re-selects the cell per fold.

    For a parameter sweep, *the selection is the model*: what gets fitted is
    "which configuration is best", and everything downstream inherits the
    optimism of having chosen it on the same data it is scored on. So the
    honest per-fold refit is to redo the selection on the purged training
    rows only and report the chosen column's returns on the test rows — the
    walk-forward form of AFML ch.7.

    Without this the gauntlet's step-2 gate is CONDITIONAL and steps 3-4 judge
    the in-sample series, which is a weaker (and clearly labelled) claim.
    """
    values = np.asarray(matrix, dtype=float)

    def refit(train_idx: np.ndarray, test_idx: np.ndarray) -> Sequence[float]:
        train = values[train_idx, :]
        if train.shape[0] >= 2:
            sharpes = column_sharpes(train)
            if np.isfinite(sharpes).any():
                return values[test_idx, select_best_in_sample(sharpes)]
        # Nothing on this fold's training rows distinguishes the configurations
        # (too few rows, or every column degenerate). Report the equal-weight
        # blend rather than a winner: making no selection is honest, and reusing
        # a globally-chosen column here would leak the full sample into the fold
        # that step 2 exists to keep clean.
        return values[test_idx, :].mean(axis=1)

    return refit


def _build_sweep_output(
    *,
    matrix: pd.DataFrame,
    param_grid: Sequence[Mapping[str, float]],
    tribute_id: str,
    family: str,
    district: str,
    registry: TrialRegistry,
    sr_variance: Optional[float],
    label_horizon_bars: Optional[int],
    regime_labels: Optional[Sequence[Any]],
) -> SweepOutput:
    sharpes = column_sharpes(matrix.to_numpy(dtype=float))
    label_times = (
        build_label_times(matrix.index, label_horizon_bars)
        if label_horizon_bars is not None
        else None
    )
    if regime_labels is not None and len(regime_labels) != len(matrix.index):
        raise ValueError(
            f"regime_labels has {len(regime_labels)} entries but the returns "
            f"matrix has {len(matrix.index)} rows — one label per observation"
        )
    return SweepOutput(
        returns_matrix=matrix.to_numpy(dtype=float),
        param_grid=list(param_grid),
        selected_index=select_best_in_sample(sharpes),
        tribute_id=tribute_id,
        # N is READ from the counter, never computed here (D-003).
        registry=registry,
        family=family,
        district=district,
        sr_variance=sr_variance,
        label_times=label_times,
        regime_labels=regime_labels,
    )


# ---------------------------------------------------------------------------
# The real path
# ---------------------------------------------------------------------------


class ArenaSweepRunner(SweepRunner):
    """Runs the declared grid through ``sweep.SweepHarness`` and the Arena.

    Args:
        grid: the declared, immutable ``sweep.ParameterGrid``.
        strategy_factory: cell params -> ``arena.Strategy``.
        frames: channel -> schema-shaped dataframe (synthetic or recorded).
            Also what the funnel audits at the data door.
        cost_model: the ``arena.CostModel`` callable.
        registry: ``cornucopia.trials.TrialRegistry`` — THE counter.
        tribute_id / family / district / git_sha: trial identity.
        label_horizon_bars: the label span in bars, for SPEC §8 step 2. Also
            the embargo floor. Omit and the purged-CV gate reports NOT_RUN.
        embargo_bars: embargo in bars; defaults to ``label_horizon_bars``,
            which is the SPEC §8 floor. A shorter one is rejected here rather
            than deep inside the splitter.
        regime_labels: one Observatory regime label per matrix row, for SPEC
            §8 step 5. Omit and that gate reports NOT_RUN.
        starting_cash: per-cell Engine starting cash.
    """

    def __init__(
        self,
        *,
        grid: ParameterGrid,
        strategy_factory: Any,
        frames: Mapping[str, pd.DataFrame],
        cost_model: Any,
        registry: TrialRegistry,
        tribute_id: str,
        family: str,
        district: str,
        git_sha: str,
        label_horizon_bars: Optional[int] = None,
        embargo_bars: Optional[int] = None,
        regime_labels: Optional[Sequence[Any]] = None,
        starting_cash: float = 1_000_000.0,
        sweep_id: Optional[str] = None,
    ) -> None:
        if embargo_bars is not None and label_horizon_bars is not None:
            if embargo_bars < label_horizon_bars:
                raise ValueError(
                    f"embargo_bars {embargo_bars} is below the label horizon "
                    f"{label_horizon_bars}; SPEC §8 step 2 requires embargo >= horizon"
                )
        self.frames = dict(frames)
        self._registry = registry
        self._tribute_id = tribute_id
        self._family = family
        self._district = district
        self._label_horizon_bars = label_horizon_bars
        self._embargo_bars = embargo_bars if embargo_bars is not None else label_horizon_bars
        self._regime_labels = regime_labels
        self._harness = SweepHarness(
            grid=grid,
            strategy_factory=strategy_factory,
            frames=self.frames,
            cost_model=cost_model,
            registry=registry,
            tribute_id=tribute_id,
            family=family,
            district=district,
            git_sha=git_sha,
            starting_cash=starting_cash,
            sweep_id=sweep_id,
        )

    def run(self) -> SweepOutcome:
        result: SweepResult = self._harness.run()
        matrix = result.returns_matrix()  # raises if nothing finished — correctly
        finished = result.finished()
        by_index = {cell.index: cell for cell in finished}
        columns = list(matrix.columns)
        param_grid = [dict(by_index[c].params) for c in columns]

        trials = tuple(
            TrialRef(
                run_id=cell.run_id,
                kind="sweep_cell",
                cell_index=cell.index,
                params=dict(cell.params),
                status=cell.status,
            )
            for cell in result.cells
        )

        sweep_output = _build_sweep_output(
            matrix=matrix,
            param_grid=param_grid,
            tribute_id=self._tribute_id,
            family=self._family,
            district=self._district,
            registry=self._registry,
            sr_variance=(
                result.sharpe_variance() if len(result.sharpes()) >= 2 else None
            ),
            label_horizon_bars=self._label_horizon_bars,
            regime_labels=self._regime_labels,
        )

        selected_cell = by_index[columns[sweep_output.selected_index]]
        run_result = selected_cell.run_result
        n_trades = int(len(run_result.trade_log)) if run_result is not None else 0
        total_return_pct = (
            float(run_result.ending_equity / run_result.starting_cash - 1.0) * 100.0
            if run_result is not None and run_result.starting_cash
            else None
        )
        known = pd.Index(matrix.index)
        return SweepOutcome(
            sweep_output=sweep_output,
            trials=trials,
            planned_cells=result.planned_cells,
            n_trades=n_trades,
            total_return_pct=total_return_pct,
            data_start=pd.Timestamp(known.min()).date().isoformat(),
            data_end=pd.Timestamp(known.max()).date().isoformat(),
            label_horizon_bars=self._label_horizon_bars,
            embargo_bars=self._embargo_bars,
            returns_index=pd.DatetimeIndex(matrix.index),
            detail={
                "sweep_id": result.sweep_id,
                "by_status": result.by_status(),
                "selected_cell_index": int(selected_cell.index),
                "turnover": (
                    float(run_result.turnover) if run_result is not None else None
                ),
                "source": "arena (sweep.SweepHarness)",
            },
        )


# ---------------------------------------------------------------------------
# Returns produced outside the Arena
# ---------------------------------------------------------------------------


class MatrixSweepRunner(SweepRunner):
    """A sweep whose per-period returns were computed elsewhere.

    The counter does not care where a return series came from, so neither
    does this class: it registers one ``sweep_cell`` trial per column, all of
    them, before handing back a single result — the same ordering invariant
    ``sweep.harness`` documents, for the same reason.

    Used by :mod:`funnel.rehearsal` to walk synthetic tributes with known
    statistical properties through the whole funnel. ``n_trades`` and
    ``total_return_pct`` are caller-supplied because a bare returns matrix
    does not contain them, and the Prosecutor charges a missing sample size
    as a material objection rather than assuming one.
    """

    def __init__(
        self,
        *,
        returns_matrix: pd.DataFrame,
        param_grid: Sequence[Mapping[str, float]],
        registry: TrialRegistry,
        tribute_id: str,
        family: str,
        district: str,
        git_sha: str,
        n_trades: int,
        total_return_pct: Optional[float] = None,
        label_horizon_bars: Optional[int] = None,
        embargo_bars: Optional[int] = None,
        regime_labels: Optional[Sequence[Any]] = None,
        source: str = "synthetic returns matrix",
    ) -> None:
        if not isinstance(returns_matrix, pd.DataFrame):
            raise TypeError(
                "returns_matrix must be a DataFrame whose index is the shared "
                "event clock and whose columns are configurations"
            )
        if len(param_grid) != returns_matrix.shape[1]:
            raise ValueError(
                f"param_grid has {len(param_grid)} entries but the matrix has "
                f"{returns_matrix.shape[1]} columns — they must be aligned"
            )
        if embargo_bars is not None and label_horizon_bars is not None:
            if embargo_bars < label_horizon_bars:
                raise ValueError(
                    f"embargo_bars {embargo_bars} is below the label horizon "
                    f"{label_horizon_bars}; SPEC §8 step 2 requires embargo >= horizon"
                )
        self._matrix = returns_matrix
        self._param_grid = [dict(cell) for cell in param_grid]
        self._registry = registry
        self._tribute_id = tribute_id
        self._family = family
        self._district = district
        self._git_sha = git_sha
        self._n_trades = int(n_trades)
        self._total_return_pct = total_return_pct
        self._label_horizon_bars = label_horizon_bars
        self._embargo_bars = embargo_bars if embargo_bars is not None else label_horizon_bars
        self._regime_labels = regime_labels
        self._source = source
        self._ran = False

        index = pd.Index(returns_matrix.index)
        self._data_start = pd.Timestamp(index.min()).date().isoformat()
        self._data_end = pd.Timestamp(index.max()).date().isoformat()

    def run(self) -> SweepOutcome:
        if self._ran:
            raise RuntimeError(
                "this sweep has already run — a grid runs exactly once; new "
                "cells mean a new runner and freshly registered trials"
            )
        self._ran = True

        planned = len(self._param_grid)
        trials: List[TrialRef] = []
        for index, params in enumerate(self._param_grid):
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
                    "sweep_cell_index": index,
                    "sweep_planned_cells": planned,
                },
            )
            trials.append(
                TrialRef(run_id=run_id, kind="sweep_cell", cell_index=index, params=params)
            )

        sweep_output = _build_sweep_output(
            matrix=self._matrix,
            param_grid=self._param_grid,
            tribute_id=self._tribute_id,
            family=self._family,
            district=self._district,
            registry=self._registry,
            sr_variance=None,  # estimated by the gauntlet from these columns
            label_horizon_bars=self._label_horizon_bars,
            regime_labels=self._regime_labels,
        )
        return SweepOutcome(
            sweep_output=sweep_output,
            trials=tuple(trials),
            planned_cells=planned,
            n_trades=self._n_trades,
            total_return_pct=self._total_return_pct,
            data_start=self._data_start,
            data_end=self._data_end,
            label_horizon_bars=self._label_horizon_bars,
            embargo_bars=self._embargo_bars,
            returns_index=pd.DatetimeIndex(self._matrix.index),
            detail={"source": self._source, "n_configs": planned},
        )


__all__ = [
    "ArenaSweepRunner",
    "MatrixSweepRunner",
    "SweepOutcome",
    "SweepRunner",
    "TrialRef",
    "build_label_times",
    "select_best_in_sample",
    "select_on_train_refit",
]
