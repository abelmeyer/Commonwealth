"""The turnover penalty must never undercharge the cost model (SPEC §11).

``allocator.turnover`` samples ``costs.aggregate.cost`` at a handful of knots
and hands cvxpy the piecewise-linear chord interpolant through them. The whole
construction rests on one claim, stated in the module's own docstring: *for a
convex function the chords lie ON the curve at the knots and ABOVE it between
them*, so the program over-prices turnover and can therefore only ever trade
LESS than the true cost would justify.

``tests/allocator/test_turnover.py`` checks that identity **at the knots**,
which is the easy half — at a knot the chord is exact by construction, so the
check cannot fail no matter what shape the cost model has. The half that
carries the claim is the space BETWEEN knots, and there is no finite set of
examples that covers it. That is what is generated here: trade fractions drawn
anywhere in the sampled span, against penalties built at many NAVs, urgencies
and knot counts.

Why this can fail: the factory verifies convexity only by checking that the
sampled chord slopes are non-decreasing, which is necessary but not sufficient
for the *underlying* function to be convex. A cost model that dipped between
two knots — a fee tier crossed mid-span, a capped-impact term, a spread floor —
would pass the factory's check and still leave the interpolant below the curve
somewhere. The generated sweep is what would see it.
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

from hypothesis import assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from allocator.errors import PolicyError  # noqa: E402
from allocator.turnover import (  # noqa: E402
    TurnoverPenalty,
    turnover_penalty_from_cost_model,
)
from costs.aggregate import DEFAULT_ASSET_PARAMS  # noqa: E402

pytestmark = pytest.mark.property

ASSETS = sorted(DEFAULT_ASSET_PARAMS)

#: Book sizes from a hobby account to a real pod. Impact is nonlinear in
#: absolute notional, so the NAV is what decides how curved the sampled cost
#: curve actually is — a penalty built at $10k and one built at $1bn are
#: different shapes, and only one of them stresses the chord bound.
navs = st.floats(
    min_value=1e4, max_value=1e10, allow_nan=False, allow_infinity=False, allow_subnormal=False
)
urgencies = st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)
spans = st.floats(min_value=0.01, max_value=4.0, allow_nan=False, allow_infinity=False)
knot_counts = st.integers(min_value=2, max_value=12)
hours = st.integers(min_value=0, max_value=23)
#: Where in the span to probe, as a fraction of it — drawn independently of the
#: span so the probe lands between knots as often as on them.
positions = st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)


@st.composite
def penalties(draw, assets=None):
    """A ``TurnoverPenalty`` plus the span it was sampled over."""
    names = tuple(assets) if assets is not None else tuple(
        draw(st.lists(st.sampled_from(ASSETS), min_size=1, max_size=3, unique=True))
    )
    span = draw(spans)
    penalty = turnover_penalty_from_cost_model(
        names,
        nav_usd=draw(navs),
        urgency=draw(urgencies),
        tod=draw(hours),
        max_trade_fraction=span,
        n_knots=draw(knot_counts),
    )
    return penalty, span


# ------------------------------------------------------- the central claim


@given(built=penalties(), position=positions)
@settings(max_examples=60)
def test_the_penalty_never_undercharges_the_cost_model_anywhere_in_its_span(
    built, position
):
    """At every trade size in the sampled span, the charged penalty >= the model's.

    This is the invariant the pod optimizer's honesty reduces to. If the chord
    interpolant ever dipped below the cost model, the program would believe a
    rebalance is cheaper than the Arena would charge for it, and would trade
    into the gap — and because both numbers are reported side by side on
    ``PodOptimization``, the error would look like a rounding difference rather
    than a systematic subsidy.

    The tolerance is one ulp-scale slack on the comparison itself, not a
    licence for a real gap: an undercharge that survives ``1e-15`` relative is a
    shape error, not float noise.
    """
    penalty, span = built
    x = position * span
    for asset in penalty.assets:
        charged = penalty.evaluate(asset, x)
        modelled = penalty.cost_model_value(asset, x)
        assert charged >= modelled - 1e-15 * max(1.0, abs(modelled)), (
            f"{asset}: penalty charged {charged!r} at trade fraction {x!r} is BELOW the "
            f"cost model's own {modelled!r} — the chord no longer bounds the model"
        )


@given(built=penalties())
@settings(max_examples=40)
def test_the_penalty_is_exact_at_every_sampled_knot(built):
    """At a knot the chord touches the curve; the over-estimate is strictly interior.

    Pairs with the property above: without this one, a penalty that simply
    returned ``+inf`` everywhere would satisfy "never undercharges" perfectly
    and be useless. Exactness at the knots is what makes the bound tight.
    """
    penalty, _ = built
    for asset in penalty.assets:
        for trade_fraction, cost_value in penalty.knots(asset):
            assert penalty.evaluate(asset, trade_fraction) == pytest.approx(
                cost_value, rel=1e-12, abs=1e-18
            )


@given(built=penalties(), a=positions, b=positions, t=positions)
@settings(max_examples=40)
def test_the_penalty_is_convex_on_every_chord_of_its_own_domain(built, a, b, t):
    """``f(ta + (1-t)b) <= t·f(a) + (1-t)·f(b)`` — convexity, quantified.

    cvxpy is handed these chords as ``y >= slope*x + intercept`` constraints and
    minimises ``y``; that epigraph lift is only equivalent to "the penalty" if
    the penalty really is the max of a family of lines, i.e. convex. A
    non-convex penalty would still *solve*, quietly, at the wrong optimum.
    """
    penalty, span = built
    x_a, x_b = a * span, b * span
    mixed = t * x_a + (1.0 - t) * x_b
    for asset in penalty.assets:
        lhs = penalty.evaluate(asset, min(mixed, span))
        rhs = t * penalty.evaluate(asset, x_a) + (1.0 - t) * penalty.evaluate(asset, x_b)
        assert lhs <= rhs + 1e-12 * max(1.0, abs(rhs))


@given(built=penalties(), a=positions, b=positions)
@settings(max_examples=40)
def test_trading_more_never_costs_less(built, a, b):
    """The penalty is non-decreasing in trade size, everywhere.

    A penalty that dipped would give the optimizer a reason to churn — buy the
    cheaper larger trade — which is the precise failure "turnover penalty is
    where TC is won" is meant to prevent.
    """
    penalty, span = built
    assume(a <= b)
    for asset in penalty.assets:
        assert penalty.evaluate(asset, a * span) <= penalty.evaluate(asset, b * span) + 1e-15


@given(built=penalties())
@settings(max_examples=30)
def test_not_trading_is_free(built):
    """A zero trade is charged exactly zero, in both the penalty and the model.

    Worth stating because the chords are ``(slope, intercept)`` pairs and every
    secant of a convex curve except the first has a NEGATIVE intercept; the max
    at ``x=0`` is therefore zero only if the origin knot is really in the set.
    Drop it and a pod that rebalances nothing gets charged a credit.
    """
    penalty, _ = built
    for asset in penalty.assets:
        assert penalty.evaluate(asset, 0.0) == 0.0
        assert penalty.cost_model_value(asset, 0.0) == 0.0


# ------------------------------------------------------ refusals and hygiene


@given(built=penalties(), overshoot=st.floats(min_value=1e-6, max_value=100.0,
                                              allow_nan=False, allow_infinity=False))
@settings(max_examples=30)
def test_any_trade_past_the_sampled_span_is_refused_rather_than_extrapolated(
    built, overshoot
):
    """Beyond the last chord the interpolant UNDER-estimates a convex cost.

    Extrapolating the final secant past the last knot puts the line below the
    curve — the one direction this whole module refuses to be wrong in. So the
    answer past the span has to be a refusal, for every overshoot, not a
    best-effort number.

    ``cost_model_value`` is deliberately NOT bounded the same way and must keep
    answering: it re-evaluates ``costs.aggregate`` itself rather than the chord
    approximation, and the cost model is defined at every positive notional.
    The asymmetry is the point — the approximation is what has a domain, not the
    thing it approximates — so it is asserted here rather than left to be
    rediscovered as a surprise.
    """
    penalty, span = built
    for asset in penalty.assets:
        with pytest.raises(PolicyError):
            penalty.evaluate(asset, span + overshoot)
        beyond = penalty.cost_model_value(asset, span + overshoot)
        assert math.isfinite(beyond) and beyond >= 0.0


@given(
    built=penalties(),
    bad=st.one_of(
        st.floats(max_value=-1e-9, min_value=-1e6, allow_nan=False, allow_infinity=False),
        st.just(float("nan")),
        st.just(float("inf")),
        st.just(float("-inf")),
    ),
)
@settings(max_examples=30)
def test_a_negative_or_unmeasurable_trade_size_is_refused(built, bad):
    """``|w - w_prev|`` is an absolute value; anything else is a caller bug.

    NaN is the one that has to be checked explicitly: ``nan < 0.0`` is False, so
    a guard written only as a sign test would pass NaN straight through into a
    ``max()`` over the chord lines and return NaN as a cost.
    """
    penalty, _ = built
    for asset in penalty.assets:
        with pytest.raises(PolicyError):
            penalty.evaluate(asset, bad)


@given(unknown=st.text(max_size=12), built=penalties(assets=("BTC-USD",)))
@settings(max_examples=30)
def test_an_asset_the_penalty_never_priced_is_refused_not_defaulted(unknown, built):
    """No asset is ever silently charged zero turnover cost.

    A name that fell out of the sampled table and defaulted to a free curve
    would be the cheapest name in the book to trade, by construction — the
    optimizer would concentrate turnover in exactly the asset nobody priced.
    """
    penalty, _ = built
    assume(unknown not in penalty.assets)
    with pytest.raises(PolicyError):
        penalty.evaluate(unknown, 0.1)
    with pytest.raises(PolicyError):
        penalty.pieces(unknown)


@given(
    fake=st.one_of(
        st.none(),
        st.floats(allow_nan=False, allow_infinity=False),
        st.text(max_size=6),
        st.dictionaries(st.text(max_size=3), st.floats(allow_nan=False), max_size=2),
    )
)
def test_no_hand_typed_cost_curve_can_be_smuggled_in_as_a_parameter_table(fake):
    """Every entry in ``params`` must be an ``AssetCostParams``, by identity.

    SPEC §11's "c(·) = Arena cost model" is enforced here as a type constraint
    rather than a review comment: a duck-typed stand-in carrying the right
    attribute names would be a made-up bps curve wearing the cost model's
    clothes, and it would be indistinguishable in the audit trail.
    """
    with pytest.raises(PolicyError):
        turnover_penalty_from_cost_model(["BTC-USD"], nav_usd=1e6, params={"BTC-USD": fake})


@given(
    nav=st.one_of(
        st.floats(max_value=0.0, min_value=-1e9, allow_nan=False, allow_infinity=False),
        st.just(float("nan")),
        st.just(float("inf")),
    )
)
def test_a_book_of_no_size_cannot_price_turnover(nav):
    """Impact is a function of absolute notional, so NAV must be a real book size.

    With a NAV of zero every trade fraction maps to a zero-notional order and
    the impact term vanishes — the penalty would price a full portfolio flip at
    fees-and-spread only, which is the cheapest possible lie about turnover.
    """
    with pytest.raises(PolicyError):
        turnover_penalty_from_cost_model(["BTC-USD"], nav_usd=nav)


@given(built=penalties())
@settings(max_examples=20)
def test_a_built_penalty_is_immutable_and_cannot_be_reconstructed_by_hand(built):
    """The factory is the only way in, and nothing can be edited afterwards."""
    penalty, _ = built
    with pytest.raises(AttributeError):
        penalty.nav_usd = 1.0
    with pytest.raises(Exception):
        TurnoverPenalty(object(), {}, {}, {}, 1.0, 1.0, 12, 1.0)


@given(built=penalties())
@settings(max_examples=30)
def test_the_sampled_curve_is_always_a_priced_increasing_ladder(built):
    """Knots are ordered, start at the origin, and every cost is finite and >= 0.

    The origin knot is what makes ``evaluate(0) == 0`` true (see above); the
    ordering is what makes "the chord between consecutive knots" mean anything
    at all. Both are established inside the factory and neither is re-checked
    on the way out, so this is the only place they are asserted for arbitrary
    build parameters.
    """
    penalty, span = built
    for asset in penalty.assets:
        knots = penalty.knots(asset)
        assert knots[0] == (0.0, 0.0)
        xs = [x for x, _ in knots]
        costs = [c for _, c in knots]
        assert xs == sorted(xs)
        assert xs[-1] == pytest.approx(span)
        assert all(math.isfinite(c) and c >= 0.0 for c in costs)
        assert costs == sorted(costs)
