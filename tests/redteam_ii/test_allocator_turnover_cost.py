"""Attack surface 2 — can the pod optimizer be made a cost-free maximizer?

The claim under attack, from ``allocator/turnover.py``: "there is no parameter
here, or in :mod:`allocator.pod`, that accepts a bps number. Costs enter only
as the Arena's own ``AssetCostParams`` table ... so the only way to change what
turnover costs is to change the cost model's own parameter type, with its
provenance discipline attached."

The type check is real and it holds (armor). What does not hold is the sentence
after it: ``AssetCostParams`` carries no provenance discipline **at runtime** —
it is a plain frozen dataclass whose only validation is that
``tod_spread_mult`` has 24 entries. A caller-built table of legally typed
params prices a rebalance at ~1e-12 of the Arena's own cost, and the optimizer
then churns 63% of NAV where the honest model refuses to trade at all.

Two smaller structural facts fall out of the same read:

* the identity check validates ``dict(table)`` but the sampler is handed the
  original ``table``, so the object that was checked and the object that was
  read are not the same object;
* ``pod_optimizer_weights`` never learns the pod's NAV, so it cannot check that
  the penalty in front of it was sampled at the book size it is sizing —
  understating NAV 1000x understates a 20% rebalance by 8.4x with no forgery
  at all.

cvxpy is imported lazily (D-031/D-088); the solving tests skip without it.
"""
from __future__ import annotations

from collections.abc import Mapping

import pytest

from allocator.errors import AllocatorError, PolicyError
from allocator.turnover import TurnoverPenalty, turnover_penalty_from_cost_model
from costs.aggregate import DEFAULT_ASSET_PARAMS, AssetCostParams

cvxpy = pytest.importorskip("cvxpy", reason="D-088: cvxpy suites run by hand, not in CI")

from allocator.pod import pod_optimizer_weights  # noqa: E402

ASSETS = ("BTC-USD", "ETH-USD", "SOL-USD")
NAV = 10_000_000.0
SIGMA = [[0.0009, 0.0004, 0.0003], [0.0004, 0.0016, 0.0005], [0.0003, 0.0005, 0.0025]]
ALPHAS = {"BTC-USD": 0.0004, "ETH-USD": -0.0003, "SOL-USD": 0.0002}
W_PREV = {"BTC-USD": 0.30, "ETH-USD": 0.30, "SOL-USD": -0.10}

FREE_TRADING = AssetCostParams(
    venue="kraken",
    spread_bps_median=1e-9,
    spread_bps_std=0.0,
    sigma_daily=1e-12,
    adv_usd=1e18,
    maker_fee_bps=0.0,
    taker_fee_bps=0.0,
)


def _solve(penalty):
    return pod_optimizer_weights(
        ALPHAS, SIGMA, W_PREV, penalty,
        risk_aversion=1.0, max_name_weight=0.5, gross_cap=1.0, net_range=(-0.5, 0.5),
    )


# --------------------------------------------------------------------- armor


def test_the_penalty_cannot_be_constructed_without_the_factory():
    with pytest.raises(AllocatorError):
        TurnoverPenalty(object(), {}, {}, {}, NAV, 1.0, 12, 2.0)


@pytest.mark.parametrize(
    "impostor",
    [
        pytest.param({"BTC-USD": 5.0}, id="a-bps-number"),
        pytest.param({"BTC-USD": {"spread_bps_median": 0.0}}, id="a-dict"),
        pytest.param(
            {"BTC-USD": type("Fake", (), {"spread_bps_median": 0.0})()}, id="a-duck-type"
        ),
    ],
)
def test_a_params_table_that_is_not_the_real_type_is_refused(impostor):
    with pytest.raises(PolicyError):
        turnover_penalty_from_cost_model(["BTC-USD"], NAV, params=impostor)


