"""Assembling the Prosecutor's evidence file from what the funnel has produced.

``prosecutor.TributeDossier`` is deliberately dumb: it holds the manifest and
the numbers, and every charge must cite a path into it. Nothing in the
Prosecutor's package knows how to read a ``gamemaker.Verdict``, and that is
the right split — this module is the translation, and it lives here so that
neither package has to import the other.

The translation has one rule, and it runs in one direction only: **when the
gauntlet did not establish something, the dossier says "not reported" rather
than reporting a value.** ``prosecutor.dossier`` treats every ``None`` as the
specific absence it is and charges the ones that matter, so a lossy
translation that filled in a plausible default would silently disarm the
prosecution. That is why a CONDITIONAL plateau gate becomes ``None`` and not
``True``: the ratio passed, but on a narrower neighborhood than RULES §2
pre-registers, and "the pre-registered test was not run" is exactly what
``PLATEAU_UNTESTED`` is for.

Nothing here reads the locked holdout. There is no field for it on
``GauntletReport``, no argument for it on any function in this module, and
the ``Verdict`` this module reads from carries the constant "not run" that
``gamemaker.verdict`` refuses to let be anything else.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Optional, Tuple

from audits.checklist import ChecklistReport
from gamemaker.verdict import GateStatus, Verdict
from prosecutor.dossier import (
    AuditFinding,
    CostReport,
    GauntletReport,
    RegimeResult,
    TributeDossier,
)

from funnel.sweeps import SweepOutcome


def _finite(value: Any) -> Optional[float]:
    """A float the record can carry, or None. NaN is an absence, not a number."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _gate_value(verdict: Verdict, gate: str, key: str) -> Optional[float]:
    """One number out of a gate's detail record, or None if the gate did not run."""
    try:
        result = verdict.gate(gate)
    except KeyError:
        return None
    if result.status is GateStatus.NOT_RUN:
        return None
    return _finite(result.detail.get(key))


def plateau_verdict(verdict: Verdict) -> Optional[bool]:
    """SPEC §8 step 6 as the Prosecutor reads it: True / False / not run.

    CONDITIONAL maps to ``None``, not ``True``. A CONDITIONAL plateau gate
    means the max/median ratio held but the sweep grid never reached the
    ±50% endpoints RULES §2 pre-registers — the pre-registered surface was
    not evaluated, so the honest report to the prosecution is "untested",
    which draws ``PLATEAU_UNTESTED``. Reporting it as a pass would convert a
    caveat into a clean bill of health at the one point in the pipeline where
    that is most expensive.
    """
    try:
        result = verdict.gate("plateau")
    except KeyError:
        return None
    if result.status is GateStatus.PASS:
        return True
    if result.status is GateStatus.FAIL:
        return False
    return None


def regime_results(verdict: Verdict) -> Tuple[RegimeResult, ...]:
    """The step-5 split, in the Prosecutor's shape.

    ``cumulative_return`` on the gate is a sum of per-period returns (a
    fraction); the Prosecutor's ``total_return_pct`` is a percentage, and the
    conversion happens here rather than being assumed on either side.
    """
    try:
        result = verdict.gate("regimes")
    except KeyError:
        return ()
    rows = result.detail.get("regimes") or ()
    out = []
    for row in rows:
        cumulative = _finite(row.get("cumulative_return"))
        out.append(
            RegimeResult(
                name=str(row.get("regime")),
                sharpe=_finite(row.get("sharpe")),
                total_return_pct=None if cumulative is None else cumulative * 100.0,
                n_trades=None,  # the split is over return observations, not trades
            )
        )
    return tuple(out)


def audit_findings(report: Optional[ChecklistReport]) -> Tuple[AuditFinding, ...]:
    """The step-1 checklist as dossier rows.

    A ``NOT_RUN`` check is passed through as ``NOT_RUN`` rather than dropped.
    ``prosecutor.charges`` files it as a minor charge, which is the correct
    weight: an unanswered check is not a confirmed defect, and it is also not
    a pass.
    """
    if report is None:
        return ()
    return tuple(
        AuditFinding(check=r.check, status=r.status.value, note=r.detail)
        for r in report.results
    )


def build_gauntlet_report(
    *,
    verdict: Verdict,
    sweep: SweepOutcome,
    audit: Optional[ChecklistReport] = None,
    costs: Optional[CostReport] = None,
    benchmark_sharpe: Optional[float] = None,
    beta_to_benchmark: Optional[float] = None,
    trials_at_entry: Optional[int] = None,
) -> GauntletReport:
    """Everything Gamemakers 1-6 reported, in the Prosecutor's shape.

    ``costs``, ``benchmark_sharpe`` and ``beta_to_benchmark`` are caller-
    supplied because the gauntlet does not produce them: the cost basis and
    capacity come from the Arena run's cost model and the benchmark from
    whatever the tribute is being priced against. Omitting them is a real
    state of the record and draws the corresponding charges — this module
    will not invent a cost basis to keep a prosecution quiet.
    """
    return GauntletReport(
        n_trades=int(sweep.n_trades),
        sharpe=_gate_value(verdict, "dsr", "sharpe"),
        total_return_pct=_finite(sweep.total_return_pct),
        dsr=_gate_value(verdict, "dsr", "dsr"),
        pbo=_gate_value(verdict, "pbo", "pbo"),
        plateau_passed=plateau_verdict(verdict),
        plateau_max_sharpe=_gate_value(verdict, "plateau", "max_sharpe"),
        plateau_median_sharpe=_gate_value(verdict, "plateau", "median_sharpe"),
        regimes=regime_results(verdict),
        audit_findings=audit_findings(audit),
        trials_at_entry=trials_at_entry,
        embargo_bars=sweep.embargo_bars,
        label_horizon_bars=sweep.label_horizon_bars,
        benchmark_sharpe=benchmark_sharpe,
        beta_to_benchmark=beta_to_benchmark,
        costs=costs or CostReport(),
        backtest_start=sweep.data_start,
        backtest_end=sweep.data_end,
    )


def build_dossier(
    *,
    tribute_id: str,
    manifest: Mapping[str, Any],
    verdict: Verdict,
    sweep: SweepOutcome,
    audit: Optional[ChecklistReport] = None,
    costs: Optional[CostReport] = None,
    benchmark_sharpe: Optional[float] = None,
    beta_to_benchmark: Optional[float] = None,
) -> TributeDossier:
    """The complete case file for one tribute at the moment it is charged.

    ``trials_at_entry`` is taken from the manifest's own SPEC §7 snapshot,
    not from a live counter read: the charge it defends against
    (``MULTIPLE_TESTING_UNDISCLOSED``) is about what the tribute *declared*
    when it entered, and reading today's counter instead would answer the
    objection with a number the author never committed to.
    """
    return TributeDossier(
        tribute_id=tribute_id,
        manifest=dict(manifest),
        gauntlet=build_gauntlet_report(
            verdict=verdict,
            sweep=sweep,
            audit=audit,
            costs=costs,
            benchmark_sharpe=benchmark_sharpe,
            beta_to_benchmark=beta_to_benchmark,
            trials_at_entry=manifest.get("trials_at_entry"),
        ),
    )


__all__ = [
    "audit_findings",
    "build_dossier",
    "build_gauntlet_report",
    "plateau_verdict",
    "regime_results",
]
