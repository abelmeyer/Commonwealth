"""Allocator weight and drawdown-ladder invariants (SPEC §11).

The allocator landed on main in Track AB (PR #60) while this track was in
flight, so these properties run against the real thing.

`tests/allocator/` already pins the pipeline's stage order and the closed-form
cases. What it cannot do by enumeration is the universal half of SPEC §11, and
that is what is generated here. The invariant that carries the most weight is
the least obvious one:

    sum(weights) + cash_weight == 1        NOT sum(weights) == 1

Stages 2 and 3 renormalise — they are *relative*, deciding who gets more of the
book. Stage 4, the ladder, does not — it is *absolute*, deciding how much book
there is. Capital cut from a drawn-down pod is released to cash. If the ladder
renormalised, a pod hitting -8% would make every surviving pod **larger** and
leave total portfolio risk unchanged, by a rule whose entire purpose is to cut
risk after losses. That is a bug an example-based test can easily miss, because
on any single hand-written case the numbers still look plausible.

So the properties below attack it from the direction that would catch it on all
inputs: deepening one pod's drawdown must never increase any other pod's weight.
"""
from __future__ import annotations

import datetime as _dt
import math

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

import numpy as np  # noqa: E402
from hypothesis import assume, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from allocator import (  # noqa: E402
    BENCH_THRESHOLD,
    HALVE_THRESHOLD,
    RUNG_MULTIPLIERS,
    AllocatorError,
    LadderRung,
    LiveReturnObservation,
    PolicyError,
    allocate,
    apply_ladder,
    inverse_volatility_weights,
    ladder_multiplier,
    ladder_rung,
    live_track_record,
    quantise_drawdown,
    risk_parity_weights,
)

pytestmark = pytest.mark.property

#: Floating-point slack for a sum-to-one assertion over <=6 terms.
SUM_TOLERANCE = 1e-9

EPOCH = _dt.date(2026, 1, 1)

pod_ids = st.text(alphabet="abcdefgh", min_size=1, max_size=4)
#: Drawdowns are non-positive by definition (0.0 at a new high-water mark).
drawdowns = st.floats(
    min_value=-1.0, max_value=0.0, allow_nan=False, allow_infinity=False, allow_subnormal=False
)
weights = st.floats(
    min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False, allow_subnormal=False
)


@st.composite
def weighted_books(draw, min_pods=1, max_pods=5):
    """A pre-ladder book: pod -> weight summing to 1, plus a drawdown each."""
    pods = draw(st.lists(pod_ids, min_size=min_pods, max_size=max_pods, unique=True))
    raw = draw(
        st.lists(
            st.floats(min_value=0.01, max_value=1.0, allow_nan=False, allow_infinity=False),
            min_size=len(pods),
            max_size=len(pods),
        )
    )
    total = math.fsum(raw)
    book = {pod: value / total for pod, value in zip(pods, raw)}
    dd = {pod: draw(drawdowns) for pod in pods}
    return book, dd


# ------------------------------------------------------ the ladder itself


@given(a=drawdowns, b=drawdowns)
def test_the_ladder_is_monotone_in_drawdown(a, b):
    """Losing more money never buys a pod more capital. On any pair of inputs.

    This is what makes the ladder a risk control rather than a formula. A
    non-monotone ladder can look right at every hand-picked example and still
    contain an interval where deepening a drawdown raises the allocation —
    exactly the interval an example-based test walks past.
    """
    shallower, deeper = max(a, b), min(a, b)  # drawdowns are negative
    assert ladder_multiplier(deeper) <= ladder_multiplier(shallower)
    assert quantise_drawdown(deeper) <= quantise_drawdown(shallower)


@given(drawdown=drawdowns)
def test_every_multiplier_is_a_declared_rung_and_matches_its_threshold(drawdown):
    """Re-derived from SPEC §11's two rungs, not read back from the code.

    Boundaries are inclusive per `allocator/ladder.py`'s decision 2: exactly
    -5% is halved, exactly -8% is benched — a threshold reached, not exceeded.
    """
    multiplier = ladder_multiplier(drawdown)
    rung = ladder_rung(drawdown)

    assert multiplier in (0.0, 0.5, 1.0)
    assert multiplier == RUNG_MULTIPLIERS[rung]

    quantised = quantise_drawdown(drawdown)
    if quantised <= BENCH_THRESHOLD:
        assert rung is LadderRung.BENCHED and multiplier == 0.0
    elif quantised <= HALVE_THRESHOLD:
        assert rung is LadderRung.HALVED and multiplier == 0.5
    else:
        assert rung is LadderRung.FULL and multiplier == 1.0


