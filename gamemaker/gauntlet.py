"""The Gamemaker gauntlet — SPEC §8 steps 2 through 6, and no further.

Takes one tribute's sweep output (a T×N matrix of per-period returns, one
column per swept configuration, plus the parameter grid that produced it and
the trial count N from the MLflow counter) and runs the pre-registered
statistical gates in order:

===== ===================================== =====================================
step  gate                                  binding rule
===== ===================================== =====================================
2     purged K-fold CV with embargo         SPEC §8 step 2
3     Deflated Sharpe Ratio                 RULES §2 (bands: SPEC §8 step 3)
4     PBO via CSCV                          RULES §2 (bands: SPEC §8 step 4)
5     regime splits                         RULES §2 (bands: SPEC §8 step 5)
6     sensitivity plateau                   RULES §2 + Amendment 3
===== ===================================== =====================================

Every statistic is imported from the modules that already implement it
(:mod:`gamemaker.purged_cv`, :mod:`gamemaker.deflation`, :mod:`gamemaker.pbo`,
:mod:`gamemaker.plateau`); this module is the pipeline and the bookkeeping,
never a second implementation of the math.

**Three boundaries, all hard.**

1. *The locked holdout is not here.* SPEC §8 step 8 is read exactly once, at
   graduation (RULES §1). This module has no input for it, no code path to it,
   and every verdict it emits says ``holdout: not run``. That is enforced by
   :class:`gamemaker.verdict.Verdict`, which rejects any other value.
2. *Thresholds come from RULES §2 as written.* They are quoted verbatim in
   :mod:`gamemaker.verdict` and cited on every gate. The one qualitative
   condition — "no catastrophic single-regime failure" — has no pre-registered
   number, so the operationalization is configurable, reported, and flagged as
   NOT pre-registered wherever it appears.
3. *Steps 1 (LLM audit) and 7 (Prosecutor) are out of scope*, and are listed on
   every verdict under ``graduation_blocked_by`` so that a clean run through
   this pipeline can never be read as a graduation.

A gate whose inputs are missing or whose statistic is undefined returns
``NOT_RUN`` with the reason attached, not an exception and never a pass:
RULES §2 is conjunctive, so an untested condition blocks ALIVE exactly like a
failed one, while remaining visibly distinct from it in the record.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd

from gamemaker.deflation import (
    PASS_BAR,
    STRONG_BAR,
    deflated_sharpe_ratio,
    probabilistic_sharpe_ratio,
)
from gamemaker.pbo import probability_of_backtest_overfitting
from gamemaker.plateau import SPAN, TOLERANCE, plateau_check
from gamemaker.purged_cv import PurgedKFold, label_horizon
from gamemaker.verdict import (
    DSR_THRESHOLD,
    PBO_THRESHOLD,
    PLATEAU_THRESHOLD,
    PURGED_CV_THRESHOLD,
    REGIME_THRESHOLD,
    GateResult,
    GateStatus,
    Verdict,
)

log = logging.getLogger("gamemaker.gauntlet")

# SPEC §8 step 4 bands.
PBO_PASS_BAR = 0.20
PBO_FAIL_BAR = 0.50

#: Signature of the caller's per-fold refit. Given the purged training indices
#: and the test indices of one fold, return the strategy's realised returns on
#: that test fold — refit on the training rows ONLY. Without it, step 2 cannot
#: produce genuinely out-of-sample returns and the gate says so.
RefitFold = Callable[[np.ndarray, np.ndarray], Sequence[float]]


class RefitContractError(Exception):
    """A refit callback returned something other than its fold's returns.

    Deliberately NOT a ValueError: the gauntlet degrades an undefined
    *statistic* to NOT_RUN, but a callback that breaks its contract is a
    caller bug, and a bug that quietly became "gate not run" would be a
    silent hole in the evidence.
    """


@dataclass(frozen=True)
class RegimePolicy:
    """How SPEC §8 step 5's qualitative rule is turned into a test.

    RULES §2 pre-registers "no catastrophic single-regime failure" without a
    number, so these are this pipeline's construction, not pre-registration.
    They are reported on every verdict and flagged as such.

    ``catastrophic_t``
        A regime fails if its Sharpe t-statistic (Sharpe · sqrt(n_obs)) is at
        or below this. The t-statistic is used rather than a raw Sharpe or a
        drawdown because it is invariant to the return frequency and to the
        units the caller's returns are denominated in: -2.0 means "lost at a
        level unlikely to be noise", at daily or hourly bars alike.
    ``min_obs``
        A regime with fewer observations than this is reported but not judged.
        A five-bar regime can neither convict nor acquit.
    """

    catastrophic_t: float = -2.0
    min_obs: int = 30

    def __post_init__(self) -> None:
        if self.catastrophic_t >= 0:
            raise ValueError(
                f"catastrophic_t must be negative (it marks a loss), got {self.catastrophic_t!r}"
            )
        if int(self.min_obs) != self.min_obs or self.min_obs < 2:
            raise ValueError(f"min_obs must be an integer >= 2, got {self.min_obs!r}")


@dataclass(frozen=True)
class GauntletConfig:
    """Knobs for the pipeline. Defaults are the SPEC/RULES values."""

    n_splits: int = 5
    embargo: Optional[Any] = None  # None -> the SPEC §8 label-horizon floor
    n_partitions: int = 16  # CSCV's S; C(16,8) = 12870 combinations, as in AFML
    plateau_tolerance: float = TOLERANCE  # RULES §2: 30%
    plateau_span: float = SPAN  # SPEC §8: ±50%
    plateau_endpoint_rtol: float = 1e-6  # tolerance when checking grid coverage
    regime: RegimePolicy = field(default_factory=RegimePolicy)


@dataclass
class SweepOutput:
    """One tribute's sweep, as the harness hands it over.

    ``returns_matrix``
        T×N per-period returns: rows are time on a single shared clock,
        columns are the N swept configurations.
    ``param_grid``
        N mappings, aligned with the columns, giving each configuration's
        parameters. Every mapping must carry the same keys.
    ``selected_index``
        The column under judgment — the configuration the sweep picked.
    ``n_trials``
        N for the DSR bar: the MLflow trial count for the tribute's
        family+district scope (RULES §2). Supply this, or a ``registry``
        (a ``cornucopia.trials.TrialRegistry``) to read it from live.
        The trial count is never computed here (D-003).
    ``sr_variance``
        V[SR_n], the variance of estimated Sharpe ratios across those trials.
        When omitted it is estimated from this sweep's own column Sharpes and
        the verdict records that it was estimated, and from how many columns.
    ``label_times``
        Index t0 → value t1 per row, for the purged CV of step 2. Without it,
        step 2 cannot be run.
    ``regime_labels``
        One label per row, for step 5. Without them, step 5 cannot be run.
    """

    returns_matrix: Union[np.ndarray, pd.DataFrame]
    param_grid: Sequence[Mapping[str, float]]
    selected_index: int
    tribute_id: str = "unnamed-tribute"
    n_trials: Optional[int] = None
    registry: Optional[Any] = None
    family: Optional[str] = None
    district: Optional[str] = None
    sr_variance: Optional[float] = None
    label_times: Optional[pd.Series] = None
    regime_labels: Optional[Sequence[Any]] = None

    def __post_init__(self) -> None:
        matrix = np.asarray(self.returns_matrix, dtype=float)
        if matrix.ndim != 2:
            raise ValueError(
                f"returns_matrix must be 2-D (T×N: time × configurations), got shape {matrix.shape}"
            )
        if not np.isfinite(matrix).all():
            raise ValueError("returns_matrix contains NaN/inf")
        t_rows, n_configs = matrix.shape
        if n_configs < 2:
            raise ValueError(
                f"a sweep has at least 2 configurations to choose between, got {n_configs}"
            )
        if t_rows < 2:
            raise ValueError(f"need at least 2 return observations, got {t_rows}")
        if len(self.param_grid) != n_configs:
            raise ValueError(
                f"param_grid has {len(self.param_grid)} entries but the returns "
                f"matrix has {n_configs} configurations — they must be aligned"
            )
        keys = set(self.param_grid[0])
        if not keys:
            raise ValueError("param_grid entries have no parameters")
        for i, cell in enumerate(self.param_grid):
            if set(cell) != keys:
                raise ValueError(
                    f"param_grid[{i}] has keys {sorted(cell)}, expected {sorted(keys)} "
                    "— every cell of one sweep describes the same parameters"
                )
        if int(self.selected_index) != self.selected_index:
            raise ValueError(f"selected_index must be an integer, got {self.selected_index!r}")
        if not 0 <= self.selected_index < n_configs:
            raise ValueError(
                f"selected_index {self.selected_index} out of range for {n_configs} configurations"
            )
        if (self.n_trials is None) == (self.registry is None):
            raise ValueError(
                "supply exactly one of n_trials (an int from the MLflow counter) "
                "or registry (a TrialRegistry to read it from) — the trial count "
                "is never computed here (D-003)"
            )
        if self.n_trials is not None:
            if int(self.n_trials) != self.n_trials or self.n_trials < 1:
                raise ValueError(f"n_trials must be an integer >= 1, got {self.n_trials!r}")
            self.n_trials = int(self.n_trials)
        if self.sr_variance is not None and self.sr_variance < 0:
            raise ValueError(f"sr_variance must be >= 0, got {self.sr_variance!r}")
        if self.label_times is not None and len(self.label_times) != t_rows:
            raise ValueError(
                f"label_times has {len(self.label_times)} entries but the returns "
                f"matrix has {t_rows} rows — one label interval per observation"
            )
        if self.regime_labels is not None and len(self.regime_labels) != t_rows:
            raise ValueError(
                f"regime_labels has {len(self.regime_labels)} entries but the returns "
                f"matrix has {t_rows} rows — one label per observation"
            )
        self.selected_index = int(self.selected_index)

    # -- derived views -----------------------------------------------------

    @property
    def matrix(self) -> np.ndarray:
        return np.asarray(self.returns_matrix, dtype=float)

    @property
    def selected_returns(self) -> np.ndarray:
        return self.matrix[:, self.selected_index]

    @property
    def selected_params(self) -> Dict[str, float]:
        return dict(self.param_grid[self.selected_index])

    def resolve_n_trials(self) -> int:
        """N for the DSR bar, from the counter when a registry was supplied."""
        if self.n_trials is not None:
            return self.n_trials
        count = self.registry.trial_count(family=self.family, district=self.district)
        if count < 1:
            raise ValueError(
                f"trial counter returned {count} for family={self.family!r}, "
                f"district={self.district!r} — the tribute under judgment must "
                "itself be a registered trial (D-003)"
            )
        return int(count)


def column_sharpes(matrix: np.ndarray) -> np.ndarray:
    """Per-period Sharpe of every column; -inf for a zero-variance column."""
    mean = matrix.mean(axis=0)
    std = matrix.std(axis=0, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(std > 0, mean / std, -np.inf)


def neighborhood(
    sweep: SweepOutput,
    span: float = SPAN,
    endpoint_rtol: float = 1e-6,
) -> Tuple[np.ndarray, np.ndarray, Dict[str, bool]]:
    """The ±span parameter neighborhood of the selected configuration.

    Returns ``(indices, sharpes, coverage)``: the columns whose every
    parameter is within ±span of the selected configuration's, their Sharpe
    ratios, and per-parameter coverage — whether the sweep actually evaluated
    the endpoints of the ±span interval on that axis. A neighborhood that
    never reaches ±50% has not demonstrated the pre-registered surface, so
    incomplete coverage caps the plateau gate at CONDITIONAL.
    """
    selected = sweep.selected_params
    grid = sweep.param_grid
    inside = np.ones(len(grid), dtype=bool)
    for name, chosen in selected.items():
        values = np.array([float(cell[name]) for cell in grid], dtype=float)
        if not np.isfinite(chosen) or chosen == 0:
            raise ValueError(
                f"selected parameter {name!r}={chosen!r} cannot be perturbed "
                "multiplicatively; reparameterize so 0 is not the chosen value"
            )
        lo = min(chosen * (1 - span), chosen * (1 + span))
        hi = max(chosen * (1 - span), chosen * (1 + span))
        atol = endpoint_rtol * abs(chosen)
        inside &= (values >= lo - atol) & (values <= hi + atol)

    indices = np.flatnonzero(inside)
    coverage: Dict[str, bool] = {}
    for name, chosen in selected.items():
        values = np.array([float(grid[i][name]) for i in indices], dtype=float)
        lo = min(chosen * (1 - span), chosen * (1 + span))
        hi = max(chosen * (1 - span), chosen * (1 + span))
        atol = endpoint_rtol * abs(chosen)
        coverage[name] = bool(values.min() <= lo + atol and values.max() >= hi - atol)

    sharpes = column_sharpes(sweep.matrix)[indices]
    return indices, sharpes, coverage


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------


def _not_run(gate: str, step: int, threshold, reason: str, **detail: Any) -> GateResult:
    return GateResult(
        gate=gate,
        spec_step=step,
        status=GateStatus.NOT_RUN,
        threshold=threshold,
        comparison="not evaluated — no number to compare",
        reason=reason,
        detail=detail,
    )


def gate_purged_cv(
    sweep: SweepOutput,
    config: GauntletConfig,
    refit_fold: Optional[RefitFold] = None,
) -> Tuple[GateResult, Optional[np.ndarray]]:
    """SPEC §8 step 2. Returns the gate and, if refit, the purged OOS returns.

    Structural, by design: SPEC pre-registers a protocol here, not a bar. The
    gate certifies that folds were cut in time order, that overlapping label
    windows were purged, and that the embargo met its floor (>= the label
    horizon — :class:`~gamemaker.purged_cv.PurgedKFold` raises otherwise); it
    reports how many training rows purging removed, which is the auditable
    evidence that it happened.

    Without ``refit_fold`` there is nothing to refit, so no genuinely
    out-of-sample series exists and the gate is CONDITIONAL: the protocol is
    verified, but steps 3-4 fall back to the in-sample returns and the verdict
    records that. A fold left with no training data at all is a FAIL — a design
    in which every training row leaks into the test fold cannot be
    cross-validated.
    """
    if sweep.label_times is None:
        return (
            _not_run(
                "purged_cv",
                2,
                PURGED_CV_THRESHOLD,
                "no label_times supplied: label intervals are what purging "
                "purges, so the protocol cannot be applied or verified",
            ),
            None,
        )

    splitter = PurgedKFold(n_splits=config.n_splits, embargo=config.embargo)
    horizon = label_horizon(sweep.label_times)
    embargo = config.embargo if config.embargo is not None else horizon
    n_rows = sweep.matrix.shape[0]

    folds: List[Dict[str, Any]] = []
    oos = np.full(n_rows, np.nan)
    empty_train: List[int] = []
    for k, (train_idx, test_idx) in enumerate(splitter.split(sweep.label_times)):
        n_purged = n_rows - len(train_idx) - len(test_idx)
        folds.append(
            {
                "fold": k,
                "n_train": int(len(train_idx)),
                "n_test": int(len(test_idx)),
                "n_purged": int(n_purged),
            }
        )
        if len(train_idx) == 0:
            empty_train.append(k)
        if refit_fold is not None and len(train_idx) > 0:
            fold_returns = np.asarray(refit_fold(train_idx, test_idx), dtype=float).ravel()
            if fold_returns.size != test_idx.size:
                raise RefitContractError(
                    f"refit_fold returned {fold_returns.size} returns for fold {k}, "
                    f"which has {test_idx.size} test rows"
                )
            if not np.isfinite(fold_returns).all():
                raise RefitContractError(f"refit_fold returned NaN/inf for fold {k}")
            oos[test_idx] = fold_returns

    total_purged = sum(f["n_purged"] for f in folds)
    detail: Dict[str, Any] = {
        "n_splits": config.n_splits,
        "label_horizon": str(horizon),
        "embargo": str(embargo),
        "embargo_floor_met": True,  # PurgedKFold raises below the floor
        "folds": folds,
        "n_purged_total": int(total_purged),
        "refit_supplied": refit_fold is not None,
    }

    if empty_train:
        return (
            GateResult(
                gate="purged_cv",
                spec_step=2,
                status=GateStatus.FAIL,
                threshold=PURGED_CV_THRESHOLD,
                comparison=(
                    f"folds {empty_train} have 0 training rows after purge+embargo "
                    "— the design cannot be cross-validated at all"
                ),
                reason=(
                    "every training sample either overlaps the test fold's label "
                    "window or starts inside its embargo; shorten the label "
                    "horizon or lengthen the sample"
                ),
                value=float(total_purged),
                detail=detail,
            ),
            None,
        )

    if refit_fold is None:
        return (
            GateResult(
                gate="purged_cv",
                spec_step=2,
                status=GateStatus.CONDITIONAL,
                threshold=PURGED_CV_THRESHOLD,
                comparison=(
                    f"protocol verified: {config.n_splits} temporal folds, embargo "
                    f"{embargo} >= label horizon {horizon}, {total_purged} training "
                    "rows purged in total"
                ),
                reason=(
                    "no refit_fold callback supplied, so no out-of-sample series "
                    "was produced: steps 3-4 judge the IN-SAMPLE returns. The "
                    "purge/embargo design is verified; the cross-validation is not."
                ),
                value=float(total_purged),
                detail=detail,
            ),
            None,
        )

    covered = np.flatnonzero(~np.isnan(oos))
    detail["n_oos_rows"] = int(covered.size)
    # Returned row-aligned (NaN where no fold covered the row) so that step 5
    # can attribute out-of-sample returns to the right regime.
    return (
        GateResult(
            gate="purged_cv",
            spec_step=2,
            status=GateStatus.PASS,
            threshold=PURGED_CV_THRESHOLD,
            comparison=(
                f"{config.n_splits} temporal folds, embargo {embargo} >= label "
                f"horizon {horizon}, {total_purged} training rows purged, "
                f"{covered.size} out-of-sample returns produced"
            ),
            reason="steps 3-4 judge the purged out-of-sample series",
            value=float(total_purged),
            detail=detail,
        ),
        oos,
    )


def gate_dsr(
    returns: np.ndarray,
    sweep: SweepOutput,
    *,
    n_trials: int,
    returns_source: str,
) -> GateResult:
    """SPEC §8 step 3 / RULES §2: DSR >= 0.80, >= 0.95 strong.

    Also records the UNDEFLATED probabilistic Sharpe against a zero benchmark.
    That pairing is the whole point of the deflation: a pure-noise winner drawn
    from a large sweep routinely shows PSR ~0.9996 and deflates to a failing
    DSR once N enters the arithmetic. Both numbers belong in the record.
    """
    if sweep.sr_variance is not None:
        sr_variance = float(sweep.sr_variance)
        variance_source = "caller-supplied"
        n_variance_configs = None
    else:
        sharpes = column_sharpes(sweep.matrix)
        finite = sharpes[np.isfinite(sharpes)]
        if finite.size < 2:
            raise ValueError(
                "cannot estimate sr_variance: fewer than 2 configurations have a "
                "defined Sharpe ratio; supply sr_variance explicitly"
            )
        sr_variance = float(np.var(finite, ddof=1))
        variance_source = (
            "estimated from this sweep's column Sharpes (the trial counter "
            "exposes no SR-variance query — D-057)"
        )
        n_variance_configs = int(finite.size)

    result = deflated_sharpe_ratio(returns, n_trials=n_trials, sr_variance=sr_variance)
    undeflated_psr = probabilistic_sharpe_ratio(returns, 0.0)

    if result.dsr >= STRONG_BAR:
        status, band = GateStatus.PASS, "strong"
    elif result.dsr >= PASS_BAR:
        status, band = GateStatus.CONDITIONAL, "conditional (more data -> Cryochamber)"
    else:
        status, band = GateStatus.FAIL, "fail"

    comparison = (
        f"DSR {result.dsr:.4f} vs bar 0.80 (strong 0.95) -> {band}; "
        f"SR {result.sharpe:.4f} deflated against SR* {result.sr_star:.4f} "
        f"at N = {n_trials} trials, V[SR] = {sr_variance:.6g}"
    )
    reason = (
        f"undeflated PSR vs 0 = {undeflated_psr:.4f} — the same series before "
        f"the multiple-testing correction. The gap is what N = {n_trials} costs."
    )

    return GateResult(
        gate="dsr",
        spec_step=3,
        status=status,
        threshold=DSR_THRESHOLD,
        comparison=comparison,
        reason=reason,
        value=float(result.dsr),
        detail={
            "dsr": result.dsr,
            "band": band,
            "sharpe": result.sharpe,
            "sr_star": result.sr_star,
            "n_trials": result.n_trials,
            "n_obs": result.n_obs,
            "skew": result.skew,
            "kurtosis": result.kurtosis,
            "sr_variance": result.sr_variance,
            "sr_variance_source": variance_source,
            "sr_variance_n_configs": n_variance_configs,
            "undeflated_psr_vs_zero": undeflated_psr,
            "returns_source": returns_source,
        },
    )


def gate_pbo(sweep: SweepOutput, config: GauntletConfig) -> GateResult:
    """SPEC §8 step 4 / RULES §2: PBO < 0.20 pass, 0.20-0.50 conditional, > 0.50 fail."""
    result = probability_of_backtest_overfitting(sweep.matrix, n_partitions=config.n_partitions)
    pbo = result.pbo
    if pbo < PBO_PASS_BAR:
        status, band = GateStatus.PASS, "pass"
    elif pbo <= PBO_FAIL_BAR:
        status, band = GateStatus.CONDITIONAL, "conditional"
    else:
        status, band = GateStatus.FAIL, "fail (Graveyard, SPEC §9)"

    return GateResult(
        gate="pbo",
        spec_step=4,
        status=status,
        threshold=PBO_THRESHOLD,
        comparison=(
            f"PBO {pbo:.4f} vs bar 0.20 (fail above 0.50) -> {band}; "
            f"CSCV over {result.n_configs} configurations, S = {result.n_partitions}, "
            f"{result.n_combinations} combinations"
        ),
        reason=(
            f"{pbo * 100:.1f}% of in-sample winners ranked at or below the "
            "out-of-sample median of the sweep"
        ),
        value=float(pbo),
        detail={
            "pbo": pbo,
            "band": band,
            "n_configs": result.n_configs,
            "n_partitions": result.n_partitions,
            "n_combinations": result.n_combinations,
            "n_dropped_rows": result.n_dropped_rows,
            "median_logit": float(np.median(result.logits)),
        },
    )


def gate_regimes(
    sweep: SweepOutput,
    policy: RegimePolicy,
    returns: Optional[np.ndarray] = None,
) -> GateResult:
    """SPEC §8 step 5 / RULES §2: no catastrophic single-regime failure.

    The rule is pre-registered qualitatively and has no number, so the test is
    :class:`RegimePolicy`'s and is flagged NOT pre-registered on the verdict.
    FAIL when a judged regime's Sharpe t-statistic falls to the catastrophic
    floor; CONDITIONAL when at most one judged regime is profitable, which
    SPEC §8 step 5 sends to the Cryochamber with a regime predicate rather
    than calling a victory.

    ``returns`` is the row-aligned series to attribute to regimes — the purged
    out-of-sample series from step 2 when one exists, NaN-padded on rows no
    fold covered, and the selected configuration's in-sample returns
    otherwise. Which one was used is recorded on the gate.
    """
    if sweep.regime_labels is None:
        return _not_run(
            "regimes",
            5,
            REGIME_THRESHOLD,
            "no regime_labels supplied: the Observatory's regime labelling is "
            "the input to this step",
        )

    if returns is None:
        series = sweep.selected_returns
        returns_source = "in-sample (no purged OOS series)"
    else:
        series = np.asarray(returns, dtype=float).ravel()
        if series.size != sweep.matrix.shape[0]:
            raise ValueError(
                f"returns has {series.size} entries but the sweep has "
                f"{sweep.matrix.shape[0]} rows — regime attribution needs them aligned"
            )
        returns_source = "purged out-of-sample (SPEC §8 step 2)"

    labels = np.asarray(sweep.regime_labels, dtype=object)
    covered = np.isfinite(series)
    stats: List[Dict[str, Any]] = []
    for label in sorted({str(x) for x in labels}):
        mask = np.array([str(x) == label for x in labels], dtype=bool) & covered
        slice_ = series[mask]
        n = int(slice_.size)
        std = float(slice_.std(ddof=1)) if n >= 2 else float("nan")
        sharpe = float(slice_.mean() / std) if n >= 2 and std > 0 else float("nan")
        stats.append(
            {
                "regime": label,
                "n_obs": n,
                "mean": float(slice_.mean()) if n else float("nan"),
                "sharpe": sharpe,
                "t_stat": sharpe * np.sqrt(n) if np.isfinite(sharpe) else float("nan"),
                "cumulative_return": float(slice_.sum()) if n else 0.0,
                "judged": bool(n >= policy.min_obs and np.isfinite(sharpe)),
            }
        )

    judged = [s for s in stats if s["judged"]]
    detail: Dict[str, Any] = {
        "regimes": stats,
        "n_regimes_judged": len(judged),
        "catastrophic_t": policy.catastrophic_t,
        "min_obs": policy.min_obs,
        "threshold_pre_registered": False,
        "returns_source": returns_source,
    }

    if len(judged) < 2:
        return _not_run(
            "regimes",
            5,
            REGIME_THRESHOLD,
            f"only {len(judged)} regime(s) hold the minimum {policy.min_obs} "
            "observations — a single-regime sample cannot answer a "
            "cross-regime question",
            **detail,
        )

    catastrophic = [s for s in judged if s["t_stat"] <= policy.catastrophic_t]
    if catastrophic:
        worst_regime = min(catastrophic, key=lambda s: s["t_stat"])
        return GateResult(
            gate="regimes",
            spec_step=5,
            status=GateStatus.FAIL,
            threshold=REGIME_THRESHOLD,
            comparison=(
                f"regime {worst_regime['regime']!r}: Sharpe "
                f"{worst_regime['sharpe']:.4f} over {worst_regime['n_obs']} obs, "
                f"t = {worst_regime['t_stat']:.2f} <= catastrophic floor "
                f"{policy.catastrophic_t}"
            ),
            reason=(
                f"{len(catastrophic)} of {len(judged)} judged regimes lose at or "
                "beyond the catastrophic floor. NOTE: the floor is this "
                "pipeline's operationalization of a qualitative RULES §2 "
                "condition, not a pre-registered number."
            ),
            value=float(worst_regime["t_stat"]),
            detail=detail,
        )

    profitable = [s for s in judged if s["sharpe"] > 0]
    if len(profitable) <= 1:
        where = profitable[0]["regime"] if profitable else "no regime"
        return GateResult(
            gate="regimes",
            spec_step=5,
            status=GateStatus.CONDITIONAL,
            threshold=REGIME_THRESHOLD,
            comparison=(
                f"{len(profitable)} of {len(judged)} judged regimes are "
                f"profitable (positive Sharpe in {where})"
            ),
            reason=(
                "single-regime-only profits -> Cryochamber with a regime "
                "predicate, not victory (SPEC §8 step 5)"
            ),
            value=float(len(profitable)),
            detail=detail,
        )

    worst_regime = min(judged, key=lambda s: s["t_stat"])
    return GateResult(
        gate="regimes",
        spec_step=5,
        status=GateStatus.PASS,
        threshold=REGIME_THRESHOLD,
        comparison=(
            f"worst of {len(judged)} judged regimes is {worst_regime['regime']!r} "
            f"at t = {worst_regime['t_stat']:.2f}, above the catastrophic floor "
            f"{policy.catastrophic_t}; {len(profitable)} regimes profitable"
        ),
        reason=(
            "the catastrophic floor is this pipeline's operationalization of a "
            "qualitative RULES §2 condition, not a pre-registered number"
        ),
        value=float(worst_regime["t_stat"]),
        detail=detail,
    )


def gate_plateau(sweep: SweepOutput, config: GauntletConfig) -> GateResult:
    """SPEC §8 step 6 / RULES §2 + Amendment 3: max <= 1.3 x median, median > 0.

    The neighborhood is read off the sweep's own grid: every configuration
    within ±50% of the selected one on every axis. If the grid never reaches
    the ±50% endpoints, the pre-registered surface was not evaluated — a
    passing ratio on a partial neighborhood is capped at CONDITIONAL, while a
    failing one stays a FAIL, since evidence of a spike is evidence of a spike
    whatever the coverage.
    """
    indices, sharpes, coverage = neighborhood(
        sweep, span=config.plateau_span, endpoint_rtol=config.plateau_endpoint_rtol
    )
    finite = sharpes[np.isfinite(sharpes)]
    n_degenerate = int(sharpes.size - finite.size)
    detail: Dict[str, Any] = {
        "n_cells": int(sharpes.size),
        "n_degenerate_cells": n_degenerate,
        "span": config.plateau_span,
        "coverage": coverage,
        "full_coverage": all(coverage.values()),
        "selected_params": sweep.selected_params,
        "neighborhood_indices": indices,
        "neighborhood_sharpes": finite,
    }

    if finite.size < 3:
        return _not_run(
            "plateau",
            6,
            PLATEAU_THRESHOLD,
            f"the ±{config.plateau_span:.0%} neighborhood holds {finite.size} "
            "cell(s) with a defined Sharpe; a median of fewer than 3 is not a "
            "neighborhood — widen the sweep grid",
            **detail,
        )

    result = plateau_check(finite, tolerance=config.plateau_tolerance)
    detail.update(
        {
            "max_sharpe": result.max_sharpe,
            "median_sharpe": result.median_sharpe,
            "tolerance": result.tolerance,
            "ratio_bar": (1 + result.tolerance) * result.median_sharpe,
        }
    )

    if not result.passed:
        if result.median_sharpe <= 0:
            why = (
                f"neighborhood median Sharpe {result.median_sharpe:.4f} is not "
                "positive (RULES Amendment 3): a neighbourhood whose typical "
                "cell loses money is a spike by construction"
            )
        else:
            why = (
                f"max {result.max_sharpe:.4f} exceeds "
                f"{(1 + result.tolerance):.2f} x median "
                f"{result.median_sharpe:.4f} = "
                f"{(1 + result.tolerance) * result.median_sharpe:.4f} — a sharp "
                "peak, not a plateau"
            )
        return GateResult(
            gate="plateau",
            spec_step=6,
            status=GateStatus.FAIL,
            threshold=PLATEAU_THRESHOLD,
            comparison=(
                f"max {result.max_sharpe:.4f} vs 1.30 x median "
                f"{result.median_sharpe:.4f} over {result.n_cells} cells"
            ),
            reason=why,
            value=float(result.max_sharpe),
            detail=detail,
        )

    comparison = (
        f"max {result.max_sharpe:.4f} <= 1.30 x median {result.median_sharpe:.4f} "
        f"= {(1 + result.tolerance) * result.median_sharpe:.4f}, median > 0, over "
        f"{result.n_cells} cells"
    )
    if not all(coverage.values()):
        missing = sorted(k for k, v in coverage.items() if not v)
        return GateResult(
            gate="plateau",
            spec_step=6,
            status=GateStatus.CONDITIONAL,
            threshold=PLATEAU_THRESHOLD,
            comparison=comparison,
            reason=(
                f"the sweep grid does not reach ±{config.plateau_span:.0%} on "
                f"{missing}: the ratio passes, but on a narrower neighborhood "
                "than the one RULES §2 pre-registers"
            ),
            value=float(result.max_sharpe),
            detail=detail,
        )

    return GateResult(
        gate="plateau",
        spec_step=6,
        status=GateStatus.PASS,
        threshold=PLATEAU_THRESHOLD,
        comparison=comparison,
        reason=f"±{config.plateau_span:.0%} evaluated on every parameter",
        value=float(result.max_sharpe),
        detail=detail,
    )


# ---------------------------------------------------------------------------
# The pipeline
# ---------------------------------------------------------------------------


def _guarded(gate: str, step: int, threshold, fn: Callable[[], GateResult]) -> GateResult:
    """Run a gate; a statistic that is undefined becomes NOT_RUN, never a pass.

    Only ``ValueError`` is caught — that is what the statistics raise for
    inputs they cannot judge (too few rows for the CSCV partitioning,
    pathological higher moments, a degenerate neighborhood). Anything else is
    a bug and propagates.
    """
    try:
        return fn()
    except ValueError as exc:
        log.warning("gate %s (SPEC §8 step %d) could not be evaluated: %s", gate, step, exc)
        return _not_run(gate, step, threshold, f"statistic undefined: {exc}")


def run_gauntlet(
    sweep: SweepOutput,
    config: Optional[GauntletConfig] = None,
    *,
    refit_fold: Optional[RefitFold] = None,
) -> Verdict:
    """Run SPEC §8 steps 2-6 over one sweep and return an auditable Verdict.

    Steps run in SPEC order and all of them run: a failure at step 3 does not
    short-circuit steps 4-6, because RULES §7 reports every judged tribute with
    its numbers, and the cheapest time to have those numbers is now.

    The locked holdout (step 8) is not run, cannot be run from here, and the
    returned verdict says so. Steps 1 and 7 are out of scope and are listed on
    the verdict as outstanding conditions for RULES §2 ALIVE.
    """
    config = config or GauntletConfig()
    n_trials = sweep.resolve_n_trials()

    try:
        cv_gate, oos_returns = gate_purged_cv(sweep, config, refit_fold)
    except ValueError as exc:
        # An embargo below the SPEC §8 floor, or a fold count the sample cannot
        # support: the protocol could not be run. Not a pass, and not a crash
        # that costs us the other four gates' numbers (RULES §7 reports them all).
        log.warning("gate purged_cv (SPEC §8 step 2) could not be evaluated: %s", exc)
        cv_gate = _not_run(
            "purged_cv", 2, PURGED_CV_THRESHOLD, f"protocol could not be applied: {exc}"
        )
        oos_returns = None
    if oos_returns is not None and np.isfinite(oos_returns).sum() >= 2:
        dsr_returns = oos_returns[np.isfinite(oos_returns)]
        returns_source = "purged out-of-sample (SPEC §8 step 2)"
    else:
        oos_returns = None
        dsr_returns = sweep.selected_returns
        returns_source = "in-sample (no purged OOS series)"

    gates = (
        cv_gate,
        _guarded(
            "dsr",
            3,
            DSR_THRESHOLD,
            lambda: gate_dsr(
                dsr_returns, sweep, n_trials=n_trials, returns_source=returns_source
            ),
        ),
        _guarded("pbo", 4, PBO_THRESHOLD, lambda: gate_pbo(sweep, config)),
        _guarded(
            "regimes",
            5,
            REGIME_THRESHOLD,
            lambda: gate_regimes(sweep, config.regime, returns=oos_returns),
        ),
        _guarded("plateau", 6, PLATEAU_THRESHOLD, lambda: gate_plateau(sweep, config)),
    )

    return Verdict(
        tribute_id=sweep.tribute_id,
        gates=gates,
        n_trials=n_trials,
        dsr_returns=tuple(float(x) for x in np.asarray(dsr_returns, dtype=float)),
        metadata={
            "family": sweep.family,
            "district": sweep.district,
            "n_configs": int(sweep.matrix.shape[1]),
            "n_obs": int(sweep.matrix.shape[0]),
            "selected_index": sweep.selected_index,
            "selected_params": sweep.selected_params,
            "dsr_returns_source": returns_source,
            "regime_policy": {
                "catastrophic_t": config.regime.catastrophic_t,
                "min_obs": config.regime.min_obs,
                "pre_registered": False,
            },
        },
    )
