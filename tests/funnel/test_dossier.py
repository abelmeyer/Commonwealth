"""The translation into the Prosecutor's evidence file, and its one direction.

``prosecutor.dossier`` treats every ``None`` as the specific absence it is and
charges the ones that matter. So the only dangerous bug in this translation is
the one that fills in a value the gauntlet did not establish — a lossy
translation in the *optimistic* direction disarms the prosecution silently,
and nothing downstream can tell.
"""
from __future__ import annotations

import pytest

from funnel.dossier import audit_findings, build_dossier, plateau_verdict, regime_results
from funnel.rehearsal import honest_sweep, regime_failure_sweep
from gamemaker.verdict import (
    GateResult,
    GateStatus,
    PLATEAU_THRESHOLD,
    REGIME_THRESHOLD,
    Verdict,
)
from tests.funnel.fakes import build_rig


def _verdict(*gates) -> Verdict:
    return Verdict(tribute_id="T-0001", gates=tuple(gates), n_trials=5)


def _gate(name, status, step, **detail) -> GateResult:
    threshold = PLATEAU_THRESHOLD if name == "plateau" else REGIME_THRESHOLD
    return GateResult(
        gate=name,
        spec_step=step,
        status=GateStatus(status),
        threshold=threshold,
        comparison="c",
        detail=detail,
    )


# --- the plateau gate's three-way reading ------------------------------------


def test_a_passing_plateau_reads_as_passed():
    assert plateau_verdict(_verdict(_gate("plateau", "PASS", 6))) is True


def test_a_failing_plateau_reads_as_failed():
    assert plateau_verdict(_verdict(_gate("plateau", "FAIL", 6))) is False


def test_a_conditional_plateau_reads_as_not_run_not_as_passed():
    """A CONDITIONAL plateau means the ±50% surface RULES §2 pre-registers was
    never evaluated. Reporting it as a pass would convert a caveat into a clean
    bill of health at the one point where that is most expensive."""
    assert plateau_verdict(_verdict(_gate("plateau", "CONDITIONAL", 6))) is None


def test_a_not_run_plateau_reads_as_not_run():
    assert plateau_verdict(_verdict(_gate("plateau", "NOT_RUN", 6))) is None


def test_a_conditional_plateau_draws_the_untested_charge(tmp_path):
    """The end of that chain: the absence actually reaches the prosecution."""
    from prosecutor.charges import build_charges
    from prosecutor.dossier import GauntletReport, TributeDossier

    dossier = TributeDossier(
        tribute_id="T-0001",
        manifest={"mechanism": "x" * 300},
        gauntlet=GauntletReport(n_trades=500, plateau_passed=None),
    )
    assert "PLATEAU_UNTESTED" in {c.code for c in build_charges(dossier)}


# --- regimes -----------------------------------------------------------------


def test_cumulative_returns_are_converted_to_percent_once():
    verdict = _verdict(
        _gate(
            "regimes",
            "PASS",
            5,
            regimes=[
                {"regime": "2021_bull", "sharpe": 0.4, "cumulative_return": 0.25},
                {"regime": "2022_deleveraging", "sharpe": -0.3, "cumulative_return": -0.21},
            ],
        )
    )
    rows = regime_results(verdict)
    assert [r.name for r in rows] == ["2021_bull", "2022_deleveraging"]
    assert rows[0].total_return_pct == pytest.approx(25.0)
    assert rows[1].total_return_pct == pytest.approx(-21.0)


def test_a_nan_regime_sharpe_becomes_an_absence_not_a_number():
    verdict = _verdict(
        _gate(
            "regimes",
            "PASS",
            5,
            regimes=[{"regime": "thin", "sharpe": float("nan"), "cumulative_return": 0.0}],
        )
    )
    assert regime_results(verdict)[0].sharpe is None


def test_a_gate_that_did_not_run_yields_no_rows():
    assert regime_results(_verdict(_gate("regimes", "NOT_RUN", 5))) == ()


# --- the audit checklist -----------------------------------------------------


def test_an_unanswered_check_is_passed_through_rather_than_dropped(tmp_path):
    from audits.checklist import CHECKS, CheckResult, CheckStatus, ChecklistReport

    report = ChecklistReport(
        tribute_id="T-0001",
        results=tuple(
            CheckResult(c, CheckStatus.NOT_RUN if c == "leakage" else CheckStatus.PASS, "d")
            for c in CHECKS
        ),
        passed=False,
        raw_response="{}",
    )
    findings = {f.check: f.status for f in audit_findings(report)}
    assert findings["leakage"] == "NOT_RUN"
    assert len(findings) == len(CHECKS)


def test_no_audit_report_yields_no_findings():
    assert audit_findings(None) == ()


# --- end to end through the funnel ------------------------------------------


def test_the_dossier_carries_the_manifests_own_trial_snapshot(tmp_path):
    """``MULTIPLE_TESTING_UNDISCLOSED`` is about what the tribute *declared*.

    Answering it with today's counter reading would answer the objection with
    a number the author never committed to.
    """
    rig = build_rig(tmp_path, sweep=honest_sweep(), tribute_id="T-0801")
    record = rig.run()
    declared = record.manifest["trials_at_entry"]
    assert declared == 137
    assert record.trial_count_after == 5  # today's counter, deliberately different
    digest = record.artifact("prosecution.filing").payload
    assert "MULTIPLE_TESTING_UNDISCLOSED" not in digest["unanswered_material_charges"]


def test_the_cost_basis_reaches_the_prosecution(tmp_path):
    """Omitting it is a real state of the record, and draws real charges."""
    record = build_rig(
        tmp_path, sweep=honest_sweep(), tribute_id="T-0802", costs=None
    ).run()
    codes = {c["code"] for c in record.artifact("prosecution.filing").payload["charges"]}
    assert {"COST_BASIS_UNREPORTED", "SLIPPAGE_MODEL_UNREPORTED"} <= codes


def test_the_regime_split_reaches_the_prosecution(tmp_path):
    record = build_rig(
        tmp_path, sweep=regime_failure_sweep(), tribute_id="T-0803"
    ).run()
    codes = {c["code"] for c in record.artifact("prosecution.filing").payload["charges"]}
    assert "CATASTROPHIC_REGIME_LOSS" in codes


def test_build_dossier_never_reports_a_number_the_gauntlet_did_not_produce():
    """Every optional gauntlet field is None when its gate did not run."""
    from funnel.sweeps import SweepOutcome

    verdict = _verdict(_gate("plateau", "NOT_RUN", 6))
    sweep = SweepOutcome(
        sweep_output=honest_sweep().returns_matrix,  # unused by this path
        trials=(),
        planned_cells=0,
        n_trades=17,
        data_start="2026-01-01",
        data_end="2026-01-31",
    )
    dossier = build_dossier(
        tribute_id="T-0001", manifest={"mechanism": "m"}, verdict=verdict, sweep=sweep
    )
    report = dossier.gauntlet
    assert report.n_trades == 17
    assert (report.dsr, report.pbo, report.sharpe, report.plateau_passed) == (
        None,
        None,
        None,
        None,
    )
