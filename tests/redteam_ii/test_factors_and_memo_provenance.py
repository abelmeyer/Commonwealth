"""Attack surface 5 — can a modelled or proposed number read as a realized one?

Two packages, two claims.

``factors/attribution.py`` implements SPEC §11's "'alpha' that is repackaged
beta is reported as such". The flag works when the driving factor is in the
panel (armor). It is defeated by *choosing the panel*: regress a pure-momentum
return series against a value-only panel and the same return reports
``is_repackaged_beta=False`` with a large alpha. Nothing in the signature
requires the pre-registered factor set, and the threshold that decides the flag
is a plain keyword any call site can raise above 1.0 — unlike
``bench.ExitPolicy``, which refuses to exist without an author and a date on
every number.

``observatory/memo*`` holds up: tilt rows are headed PROPOSALS ONLY, are read
from the regime-tilt stage rather than the applied weights, and a predicate
gauge with no reading reports ``None`` rather than 0.0.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from factors.attribution import (
    DEFAULT_REPACKAGED_BETA_R_SQUARED_THRESHOLD,
    attribute_returns,
)
from observatory.memo_records import PredicateGauge, TiltProposal
from observatory.memo_render import render_tilt_history

RNG = np.random.default_rng(20260811)
PERIODS = 250
INDEX = pd.date_range("2026-01-01", periods=PERIODS, freq="D", tz="UTC")


def _factor_panel():
    return pd.DataFrame(
        {
            "momentum": RNG.normal(0.0, 0.01, PERIODS),
            "value": RNG.normal(0.0, 0.01, PERIODS),
        },
        index=INDEX,
    )


# --------------------------------------------------------------------- armor


def test_a_pure_factor_bet_is_flagged_as_repackaged_beta():
    panel = _factor_panel()
    target = pd.Series(2.0 * panel["momentum"].to_numpy(), index=INDEX)
    result = attribute_returns(target, panel)
    assert result.is_repackaged_beta is True
    assert result.r_squared > 0.99
    assert result.loadings["momentum"] == pytest.approx(2.0, abs=1e-6)


def test_the_attribution_identity_accounts_for_every_unit_of_return():
    panel = _factor_panel()
    target = pd.Series(
        1.5 * panel["momentum"].to_numpy() + RNG.normal(0.0, 0.004, PERIODS), index=INDEX
    )
    result = attribute_returns(target, panel)
    rebuilt = (
        result.alpha * result.n_periods
        + result.factor_contribution.sum()
        + result.residual_contribution
    )
    assert rebuilt == pytest.approx(result.total_return, abs=1e-9)


def test_too_few_periods_refuses_rather_than_fitting():
    from factors.errors import InsufficientDataError

    panel = _factor_panel().iloc[:3]
    with pytest.raises(InsufficientDataError):
        attribute_returns(pd.Series(RNG.normal(size=3), index=panel.index), panel)


def test_the_memo_labels_every_tilt_row_as_a_proposal():
    rendered = render_tilt_history(
        [
            TiltProposal(
                as_of="2026-08-11", effective_regime="risk_off", candidate_regime="risk_off",
                rotated=True, reason="drawdown", preregistration_ref="RULES §5",
                tilt_weights={"pod_a": 0.4, "pod_b": 0.6},
            )
        ]
    )
    assert "PROPOSALS ONLY" in rendered
    assert "nothing here has moved capital" in rendered


def test_a_predicate_gauge_with_no_reading_reports_none_not_zero():
    gauge = PredicateGauge(
        tribute_id="T-1", metric="maker_fee_tier", op="<=", threshold=0.0,
        current=None, proximity=None, tripped=False,
    )
    assert gauge.current is None and gauge.proximity is None


# ------------------------------------------------------------------ the hole


def test_choosing_the_factor_panel_decides_whether_beta_is_called_alpha():
    """Documents reality (passing): same returns, two panels, opposite verdicts."""
    panel = _factor_panel()
    target = pd.Series(
        3.0 * panel["momentum"].to_numpy() + RNG.normal(0.0, 0.001, PERIODS), index=INDEX
    )

    honest = attribute_returns(target, panel)
    curated = attribute_returns(target, panel[["value"]])

    assert honest.is_repackaged_beta is True
    assert curated.is_repackaged_beta is False
    assert curated.r_squared < 0.05


@pytest.mark.xfail(
    strict=True,
    reason="F1: attribute_returns regresses against whatever panel it is handed, so omitting "
    "the driving factor turns a pure factor bet into unexplained 'alpha' with "
    "is_repackaged_beta=False. Fix: require the pre-registered factor set (or record which "
    "panel was used on the result, so a curated panel is visible in the artifact).",
)
def test_attribution_should_not_depend_on_which_factors_the_caller_supplies():
    panel = _factor_panel()
    target = pd.Series(
        3.0 * panel["momentum"].to_numpy() + RNG.normal(0.0, 0.001, PERIODS), index=INDEX
    )
    assert (
        attribute_returns(target, panel).is_repackaged_beta
        == attribute_returns(target, panel[["value"]]).is_repackaged_beta
    )


@pytest.mark.xfail(
    strict=True,
    reason="F2: the repackaged-beta threshold is an ordinary keyword with a module default; a "
    "call site can pass 1.01 and nothing is ever flagged, with no author, no date and no "
    "record on the result. Fix: treat it like bench.ExitPolicy — a stated threshold carries "
    "its author and lands on the artifact.",
)
def test_the_repackaged_beta_threshold_should_not_be_silently_overridable():
    panel = _factor_panel()
    target = pd.Series(2.0 * panel["momentum"].to_numpy(), index=INDEX)
    disarmed = attribute_returns(target, panel, repackaged_beta_r_squared_threshold=1.01)
    assert disarmed.is_repackaged_beta is True, (
        f"R²={disarmed.r_squared:.4f} pure beta reported as alpha because the call site "
        f"raised the threshold above 1.0 (default "
        f"{DEFAULT_REPACKAGED_BETA_R_SQUARED_THRESHOLD})"
    )


@pytest.mark.xfail(
    strict=True,
    reason="F3: a constant return series gives ss_tot == 0, r_squared NaN, and "
    "is_repackaged_beta False — 'not repackaged beta' asserted from a fit that could not be "
    "evaluated. Fix: report the flag as None/unknown when r_squared is NaN.",
)
def test_an_unevaluable_fit_should_not_report_not_repackaged_beta():
    panel = _factor_panel()
    flat = pd.Series(np.full(PERIODS, 0.002), index=INDEX)
    result = attribute_returns(flat, panel)
    assert np.isnan(result.r_squared)
    assert result.is_repackaged_beta is not False


def test_attribution_accepts_a_backtest_series_as_readily_as_a_live_one():
    """Documents reality (passing): no provenance wall here, unlike the allocator.

    ``allocator.performance`` makes a backtest observation structurally
    unusable (factory-only carriers, identity checks — pass I §7). ``factors``
    has no equivalent: any float series attributes, so an attribution table
    built from an Arena equity curve is indistinguishable in the artifact from
    one built from realized fills. Recorded so a green factors suite is never
    read as evidence that an attribution is about live money.
    """
    panel = _factor_panel()
    backtest_curve = pd.Series(RNG.normal(0.001, 0.01, PERIODS), index=INDEX)
    result = attribute_returns(backtest_curve, panel)
    assert not hasattr(result, "provenance")
    assert not hasattr(result, "reconciliation_id")


def test_an_unescaped_pipe_in_a_memo_tilt_row_corrupts_the_table():
    """Documents reality (passing): ``reason`` is escaped, ``preregistration_ref`` is not.

    Same family as the spend-ledger injection in
    ``test_llmclients_spend.py`` — a delimited record built by string
    interpolation with only some fields escaped.
    """
    rendered = render_tilt_history(
        [
            TiltProposal(
                as_of="2026-08-11", effective_regime="risk_off", candidate_regime=None,
                rotated=False, reason="a | pipe", preregistration_ref="RULES §5 | forged",
                tilt_weights={},
            )
        ]
    )
    row = next(line for line in rendered.splitlines() if line.startswith("| 2026-08-11"))
    assert row.count("|") != 7  # a 6-column row would have exactly 7 pipes
    assert r"a \| pipe" in row  # the escaped field, for contrast
