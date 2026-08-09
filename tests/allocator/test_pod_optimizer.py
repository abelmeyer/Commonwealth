"""The SPEC §11 pod optimizer: maximize αᵀw − λ·wᵀΣw − c(|w−w_prev|).

The central claim, and the test that would fail if it were false: **the
turnover penalty is live in the objective and priced by the cost model** — the
same book under a more expensive cost environment trades strictly less, and
with no alpha at all the optimizer refuses to trade even from a position the
risk term dislikes only mildly. An optimizer whose penalty term were dead
(zero, or disconnected from ``costs.aggregate``) passes neither.

**These tests skip in CI (D-088).** cvxpy is in ``requirements-allocator.txt``,
which CI does not install, so this module must be run by hand before review —
see the PR body. They also need ``costs`` (CI has it; a bare local venv may
not).
"""
from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("cvxpy", reason="cvxpy is in requirements-allocator.txt (D-088)")
pytest.importorskip("costs", reason="costs (requirements-core.txt) prices the penalty")

pytestmark = pytest.mark.requires_cvxpy

from costs.aggregate import AssetCostParams  # noqa: E402

from allocator import (  # noqa: E402
    FactorExposureBands,
    PolicyError,
    SolverError,
    pod_optimizer_weights,
    turnover_penalty_from_cost_model,
)

ASSETS = ("BTC-USD", "ETH-USD", "SOL-USD")
NAV = 1_000_000.0

SIGMA = np.array(
    [
        [4.0e-4, 1.0e-4, 1.2e-4],
        [1.0e-4, 9.0e-4, 2.0e-4],
        [1.2e-4, 2.0e-4, 1.6e-3],
    ]
)

FLAT = {asset: 0.0 for asset in ASSETS}


def model(**overrides):
    kwargs = dict(assets=ASSETS, nav_usd=NAV)
    kwargs.update(overrides)
    return turnover_penalty_from_cost_model(**kwargs)


def solve(alphas, w_prev=FLAT, turnover=None, **kwargs):
    return pod_optimizer_weights(
        alphas=alphas,
        sigma=SIGMA,
        w_prev=w_prev,
        turnover=model() if turnover is None else turnover,
        **kwargs,
    )


# --------------------------------------------------------------------------
# The central claim: the penalty is live and priced by the cost model
# --------------------------------------------------------------------------


def test_with_no_alpha_the_optimizer_does_not_trade():
    """αᵀw = 0 and λ = 0 leave only −c(|w−w_prev|): the optimum is exactly
    'stay put'. Any trading here means the penalty rewards churn."""
    prev = {"BTC-USD": 0.30, "ETH-USD": -0.10, "SOL-USD": 0.05}
    result = solve({a: 0.0 for a in ASSETS}, w_prev=prev, risk_aversion=0.0)
    for asset in ASSETS:
        assert result.weights[asset] == pytest.approx(prev[asset], abs=1e-6)
    assert result.total_turnover == pytest.approx(0.0, abs=1e-5)


def test_alpha_below_the_entry_cost_is_left_on_the_table():
    """A 10bp alpha cannot pay a ~40bp+ taker entry: the honest answer is to
    not trade, and 'turnover penalty is where TC is won' means exactly this."""
    result = solve({"BTC-USD": 0.0010, "ETH-USD": 0.0, "SOL-USD": 0.0}, risk_aversion=1.0)
    assert result.total_turnover == pytest.approx(0.0, abs=1e-5)


def test_alpha_above_the_entry_cost_is_taken():
    result = solve({"BTC-USD": 0.05, "ETH-USD": 0.0, "SOL-USD": 0.0}, risk_aversion=1.0)
    assert result.weights["BTC-USD"] > 0.5
    assert result.alpha_term > result.penalty_charged > 0.0