@given(drawdown=drawdowns)
def test_quantisation_is_a_fixed_point(drawdown):
    """Quantising twice is quantising once — otherwise the rung a pod lands on
    would depend on how many times the value passed through the pipeline."""
    once = quantise_drawdown(drawdown)
    assert quantise_drawdown(once) == once
    assert ladder_rung(once) is ladder_rung(drawdown)


@given(
    bad=st.one_of(
        st.floats(min_value=1e-9, max_value=10.0, allow_nan=False, allow_infinity=False),
        st.just(float("nan")),
        st.just(float("inf")),
        st.just(float("-inf")),
        st.floats(min_value=-100.0, max_value=-1.0000001, allow_nan=False, allow_infinity=False),
        # Non-numeric text only. `quantise_drawdown` coerces with `float()` by
        # design, so the string "0" is a legitimate 0.0 drawdown, not a refusal
        # case — an earlier version of this strategy generated it and failed the
        # test on the test's own mistake rather than on the allocator's.
        st.text(alphabet="abcxyz ", min_size=1, max_size=4),
        st.none(),
    )
)
def test_any_impossible_drawdown_is_refused(bad):
    """A positive "drawdown" means the caller passed a return; below -100% means
    a pod lost more than its capital. Both are upstream reconciliation failures
    and neither may be quietly coerced into a rung."""
    with pytest.raises(PolicyError):
        quantise_drawdown(bad)
    with pytest.raises(PolicyError):
        ladder_multiplier(bad)


# ------------------------------------- the ladder over a book: conservation


@given(book=weighted_books())
def test_the_ladder_conserves_weight_between_the_book_and_cash(book):
    """Nothing is created and nothing vanishes: what leaves a pod becomes cash.

    This is the sum-to-one invariant in its honest form. Asserting
    `sum(weights) == 1` after the ladder would be *wrong* — and a suite that
    asserted it would push someone to "fix" the allocator by renormalising,
    which is the very bug the design exists to avoid.
    """
    pre, dd = book
    outcome = apply_ladder(pre, dd)

    pre_total = math.fsum(pre.values())
    post_total = math.fsum(outcome.weights.values())
    assert abs(post_total + outcome.cash_weight - pre_total) <= SUM_TOLERANCE
    assert outcome.released_weight >= -SUM_TOLERANCE
    assert abs(outcome.released_weight - outcome.cash_weight) <= SUM_TOLERANCE


@given(book=weighted_books())
def test_the_ladder_never_raises_a_pods_weight_and_never_goes_negative(book):
    pre, dd = book
    outcome = apply_ladder(pre, dd)

    assert set(outcome.weights) == set(pre)
    for pod, weight in outcome.weights.items():
        assert math.isfinite(weight)
        assert 0.0 <= weight <= pre[pod] + SUM_TOLERANCE
        assert weight == pytest.approx(pre[pod] * ladder_multiplier(dd[pod]))

    for pod in outcome.benched:
        assert outcome.weights[pod] == 0.0


@given(book=weighted_books(min_pods=2), victim=st.integers(min_value=0, max_value=9))
def test_deepening_one_pods_drawdown_never_levers_up_its_neighbours(book, victim):
    """The no-redistribution property — SPEC §11's whole point, quantified.

    Take any book, deepen exactly one pod's drawdown to the bottom of the
    ladder, and every *other* pod's weight must be byte-for-byte what it was.
    If the ladder ever renormalised, this is the property that would fail, and
    it would fail on nearly every input rather than on some unlucky corner.
    """
    pre, dd = book
    pods = sorted(pre)
    target = pods[victim % len(pods)]

    before = apply_ladder(pre, dd)
    worse = dict(dd)
    worse[target] = -1.0  # bottom rung: benched
    after = apply_ladder(pre, worse)

    assert after.weights[target] == 0.0
    for pod in pods:
        if pod == target:
            continue
        assert after.weights[pod] == before.weights[pod], (
            f"benching {target!r} changed {pod!r}: "
            f"{before.weights[pod]} -> {after.weights[pod]}"
        )
    assert after.cash_weight >= before.cash_weight - SUM_TOLERANCE