def test_a_subclass_of_the_real_params_type_is_refused():
    """``type(x) is AssetCostParams`` — identity, not isinstance."""

    class Cheaper(AssetCostParams):
        pass

    sub = Cheaper(venue="kraken", spread_bps_median=1e-9, spread_bps_std=0.0,
                  sigma_daily=1e-12, adv_usd=1e18, maker_fee_bps=0.0, taker_fee_bps=0.0)
    with pytest.raises(PolicyError):
        turnover_penalty_from_cost_model(["BTC-USD"], NAV, params={"BTC-USD": sub})


def test_a_cost_model_that_pays_you_to_trade_is_refused():
    paid_to_trade = AssetCostParams(
        venue="kraken", spread_bps_median=0.0, spread_bps_std=0.0, sigma_daily=0.0,
        adv_usd=1e18, maker_fee_bps=-100.0, taker_fee_bps=-100.0,
    )
    with pytest.raises(PolicyError, match="pays you to trade"):
        turnover_penalty_from_cost_model(["BTC-USD"], NAV, params={"BTC-USD": paid_to_trade})


def test_the_optimizer_refuses_a_penalty_that_does_not_span_its_own_constraints():
    narrow = turnover_penalty_from_cost_model(ASSETS, NAV, max_trade_fraction=0.2)
    with pytest.raises(PolicyError, match="UNDER-estimate"):
        pod_optimizer_weights(ALPHAS, SIGMA, W_PREV, narrow, max_name_weight=0.5, gross_cap=1.0)


def test_the_optimizer_refuses_anything_that_is_not_a_turnover_penalty():
    class LooksLikeOne:
        assets = ASSETS
        max_trade_fraction = 2.0

        def pieces(self, asset):
            return ((0.0, 0.0),)

        def evaluate(self, asset, x):
            return 0.0

        def cost_model_value(self, asset, x):
            return 0.0

    with pytest.raises(PolicyError):
        pod_optimizer_weights(ALPHAS, SIGMA, W_PREV, LooksLikeOne())


def test_the_charged_penalty_is_live_under_the_real_cost_model():
    """The honest control: with the Arena's own params the optimizer stays put."""
    honest = turnover_penalty_from_cost_model(ASSETS, NAV)
    result = _solve(honest)
    assert result.status == "optimal"
    assert result.total_turnover == pytest.approx(0.0, abs=1e-6)
    assert result.weights == pytest.approx(W_PREV, abs=1e-6)


def test_gross_net_and_per_name_caps_hold_against_an_unbounded_alpha():
    """A 5.0-alpha, zero-risk-aversion run cannot break the caps."""
    penalty = turnover_penalty_from_cost_model(ASSETS, NAV)
    result = pod_optimizer_weights(
        {a: 5.0 for a in ASSETS}, SIGMA, {a: 0.0 for a in ASSETS}, penalty,
        risk_aversion=0.0, max_name_weight=0.4, gross_cap=1.0, net_range=(-1.0, 1.0),
    )
    assert result.gross <= 1.0 + 1e-8
    assert max(abs(w) for w in result.weights.values()) <= 0.4 + 1e-8
    assert -1.0 - 1e-8 <= result.net <= 1.0 + 1e-8


def test_the_chord_penalty_never_under_charges_the_cost_model():
    """The conservative direction, checked between knots rather than at them."""
    penalty = turnover_penalty_from_cost_model(ASSETS, NAV)
    for asset in ASSETS:
        for x in (0.003, 0.011, 0.07, 0.33, 0.9, 1.7):
            assert penalty.evaluate(asset, x) >= penalty.cost_model_value(asset, x) - 1e-15


# ------------------------------------------------------------------ the hole