def test_a_more_expensive_cost_environment_trades_strictly_less():
    """Same alphas, same Σ, same caps — only the cost model differs (a much
    bigger book pays more impact per fraction). If turnover does not fall, the
    penalty is not connected to costs.aggregate."""
    alphas = {"BTC-USD": 0.02, "ETH-USD": 0.01, "SOL-USD": 0.005}
    cheap = solve(alphas, turnover=model(nav_usd=100_000.0))
    expensive = solve(alphas, turnover=model(nav_usd=500_000_000.0))
    assert cheap.total_turnover > 1e-3, "the cheap arm must actually trade for this test to bite"
    assert expensive.total_turnover < cheap.total_turnover - 1e-4


def test_the_charged_penalty_is_the_piecewise_model_and_bounds_the_cost_model():
    """What the program charged must equal the chord model at the solution and
    never under-cut the aggregate itself (conservative direction)."""
    penalty = model()
    result = solve({"BTC-USD": 0.05, "ETH-USD": 0.01, "SOL-USD": 0.0}, turnover=penalty)
    recomputed = sum(
        penalty.evaluate(a, result.turnover_fractions[a]) for a in ASSETS
    )
    assert result.penalty_charged == pytest.approx(recomputed, rel=1e-9)
    assert result.penalty_charged >= result.modeled_cost - 1e-12
    assert result.objective == pytest.approx(
        result.alpha_term - result.risk_term - result.penalty_charged, rel=1e-9
    )


def test_the_risk_term_bites():
    """Doubling λ at fixed alpha shrinks the book: the quadratic term is live."""
    alphas = {"BTC-USD": 0.05, "ETH-USD": 0.03, "SOL-USD": 0.02}
    calm = solve(alphas, risk_aversion=1.0)
    fearful = solve(alphas, risk_aversion=500.0)
    assert fearful.gross < calm.gross - 1e-6


# --------------------------------------------------------------------------
# Constraints: per-name limits, gross/net caps, factor bands
# --------------------------------------------------------------------------


def test_gross_net_and_name_caps_are_respected():
    alphas = {"BTC-USD": 0.20, "ETH-USD": 0.15, "SOL-USD": -0.20}
    result = solve(
        alphas,
        risk_aversion=0.5,
        max_name_weight=0.4,
        gross_cap=0.9,
        net_range=(-0.2, 0.5),
    )
    tolerance = 1e-6
    assert result.gross <= 0.9 + tolerance
    assert -0.2 - tolerance <= result.net <= 0.5 + tolerance
    for asset in ASSETS:
        assert abs(result.weights[asset]) <= 0.4 + tolerance


def test_shorts_are_representable():
    result = solve(
        {"BTC-USD": 0.03, "ETH-USD": -0.06, "SOL-USD": 0.0},
        risk_aversion=0.5,
        net_range=(-1.0, 1.0),
    )
    assert result.weights["ETH-USD"] < -1e-4


def test_factor_bands_bind():
    """A market-factor band must cap the summed exposure a raw-alpha solve
    would otherwise take on."""
    alphas = {"BTC-USD": 0.05, "ETH-USD": 0.05, "SOL-USD": 0.05}
    loadings = {asset: {"market": 1.0} for asset in ASSETS}
    unbanded = solve(alphas, risk_aversion=0.5)
    exposure_unbanded = sum(unbanded.weights.values())
    assert exposure_unbanded > 0.3, "the unbanded solve must load up for this test to bite"

    banded = solve(
        alphas,
        risk_aversion=0.5,
        exposure_bands=FactorExposureBands(
            loadings=loadings, lower={"market": -0.1}, upper={"market": 0.1}
        ),
    )
    assert sum(banded.weights.values()) <= 0.1 + 1e-6


def test_an_asset_without_loadings_fails_when_bands_are_given():
    bands = FactorExposureBands(
        loadings={"BTC-USD": {"market": 1.0}}, lower={"market": -1.0}, upper={"market": 1.0}
    )
    with pytest.raises(PolicyError, match="no factor loadings"):
        solve({a: 0.0 for a in ASSETS}, exposure_bands=bands)


def test_an_infeasible_program_raises_rather_than_returning_garbage():
    with pytest.raises(SolverError):
        solve(
            {a: 0.0 for a in ASSETS},
            gross_cap=0.2,
            net_range=(0.5, 1.0),  # net 0.5 is unreachable under gross 0.2
        )


