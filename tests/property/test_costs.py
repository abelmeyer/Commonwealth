"""Cost-model invariants that must hold on ALL inputs (SPEC §6, RULES §3).

``tests/costs/test_aggregate.py`` pins the composition arithmetic on a handful
of hand-built parameter sets. What it cannot pin by example is the *sign*, and
the sign is the only thing about a cost model that is unconditionally load-
bearing: RULES §3 exists to stop costs drifting downward, and the limiting case
of downward drift is a cost below zero — a model that pays you to trade.

That is not an abstract worry here. ``arena.fills.build_market_fill`` prices a
taking fill as ``ref_price * (1 + side.sign * bps_expected / 1e4)``, so a
negative ``bps_expected`` fills a buy BELOW the reference price: the backtest
credits the strategy for trading. Its ``cost_usd`` field takes ``abs()`` of the
same number, so the cost report would show a positive cost next to a P&L that
received a subsidy. Nothing downstream reconciles those two, which is exactly
the shape SPEC §6 calls "the failure nothing downstream can detect".

The properties below therefore attack the sign from both directions: one over
the shipped parameter table (which passes, and keeps the file from being
vacuous), one over arbitrary well-formed parameterisations (which does not —
see the strict xfail and its reason).
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import assume, example, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from costs.aggregate import (  # noqa: E402
    DEFAULT_ASSET_PARAMS,
    KRAKEN,
    AssetCostParams,
    CostEstimate,
    cost,
)
from costs.fees import MAKER, TAKER, kraken_spot_fee_bps  # noqa: E402
from costs.impact import Y_SQRT_IMPACT, impact_bps  # noqa: E402

pytestmark = pytest.mark.property

SHIPPED_ASSETS = sorted(DEFAULT_ASSET_PARAMS)

#: Order notionals from dust to a size no book on earth absorbs. Log-uniform,
#: because the interesting behaviour (√-impact) is a power law and a linear
#: draw would spend every example in the same decade.
notionals = st.floats(
    min_value=1e-3, max_value=1e12, allow_nan=False, allow_infinity=False, allow_subnormal=False
).map(float)

urgencies = st.floats(
    min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False, allow_subnormal=False
)

hours = st.integers(min_value=0, max_value=23)

#: 30-day volumes spanning every rung of the Kraken spot fee schedule. The top
#: rung matters more than it looks: the MAKER fee there is exactly 0.0 bps,
#: which removes the only strictly-positive term the maker leg is guaranteed.
volumes_30d = st.sampled_from([0.0, 1e5, 1e6, 1e7, 1e8, 1e10])


@st.composite
def wellformed_params(draw):
    """An ``AssetCostParams`` whose every field is a plausible, non-negative value.

    Deliberately NOT junk: every spread, dispersion, volatility and volume drawn
    here is a number a calibration run could actually produce, and
    ``maker_adverse_bps`` is drawn from the range measured markouts
    (``costs.adverse``) land in. A property that only failed on a negative
    spread would be a property about missing input validation; this one is about
    the model's own arithmetic on inputs it is designed to receive.
    """
    spread = draw(st.floats(min_value=0.0, max_value=50.0, allow_nan=False, allow_infinity=False))
    adverse = draw(
        st.one_of(
            st.none(),
            st.floats(min_value=0.0, max_value=50.0, allow_nan=False, allow_infinity=False),
        )
    )
    tod_mult = draw(
        st.lists(
            st.floats(min_value=0.5, max_value=3.0, allow_nan=False, allow_infinity=False),
            min_size=24,
            max_size=24,
        )
    )
    return AssetCostParams(
        venue=KRAKEN,
        spread_bps_median=spread,
        spread_bps_std=draw(
            st.floats(min_value=0.0, max_value=20.0, allow_nan=False, allow_infinity=False)
        ),
        sigma_daily=draw(
            st.floats(min_value=0.0, max_value=0.5, allow_nan=False, allow_infinity=False)
        ),
        adv_usd=draw(
            st.floats(min_value=1e4, max_value=1e11, allow_nan=False, allow_infinity=False)
        ),
        maker_adverse_bps=adverse,
        tod_spread_mult=tuple(tod_mult),
        fee_volume_30d_usd=draw(volumes_30d),
    )


# ------------------------------------------------------------------ the sign


@given(asset=st.sampled_from(SHIPPED_ASSETS), size=notionals, urgency=urgencies, tod=hours)
def test_the_shipped_cost_model_never_pays_you_to_trade(asset, size, urgency, tod):
    """On the day-one parameter table, every cost is non-negative and finite.

    This is the companion that stops the strict xfail below from being the only
    claim in the file. It also isolates *why* the shipped table is safe: with
    ``maker_adverse_bps=None`` on all three D1 symbols the adverse-selection
    guess is defined as exactly the half-spread, so the maker leg collapses to
    ``maker_fee + impact`` and the spread cancels itself out. The table is
    non-negative by that cancellation, not by any check in ``cost``.
    """
    estimate = cost(asset, size, urgency, tod)
    assert isinstance(estimate, CostEstimate)
    assert math.isfinite(estimate.bps_expected)
    assert math.isfinite(estimate.bps_std)
    assert estimate.bps_expected >= 0.0, f"{asset} {size} {urgency} {tod} -> {estimate}"
    assert estimate.bps_std >= 0.0


@pytest.mark.xfail(
    strict=True,
    reason=(
        "DEFECT (reported, not fixed by this track): costs.aggregate.cost returns a "
        "NEGATIVE bps_expected for well-formed, non-negative parameters. The maker leg "
        "is `maker_fee - half_spread + adverse + impact`; whenever a MEASURED "
        "maker_adverse_bps is smaller than the half-spread and the maker fee is small "
        "(Kraken spot charges 0.0 bps maker at the >=$10M/30d tier, which "
        "costs.fees.kraken_spot_fee_bps returns today), the leg goes below zero and any "
        "urgency near 0 carries it into the blend. The shipped table is safe only by "
        "accident: maker_adverse_bps is None everywhere, which DEFINES adverse as exactly "
        "the half-spread so the two cancel. Populating it from measured markouts is the "
        "documented plan (costs.adverse, SPEC §12), and it removes the accident. "
        "Consequence: arena.fills.build_market_fill prices a taking fill at "
        "`ref_price * (1 + side.sign * bps_expected/1e4)`, so a negative bps fills a buy "
        "BELOW reference — the Arena pays the strategy to trade — while the same fill's "
        "cost_usd takes abs(bps_expected) and reports a positive cost. Fix is a design "
        "call for the owner of costs/ (floor the maker leg at the fee, or state and "
        "enforce a signed-cost contract end to end); this track owns tests/property/ only."
    ),
)
@given(params=wellformed_params(), size=notionals, urgency=urgencies, tod=hours)
@example(
    # The shrunk counterexample, pinned so this tripwire does not depend on the
    # search finding it again: SOL-USD's own MEASURED spread (1.376 bps, D-104),
    # an adverse-selection markout of 0.3 bps (well inside what costs.adverse
    # reports at the 1s horizon), and a book large enough to sit on Kraken's
    # 0.0-bps maker tier. Modelled cost at pure-maker urgency: -0.187 bps on a
    # $1 clip, and it stays negative until impact grows past the surrendered
    # half-spread somewhere under a $10 order — i.e. across the whole size range
    # where a passive schedule's child orders actually live.
    params=AssetCostParams(
        venue=KRAKEN,
        spread_bps_median=1.375988992088767,
        spread_bps_std=0.5869085089457681,
        sigma_daily=0.05916955170080071,
        adv_usd=8_660_019.952016838,
        maker_adverse_bps=0.3,
        fee_volume_30d_usd=1e10,
    ),
    size=1.0,
    urgency=0.0,
    tod=12,
)
@settings(max_examples=60)
def test_no_wellformed_cost_parameterisation_ever_pays_you_to_trade(
    params, size, urgency, tod
):
    """A modelled execution cost is never negative, for any plausible parameters.

    "Negative cost" is not a rounding curiosity — it is the model asserting that
    trading is a source of return. RULES §3 fixes cost assumptions precisely so
    they cannot be tuned to rescue a strategy, and no tuning rescues a strategy
    as efficiently as a cost that pays.
    """
    estimate = cost("X", size, urgency, tod, params={"X": params})
    assert estimate.bps_expected >= 0.0, (
        f"modelled cost is negative: {estimate.bps_expected} bps at urgency={urgency}, "
        f"size={size}, tod={tod}, params={params}"
    )


# ------------------------------------------------------------- monotonicity


@given(
    asset=st.sampled_from(SHIPPED_ASSETS),
    small=notionals,
    large=notionals,
    urgency=urgencies,
    tod=hours,
)
def test_a_larger_order_is_never_cheaper_than_a_smaller_one(
    asset, small, large, urgency, tod
):
    """Same asset, same urgency, same hour: more size never costs fewer bps.

    Monotonicity in size is what makes the cost model usable as a capacity
    constraint at all. If it ever inverted, a strategy could reduce its modelled
    cost per unit by trading MORE, and every capacity estimate built on the model
    would be an underestimate in the direction that flatters.
    """
    assume(small <= large)
    cheap = cost(asset, small, urgency, tod).bps_expected
    dear = cost(asset, large, urgency, tod).bps_expected
    assert dear >= cheap - 1e-12, f"{asset}: {small} -> {cheap} bps but {large} -> {dear} bps"


@given(
    asset=st.sampled_from(SHIPPED_ASSETS),
    size=notionals,
    urgency=urgencies,
    tod_a=hours,
    tod_b=hours,
)
def test_the_hour_of_day_only_moves_cost_through_the_spread_multiplier(
    asset, size, urgency, tod_a, tod_b
):
    """Two hours with the same multiplier must price identically.

    The shipped ``tod_spread_mult`` is a flat 1.0 (Track V found the intraday
    shape not estimable — D-104), so today every hour must agree exactly. The
    property is written against the multiplier rather than against "flat", so it
    keeps meaning the day a measured shape lands: what it forbids is the hour
    leaking into any term other than the spread.
    """
    params = DEFAULT_ASSET_PARAMS[asset]
    assume(params.tod_spread_mult[tod_a] == params.tod_spread_mult[tod_b])
    assert cost(asset, size, urgency, tod_a) == cost(asset, size, urgency, tod_b)


@given(asset=st.sampled_from(SHIPPED_ASSETS), size=notionals, tod=hours, urgency=urgencies)
def test_urgency_blends_the_two_legs_linearly_on_every_input(asset, size, tod, urgency):
    """``cost(u) == u*cost(1) + (1-u)*cost(0)``, exactly, for every u.

    The SPEC §6 aggregate defines ``bps_expected`` as an urgency-weighted blend
    of the taker and maker legs. Linearity is what lets a caller reason about a
    partially-passive schedule at all; a term that snuck in outside the blend
    (an urgency-dependent impact, say) would break it silently, and the two
    endpoint tests in ``tests/costs/`` cannot see the middle.
    """
    taker = cost(asset, size, 1.0, tod).bps_expected
    maker = cost(asset, size, 0.0, tod).bps_expected
    blended = cost(asset, size, urgency, tod).bps_expected
    expected = urgency * taker + (1.0 - urgency) * maker
    assert blended == pytest.approx(expected, rel=1e-12, abs=1e-12)


# -------------------------------------------------------------- square root


@given(
    sigma=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    notional=st.floats(
        min_value=1.0, max_value=1e9, allow_nan=False, allow_infinity=False,
        allow_subnormal=False,
    ),
    adv=st.floats(
        min_value=1e4, max_value=1e12, allow_nan=False, allow_infinity=False,
        allow_subnormal=False,
    ),
    k=st.floats(min_value=1.0, max_value=100.0, allow_nan=False, allow_infinity=False),
)
def test_impact_scales_as_the_square_root_of_notional(sigma, notional, adv, k):
    """Multiplying the order by ``k²`` multiplies impact by exactly ``k``.

    The square-root law is the one empirical claim ``costs.impact`` makes, and
    it is the reason the turnover penalty is convex rather than linear
    (``allocator.turnover`` builds its whole chord construction on that
    convexity). Stated as a scaling identity rather than as a formula, this
    fails for a linear model, a 3/2 model, or a capped model — none of which a
    single worked example distinguishes from √.
    """
    base = impact_bps(sigma_daily=sigma, order_notional=notional, adv_notional=adv)
    scaled = impact_bps(sigma_daily=sigma, order_notional=notional * k * k, adv_notional=adv)
    assert scaled == pytest.approx(k * base, rel=1e-9, abs=1e-12)


@given(
    sigma=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    notional=st.floats(
        min_value=0.0, max_value=1e12, allow_nan=False, allow_infinity=False,
        allow_subnormal=False,
    ),
    adv=st.floats(
        min_value=1e4, max_value=1e12, allow_nan=False, allow_infinity=False,
        allow_subnormal=False,
    ),
)
def test_impact_is_never_negative_and_vanishes_only_at_zero_size(sigma, notional, adv):
    """Impact is a cost, never a credit, and an order of nothing moves nothing.

    ``impact_bps``'s docstring promises "Expected impact in bps (>= 0)"; this is
    that promise quantified over its whole domain, including the ``y=0`` /
    ``sigma=0`` degenerate corners where a sign error would be invisible.
    """
    value = impact_bps(sigma_daily=sigma, order_notional=notional, adv_notional=adv)
    assert value >= 0.0
    assert math.isfinite(value)
    if notional == 0.0 or sigma == 0.0 or Y_SQRT_IMPACT == 0.0:
        assert value == 0.0


# ------------------------------------------------------------------- fees


@given(volume=st.floats(min_value=0.0, max_value=1e12, allow_nan=False, allow_infinity=False))
def test_the_taker_never_pays_less_than_the_maker_at_any_volume_tier(volume):
    """Crossing the spread is never cheaper than resting, at any 30-day volume.

    RULES §3 binds backtests to the entry tier, but the tier is a *parameter*
    (``fee_volume_30d_usd``), and a schedule transcribed with two rows swapped
    would invert the maker/taker relationship in exactly one volume band — the
    kind of typo an example test at the entry tier cannot reach.
    """
    maker = kraken_spot_fee_bps(liquidity=MAKER, volume_30d_usd=volume)
    taker = kraken_spot_fee_bps(liquidity=TAKER, volume_30d_usd=volume)
    assert 0.0 <= maker <= taker


@given(low=volumes_30d, high=volumes_30d, liquidity=st.sampled_from([MAKER, TAKER]))
def test_fees_never_rise_with_volume(low, high, liquidity):
    """More traded volume never buys a worse fee — the schedule is a ladder down."""
    assume(low <= high)
    assert kraken_spot_fee_bps(liquidity=liquidity, volume_30d_usd=high) <= kraken_spot_fee_bps(
        liquidity=liquidity, volume_30d_usd=low
    )


# ------------------------------------------------------------ input hygiene


@given(
    asset=st.sampled_from(SHIPPED_ASSETS),
    size=st.one_of(
        st.just(0.0),
        st.just(-0.0),
        st.floats(max_value=0.0, allow_nan=False, allow_infinity=False),
        st.just(float("nan")),
    ),
    urgency=urgencies,
    tod=hours,
)
def test_a_non_positive_or_unmeasurable_size_is_always_refused(asset, size, urgency, tod):
    """No size that is not a positive number is ever priced.

    NaN is the one that matters: ``NaN > 0`` is False, so the guard `if not
    size > 0` catches it — but only because it is written in that direction. A
    "clearer" rewrite to `if size <= 0` would let NaN through and return a NaN
    cost, which every downstream comparison then silently answers False to.
    """
    with pytest.raises(ValueError):
        cost(asset, size, urgency, tod)


@given(
    asset=st.sampled_from(SHIPPED_ASSETS),
    size=notionals,
    urgency=st.one_of(
        st.floats(min_value=1.0000001, max_value=1e6, allow_nan=False, allow_infinity=False),
        st.floats(max_value=-1e-9, min_value=-1e6, allow_nan=False, allow_infinity=False),
        st.just(float("nan")),
    ),
    tod=hours,
)
def test_an_urgency_outside_the_unit_interval_is_always_refused(asset, size, urgency, tod):
    """Urgency is a probability of crossing; outside [0, 1] it is not one.

    An urgency above 1 would extrapolate the blend past the taker leg and an
    urgency below 0 past the maker leg — in both cases producing a number the
    two-leg composition never modelled.
    """
    with pytest.raises(ValueError):
        cost(asset, size, urgency, tod)