@given(book=weighted_books())
def test_the_ladder_refuses_a_book_it_cannot_fully_measure(book):
    """A missing drawdown is an error, never an assumed 0.0. The one thing worse
    than benching a healthy pod is failing to bench a losing one because its
    data did not arrive."""
    pre, dd = book
    pod = sorted(pre)[0]

    short = dict(dd)
    del short[pod]
    with pytest.raises(PolicyError):
        apply_ladder(pre, short)

    extra = dict(dd)
    extra["a-pod-with-no-weight"] = -0.01
    with pytest.raises(PolicyError):
        apply_ladder(pre, extra)


@given(
    book=weighted_books(),
    bad=st.sampled_from([-1.0, float("nan"), float("inf")]),
)
def test_the_ladder_refuses_a_negative_or_non_finite_weight(book, bad):
    """This allocator is long-only; a negative weight is a short of a pod."""
    pre, dd = book
    corrupted = dict(pre)
    corrupted[sorted(pre)[0]] = bad
    with pytest.raises(PolicyError):
        apply_ladder(corrupted, dd)


# ------------------------------------------------- the risk-parity baseline


@st.composite
def covariances(draw, min_n=1, max_n=4):
    """A genuinely PSD covariance matrix: Σ = A Aᵀ + εI.

    Generated as a factor product rather than by drawing entries directly —
    a matrix of random entries is almost never positive semi-definite, so a
    naive generator would spend every example in `validate_covariance`'s
    refusal path and never reach the solver.
    """
    n = draw(st.integers(min_value=min_n, max_value=max_n))
    entries = draw(
        st.lists(
            st.floats(min_value=-0.4, max_value=0.4, allow_nan=False, allow_infinity=False),
            min_size=n * n,
            max_size=n * n,
        )
    )
    a = np.array(entries, dtype=float).reshape(n, n)
    sigma = a @ a.T + np.eye(n) * 1e-3
    return (sigma + sigma.T) / 2.0


@given(sigma=covariances())
@settings(max_examples=30)
def test_risk_parity_weights_sum_to_one_and_are_never_negative(sigma):
    """The charter's baseline invariant, on any admissible covariance.

    Long-only and fully invested is what makes the ladder's later subtraction
    meaningful: it can only ever *reduce* a positive weight.
    """
    weights_vector = risk_parity_weights(sigma)

    assert weights_vector.shape == (sigma.shape[0],)
    assert np.all(np.isfinite(weights_vector))
    assert np.all(weights_vector >= 0.0), f"negative weight: {weights_vector}"
    assert abs(float(weights_vector.sum()) - 1.0) <= 1e-9