# --------------------------------------------------------------------------
# Input gates
# --------------------------------------------------------------------------


def test_the_turnover_argument_accepts_only_the_sampled_penalty():
    """The 'no made-up bps' rule as a type: neither a float nor a lookalike
    object can stand in for the cost model."""
    with pytest.raises(PolicyError, match="priced by the Arena"):
        pod_optimizer_weights(
            alphas={a: 0.0 for a in ASSETS}, sigma=SIGMA, w_prev=FLAT, turnover=0.0025
        )

    class PenaltyLookalike:
        assets = ASSETS
        max_trade_fraction = 2.0

        def pieces(self, asset):
            return ((0.0, 0.0),)

        def evaluate(self, asset, fraction):
            return 0.0

    with pytest.raises(PolicyError, match="priced by the Arena"):
        pod_optimizer_weights(
            alphas={a: 0.0 for a in ASSETS},
            sigma=SIGMA,
            w_prev=FLAT,
            turnover=PenaltyLookalike(),
        )


def test_a_penalty_that_cannot_cover_the_permitted_trades_is_refused():
    """Extrapolating past the last chord under-prices a convex cost, so a
    too-short sampled span refuses to run rather than run optimistically."""
    short_span = model(max_trade_fraction=0.05)
    with pytest.raises(PolicyError, match="max_trade_fraction"):
        solve({a: 0.0 for a in ASSETS}, turnover=short_span)


def test_mismatched_key_sets_are_refused():
    with pytest.raises(PolicyError, match="w_prev"):
        solve({a: 0.0 for a in ASSETS}, w_prev={"BTC-USD": 0.0})
    with pytest.raises(PolicyError, match="no cost curve"):
        pod_optimizer_weights(
            alphas={"BTC-USD": 0.0, "DOGE-USD": 0.0},
            sigma=np.eye(2) * 1e-4,
            w_prev={"BTC-USD": 0.0, "DOGE-USD": 0.0},
            turnover=model(),
        )


def test_a_wrongly_sized_sigma_is_refused():
    with pytest.raises(PolicyError, match="sorted-asset order"):
        pod_optimizer_weights(
            alphas={a: 0.0 for a in ASSETS},
            sigma=np.eye(2) * 1e-4,
            w_prev=FLAT,
            turnover=model(),
        )


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"risk_aversion": -1.0}, "risk_aversion"),
        ({"risk_aversion": float("nan")}, "risk_aversion"),
        ({"max_name_weight": 0.0}, "max_name_weight"),
        ({"gross_cap": -0.5}, "gross_cap"),
        ({"net_range": (0.5, -0.5)}, "net_range"),
    ],
)
def test_invalid_scalars_are_refused(kwargs, match):
    with pytest.raises(PolicyError, match=match):
        solve({a: 0.0 for a in ASSETS}, **kwargs)


def test_custom_cost_params_flow_through_to_the_answer():
    """A deliberately brutal cost table (wide spread, thin ADV) must shrink
    trading relative to the measured defaults — end-to-end proof that the
    optimizer's costs come from the params, not from anything hard-coded."""
    brutal = {
        asset: AssetCostParams(
            venue="kraken",
            spread_bps_median=50.0,
            spread_bps_std=10.0,
            sigma_daily=0.08,
            adv_usd=1_000_000.0,
        )
        for asset in ASSETS
    }
    alphas = {"BTC-USD": 0.02, "ETH-USD": 0.01, "SOL-USD": 0.005}
    measured = solve(alphas)
    punished = solve(alphas, turnover=model(params=brutal))
    assert measured.total_turnover > 1e-3
    assert punished.total_turnover < measured.total_turnover - 1e-4


def test_explain_carries_the_accounting():
    text = solve({"BTC-USD": 0.05, "ETH-USD": 0.0, "SOL-USD": 0.0}).explain()
    assert "alpha term" in text
    assert "turnover penalty" in text
    for asset in ASSETS:
        assert asset in text