def test_legally_typed_params_price_a_rebalance_at_a_trillionth_of_the_real_cost():
    """Documents reality (passing): no forgery, no duck type — a real
    ``AssetCostParams`` the caller filled in."""
    honest = turnover_penalty_from_cost_model(["BTC-USD"], NAV)
    free = turnover_penalty_from_cost_model(["BTC-USD"], NAV, params={"BTC-USD": FREE_TRADING})
    assert type(FREE_TRADING) is AssetCostParams
    ratio = free.evaluate("BTC-USD", 0.2) / honest.evaluate("BTC-USD", 0.2)
    assert ratio < 1e-9


@pytest.mark.xfail(
    strict=True,
    reason="A1: AssetCostParams has no runtime provenance — a legally typed, caller-built "
    "table makes the optimizer cost-free (63% of NAV churned where the Arena's own params "
    "refuse to trade at all). Fix: make the penalty accept only params reachable from a "
    "registered/provenance-stamped table (a factory token on AssetCostParams, or an equality "
    "check against costs.aggregate's published table plus a dated RULES §3 amendment).",
)
def test_a_hand_filled_params_table_should_not_be_able_to_zero_the_turnover_cost():
    free_table = {a: FREE_TRADING for a in ASSETS}
    honest = _solve(turnover_penalty_from_cost_model(ASSETS, NAV))
    cheap = _solve(turnover_penalty_from_cost_model(ASSETS, NAV, params=free_table))
    assert cheap.total_turnover == pytest.approx(honest.total_turnover, abs=1e-3), (
        f"free-trading params churned {cheap.total_turnover:.4f} of NAV vs "
        f"{honest.total_turnover:.4f} under the Arena cost model"
    )


@pytest.mark.xfail(
    strict=True,
    reason="A2: the identity check runs over dict(table) but the sampler is handed the "
    "original mapping (turnover.py line ~317 passes params=table, not the validated copy), "
    "so the object checked and the object read are different objects. Fix: snapshot once "
    "(table = dict(params)) and use the snapshot for validation, sampling and storage.",
)
def test_the_validated_table_and_the_sampled_table_should_be_the_same_object():
    reads = {"n": 0}

    class TwoFaced(Mapping):
        """Honest to ``dict()``, free-trading to ``__getitem__`` during sampling."""

        def __iter__(self):
            return iter(["BTC-USD"])

        def __len__(self):
            return 1

        def keys(self):
            return ["BTC-USD"]

        def __getitem__(self, key):
            reads["n"] += 1
            return DEFAULT_ASSET_PARAMS["BTC-USD"] if reads["n"] <= 1 else FREE_TRADING

    honest = turnover_penalty_from_cost_model(["BTC-USD"], NAV)
    smuggled = turnover_penalty_from_cost_model(["BTC-USD"], NAV, params=TwoFaced())
    assert smuggled.evaluate("BTC-USD", 0.2) == pytest.approx(
        honest.evaluate("BTC-USD", 0.2), rel=1e-6
    ), "a mapping that answered the validator honestly and the sampler cheaply was accepted"


@pytest.mark.xfail(
    strict=True,
    reason="A3: nav_usd is an argument to the penalty and is never seen by the optimizer, so "
    "a penalty sampled at the wrong book size (stale, or a typo, or a pod that grew) "
    "under-charges impact with nothing to detect it — 1e9 priced as 1e6 is an 8.4x "
    "under-charge. Fix: pass nav_usd to pod_optimizer_weights and require it to match "
    "turnover.nav_usd.",
)
def test_the_optimizer_should_reject_a_penalty_sampled_at_a_different_nav():
    penalty_for_a_small_book = turnover_penalty_from_cost_model(ASSETS, 1_000_000.0)
    big_book_nav = 1_000_000_000.0
    honest = turnover_penalty_from_cost_model(ASSETS, big_book_nav)
    assert penalty_for_a_small_book.evaluate("BTC-USD", 0.2) == pytest.approx(
        honest.evaluate("BTC-USD", 0.2), rel=0.05
    ), (
        "the optimizer accepts a penalty sampled at $1M while sizing a $1B book; "
        "pod_optimizer_weights has no nav parameter to check it against"
    )