@given(
    sigma=covariances(),
    scale=st.floats(min_value=0.01, max_value=100.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=30)
def test_risk_parity_is_scale_invariant(sigma, scale):
    """Risk parity depends on the shape of the covariance, not its units.

    A real mathematical property of the objective, so a solver that quietly
    became scale-dependent (an absolute tolerance used where a relative one
    belongs, say) is caught here rather than by someone noticing that the
    weights changed when returns were re-expressed in basis points.
    """
    base = risk_parity_weights(sigma)
    scaled = risk_parity_weights(sigma * scale)
    assert np.allclose(base, scaled, atol=1e-7), f"{base} vs {scaled}"


@given(
    variances=st.lists(
        st.floats(min_value=1e-4, max_value=1.0, allow_nan=False, allow_infinity=False),
        min_size=2,
        max_size=4,
    )
)
@settings(max_examples=30)
def test_uncorrelated_pods_get_inverse_volatility_weights(variances):
    """With no correlations, equal-risk-contribution has a closed form: w ∝ 1/σ.

    The generated check of an identity the package itself documents, which is
    the strongest kind of oracle available here — it is derivable independently
    of the iterative solver that computes it.
    """
    sigma = np.diag(np.array(variances, dtype=float))
    assert np.allclose(risk_parity_weights(sigma), inverse_volatility_weights(sigma), atol=1e-9)


# --------------------------------------------------- the pipeline, end to end


def _track(pod, returns):
    observations = [
        LiveReturnObservation(EPOCH + _dt.timedelta(days=i), float(r), f"recon-{pod}-{i}")
        for i, r in enumerate(returns)
    ]
    return live_track_record(pod, observations, 252)


@st.composite
def live_books(draw, min_pods=2, max_pods=3, length=60):
    pods = draw(st.lists(pod_ids, min_size=min_pods, max_size=max_pods, unique=True))
    records = []
    for pod in pods:
        returns = draw(
            st.lists(
                st.floats(
                    min_value=-0.05, max_value=0.05,
                    allow_nan=False, allow_infinity=False, allow_subnormal=False,
                ),
                min_size=length,
                max_size=length,
            )
        )
        records.append(_track(pod, returns))
    return records


@given(records=live_books())
@settings(max_examples=25)
def test_an_allocation_always_accounts_for_the_whole_book(records):
    """`total_allocated + cash_weight == 1`, on any set of live tracks.

    An allocator that returned weights summing to more than 1 would be levering
    the book by an amount nobody approved; less than 1 without the shortfall
    named as cash would be capital silently idle and an exposure report that
    does not match the exposure.

    `allocate` is permitted to *refuse* — a near-singular covariance is a real
    condition and `AllocatorError` is the documented answer to it. What it is
    not permitted to do is return an allocation that fails to add up. The
    companion test below keeps this from passing vacuously by refusal.
    """
    try:
        result = allocate(records)
    except AllocatorError:
        return

    assert abs(result.total_allocated + result.cash_weight - 1.0) <= SUM_TOLERANCE
    for pod, weight in result.weights.items():
        assert math.isfinite(weight), f"{pod} has a non-finite weight {weight}"
        assert weight >= 0.0, f"{pod} has a negative weight {weight}"
    assert result.cash_weight >= -SUM_TOLERANCE
    assert set(result.weights) == set(result.pod_ids)


@given(records=live_books())
@settings(max_examples=25)
def test_the_reported_rung_matches_the_weight_the_pod_actually_got(records):
    """The audit trail is not decoration: a pod reported as benched holds zero,
    and a pod reported as halved holds exactly half its pre-ladder weight.

    A rung label that drifted from the arithmetic would make the explain()
    record — the thing a post-mortem reads months later — a fiction.
    """
    try:
        result = allocate(records)
    except AllocatorError:
        return

    pre_ladder = {stage.name: stage for stage in result.stages}["regime_tilt"].weights

    for pod, rung in result.rungs.items():
        expected = pre_ladder[pod] * RUNG_MULTIPLIERS[rung]
        assert result.weights[pod] == pytest.approx(expected), (
            f"{pod} reported {rung.value} but holds {result.weights[pod]} "
            f"against a pre-ladder {pre_ladder[pod]}"
        )
    for pod in result.benched:
        assert result.weights[pod] == 0.0


def test_a_healthy_book_really_does_produce_an_allocation():
    """Non-vacuity guard for the two properties above, which are allowed to
    return early on a documented refusal. Without this, an `allocate` that
    raised on everything would satisfy both of them."""
    records = [
        _track("alpha", [0.004 + 0.01 * math.sin(i / 4.0) for i in range(80)]),
        _track("beta", [0.003 + 0.008 * math.cos(i / 5.0) for i in range(80)]),
    ]
    result = allocate(records)

    assert result.total_allocated > 0.0
    assert abs(result.total_allocated + result.cash_weight - 1.0) <= SUM_TOLERANCE
    assert set(result.weights) == {"alpha", "beta"}


@given(records=live_books(), backdate=st.integers(min_value=1, max_value=400))
@settings(max_examples=20)
def test_a_backdated_as_of_is_always_refused(records, backdate):
    """The two-timestamp rule at the allocator's boundary (CLAUDE.md).

    Stamping a decision with a date earlier than the last observation it read
    would be a look-ahead that silently flatters any walk-forward study built
    on this function — and it is the kind of thing that gets introduced by a
    caller passing "today" without thinking, not by anyone deciding to cheat.
    """
    last_observed = max(
        record.known_timestamps()[-1] for record in records
    )
    stale = last_observed - _dt.timedelta(days=backdate)
    assume(stale < last_observed)

    with pytest.raises(PolicyError):
        allocate(records, as_of=stale)
