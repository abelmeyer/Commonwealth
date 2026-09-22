"""A family-wise counterfactual beside DSR/PBO — report-only, never a gate.

D-133/C20 (``docs/turning-point.md``): the gauntlet (:mod:`gamemaker.gauntlet`)
already prices the multiple-testing problem with the Deflated Sharpe Ratio and
CSCV's Probability of Backtest Overfitting. This module prints a second,
independent answer to the same question — "is the best cell better than
noise, after searching the whole sweep?" — using the ``arch`` package's
implementations of White's Reality Check, Hansen's Superior Predictive
Ability (SPA) test, and the Model Confidence Set of Hansen, Lunde & Nason
(MCS). None of it is reimplemented here: the bootstrap and the recentering
logic are ``arch.bootstrap.SPA``/``RealityCheck``/``MCS`` verbatim.

**This is report-only.** RULES §2's DSR/PBO bars are the binding gate; a
family-wise result here can never fail, block, or otherwise change a
:class:`gamemaker.verdict.Verdict`. Making it binding would require a RULES
amendment (D-133 says so explicitly), and
``tests/gamemaker/test_family_wise.py`` pins that ``run_gauntlet`` is
byte-identical whether or not this module is imported or called.

``arch`` is an optional dependency (``requirements-familywise.txt``, not
``requirements-core.txt`` — the D-088 pattern: CI's blocking suites must
never need a native/heavy dependency to stay green). It is imported lazily,
inside :func:`family_wise_report`, so importing this module never requires
``arch`` to be installed; when it is absent, :attr:`FamilyWiseResult.available`
is ``False`` with the reason attached, and :func:`render` prints that reason
rather than raising.

**Sign convention.** ``arch``'s SPA/RealityCheck/MCS all operate on *losses*
(lower is better) — this is the convention in White (2000) and Hansen (2005),
where the benchmark is a forecast-loss series. The gauntlet's sweep matrix is
per-period *returns* (higher is better), so every series handed to ``arch``
here is negated first. The docstring on each call site says so again, because
getting this backwards silently inverts every p-value.

**RealityCheck vs SPA, honestly.** In this version of ``arch``,
``RealityCheck`` is a "shallow clone of SPA" (verbatim comment in
``arch.bootstrap.multiple_comparison``) — the same bootstrap, the same three
p-values (lower/consistent/upper), no separate recentering rule. Rather than
inventing a second bootstrap run to manufacture an artificial difference, this
module runs one SPA/RealityCheck bootstrap and reads two things off it: the
**upper** p-value (White's "never recenter — every model is relevant"
convention, the classical Reality Check reading) as
:attr:`FamilyWiseResult.reality_check_pvalue`, and all three bands as the SPA
fields. Both are real numbers from the one bootstrap; neither is invented.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd

from gamemaker.gauntlet import SweepOutput, column_sharpes

#: Hansen-Lunde-Nason MCS is computed at both bars RULES §2 already reports
#: alongside (90% and 95%), so a reader sees the same two confidence levels
#: DSR's pass/strong bands use, not a third unfamiliar number.
MCS_SIZES: Tuple[Tuple[str, float], ...] = (("90%", 0.10), ("95%", 0.05))

DEFAULT_N_BOOTSTRAP = 1000


@dataclass(frozen=True)
class FamilyWiseResult:
    """One sweep's family-wise counterfactual. Report-only — see module docstring.

    ``available`` is False whenever no number here can be trusted: ``arch``
    is not importable, or fewer than 2 configurations have a defined
    (non-degenerate) Sharpe ratio to compare. ``reason`` explains which, and
    every numeric field stays ``None`` rather than carrying a fabricated
    value.

    ``mcs_90``/``mcs_95`` are tuples of **sweep column indices** (the same
    indices ``sweep.param_grid`` is aligned to), not positions into some
    filtered sub-array, so a reader can go straight from an MCS member back
    to ``sweep.param_grid[i]``.
    """

    tribute_id: str
    available: bool
    reason: str = ""
    n_configs: int = 0
    n_degenerate_configs: int = 0
    degenerate_indices: Tuple[int, ...] = ()
    reality_check_pvalue: Optional[float] = None
    spa_pvalue_lower: Optional[float] = None
    spa_pvalue_consistent: Optional[float] = None
    spa_pvalue_upper: Optional[float] = None
    mcs_90: Optional[Tuple[int, ...]] = None
    mcs_95: Optional[Tuple[int, ...]] = None
    block_size: Optional[int] = None
    n_bootstrap: Optional[int] = None
    seed: Optional[int] = None
    benchmark_description: str = "zero returns"


def _degenerate_mask(matrix: np.ndarray) -> np.ndarray:
    """Columns with an undefined (zero-variance) Sharpe — see ``column_sharpes``."""
    return ~np.isfinite(column_sharpes(matrix))


def family_wise_report(
    sweep: SweepOutput,
    *,
    benchmark: Optional[Union[np.ndarray, Sequence[float]]] = None,
    block_size: Optional[int] = None,
    n_bootstrap: int = DEFAULT_N_BOOTSTRAP,
    seed: Optional[int] = 0,
) -> FamilyWiseResult:
    """SPA / Reality Check / MCS over one sweep's return matrix. Never raises.

    ``benchmark`` defaults to a zero-return series of the sweep's own length
    (SPEC/RULES fix no cost-adjusted benchmark for this report, so "beats
    doing nothing" is the honest default; a caller may supply a real cost- or
    fee-adjusted benchmark series of the same length instead).
    ``block_size``/``n_bootstrap``/``seed`` pass straight through to every
    ``arch`` bootstrap call, and are echoed on the result so the report is
    reproducible.

    Degenerate (zero-variance) columns are dropped before any bootstrap runs
    — a column with no variance breaks the studentization ``arch`` performs
    internally — and reported by count and index rather than silently
    included or silently excluded from the record. If fewer than 2 columns
    remain (including the everything-is-one-configuration limit), no
    family-wise comparison is meaningful and ``available=False`` explains
    why; the same path handles a matrix that is single-cell in substance
    even when it is not single-cell in shape.
    """
    try:
        from arch.bootstrap import MCS, SPA
    except ImportError as exc:
        return FamilyWiseResult(
            tribute_id=sweep.tribute_id,
            available=False,
            reason=(
                f"arch is not importable ({exc}) — install "
                "requirements-familywise.txt to run this report"
            ),
        )

    matrix = sweep.matrix  # T x N; SweepOutput already guarantees finite values
    n_configs = matrix.shape[1]
    degenerate = np.flatnonzero(_degenerate_mask(matrix))
    usable = np.setdiff1d(np.arange(n_configs), degenerate, assume_unique=True)

    if usable.size < 2:
        return FamilyWiseResult(
            tribute_id=sweep.tribute_id,
            available=False,
            reason=(
                f"only {usable.size} of {n_configs} configuration(s) have a "
                "defined (non-degenerate) Sharpe ratio — a family-wise "
                "comparison needs at least 2 to compare, whether that "
                "shortfall comes from a genuinely single-cell sweep or from "
                "the rest of the grid being degenerate"
            ),
            n_configs=int(n_configs),
            n_degenerate_configs=int(degenerate.size),
            degenerate_indices=tuple(int(i) for i in degenerate),
        )

    t_rows = matrix.shape[0]
    bench_returns = (
        np.zeros(t_rows) if benchmark is None else np.asarray(benchmark, dtype=float)
    )
    if bench_returns.shape != (t_rows,):
        raise ValueError(
            f"benchmark has shape {bench_returns.shape}, expected ({t_rows},) "
            "to match the sweep's row count"
        )
    if not np.isfinite(bench_returns).all():
        raise ValueError("benchmark contains NaN/inf")

    models_returns = pd.DataFrame(matrix[:, usable], columns=[int(i) for i in usable])
    # arch's SPA/RealityCheck/MCS all take LOSSES (lower is better); negate the
    # RETURNS (higher is better) this module is handed. See module docstring.
    model_losses = -models_returns
    bench_losses = pd.Series(-bench_returns)

    try:
        spa = SPA(
            bench_losses,
            model_losses,
            block_size=block_size,
            reps=n_bootstrap,
            seed=seed,
        )
        spa.compute()
        pvalues = spa.pvalues  # pandas Series: lower / consistent / upper

        mcs_by_label: dict = {}
        for label, size in MCS_SIZES:
            mcs = MCS(model_losses, size=size, block_size=block_size, reps=n_bootstrap, seed=seed)
            mcs.compute()
            mcs_by_label[label] = tuple(sorted(int(i) for i in mcs.included))
    except Exception as exc:  # noqa: BLE001 - a bootstrap failure is reported, never crashes the funnel
        return FamilyWiseResult(
            tribute_id=sweep.tribute_id,
            available=False,
            reason=f"arch bootstrap raised {type(exc).__name__}: {exc}",
            n_configs=int(n_configs),
            n_degenerate_configs=int(degenerate.size),
            degenerate_indices=tuple(int(i) for i in degenerate),
        )

    return FamilyWiseResult(
        tribute_id=sweep.tribute_id,
        available=True,
        n_configs=int(n_configs),
        n_degenerate_configs=int(degenerate.size),
        degenerate_indices=tuple(int(i) for i in degenerate),
        reality_check_pvalue=float(pvalues["upper"]),
        spa_pvalue_lower=float(pvalues["lower"]),
        spa_pvalue_consistent=float(pvalues["consistent"]),
        spa_pvalue_upper=float(pvalues["upper"]),
        mcs_90=mcs_by_label["90%"],
        mcs_95=mcs_by_label["95%"],
        block_size=block_size,
        n_bootstrap=int(n_bootstrap),
        seed=seed,
        benchmark_description="zero returns" if benchmark is None else "caller-supplied",
    )


def render(result: FamilyWiseResult) -> str:
    """Human-readable block, in the gauntlet report's own style (see ``Verdict.render``)."""
    lines = [
        f"FAMILY-WISE COUNTERFACTUAL {result.tribute_id}: "
        "report-only, not a gate (D-133/C20)",
    ]
    if not result.available:
        lines.append(f"  [NOT AVAILABLE] {result.reason}")
        return "\n".join(lines)

    lines.append(
        f"  {result.n_configs} configuration(s), "
        f"{result.n_degenerate_configs} degenerate (zero-variance) dropped"
    )
    lines.append(
        f"  Reality Check (White 2000): p = {result.reality_check_pvalue:.4f} "
        f"vs benchmark = {result.benchmark_description}"
    )
    lines.append(
        f"  SPA (Hansen 2005): lower p = {result.spa_pvalue_lower:.4f}, "
        f"consistent p = {result.spa_pvalue_consistent:.4f}, "
        f"upper p = {result.spa_pvalue_upper:.4f}"
    )
    lines.append(f"  MCS @90% (Hansen-Lunde-Nason 2011): {list(result.mcs_90)}")
    lines.append(f"  MCS @95%: {list(result.mcs_95)}")
    lines.append(
        f"  bootstrap: reps={result.n_bootstrap}, block_size={result.block_size}, "
        f"seed={result.seed}"
    )
    lines.append(
        "  NOTE: this section is report-only and never gates a verdict; a "
        "binding use would need a RULES §2 amendment (D-133)."
    )
    return "\n".join(lines)


__all__ = ["FamilyWiseResult", "family_wise_report", "render", "MCS_SIZES"]
