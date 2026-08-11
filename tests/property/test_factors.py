"""Factor-model invariants that must hold on ALL inputs (SPEC §11, Track BA).

Three claims in ``factors/`` are quantified over every panel, not over the
worked examples in ``tests/factors/``:

* **Ledoit-Wolf** promises an intensity in ``[0, 1]``, exact trace preservation
  ("total variance is redistributed across the diagonal, never created or
  destroyed"), and an exactly-zero closed form at ``K=1``. All three are
  statements about arbitrary ``(T, K)`` panels; a shrinkage of 1.4 or a trace
  that drifts would not look wrong in any single printed matrix, and would feed
  the pod optimizer a risk model that is quietly the wrong size.
* **Attribution** promises that a return built as an exact linear combination of
  the factors attributes to them, and — the direction SPEC §11 actually cares
  about — that "alpha that is repackaged beta is reported as such". The
  converse matters just as much: a return with no factor content must not be
  handed loadings.
* **The two-timestamp rule** (CLAUDE.md, SPEC §5) says every exposure computes
  on ``known_ts``. That is a claim about data the model has NOT seen, so the way
  to test it is to add some and check that nothing moves. A lookahead is the one
  bug in this repo that makes results better rather than worse, which is why it
  gets a generated tripwire rather than a fixture.
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip(
    "hypothesis",
    reason="hypothesis is not installed — pip install -r requirements-property.txt",
)

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from hypothesis import assume, example, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from factors.attribution import attribute_returns  # noqa: E402
from factors.covariance import (  # noqa: E402
    factor_covariance,
    idiosyncratic_variance,
    ledoit_wolf_shrinkage,
)
from factors.errors import InsufficientDataError  # noqa: E402
from factors.exposures import cross_sectional_exposures  # noqa: E402
from factors.model import estimate_period_factor_returns  # noqa: E402

pytestmark = pytest.mark.property

finite = dict(allow_nan=False, allow_infinity=False, allow_subnormal=False)
observations = st.floats(min_value=-1e3, max_value=1e3, **finite)


@st.composite
def panels(draw, min_t=2, max_t=14, min_k=1, max_k=6):
    """A ``(T observations, K series)`` returns panel."""
    t = draw(st.integers(min_value=min_t, max_value=max_t))
    k = draw(st.integers(min_value=min_k, max_value=max_k))
    scale = draw(st.sampled_from([1e-6, 1e-3, 1.0, 1e3, 1e6]))
    values = draw(
        st.lists(
            st.lists(observations, min_size=k, max_size=k),
            min_size=t,
            max_size=t,
        )
    )
    return np.array(values, dtype=float) * scale


# -------------------------------------------------------------- Ledoit-Wolf


@given(panel=panels())
@settings(max_examples=60)
def test_the_shrinkage_intensity_is_always_a_valid_weight(panel):
    """``shrinkage`` lands in ``[0, 1]`` on every panel — it is a mixing weight.

    ``sigma = s*target + (1-s)*sample``. An ``s`` outside the unit interval is
    not shrinkage at all: below 0 it EXTRAPOLATES away from the target,
    amplifying exactly the noisy correlations the estimator exists to damp;
    above 1 it overshoots past the identity into negative off-diagonals. Both
    produce a matrix that is still symmetric and still plausible-looking.
    """
    _, shrinkage = ledoit_wolf_shrinkage(panel)
    assert isinstance(shrinkage, float)
    assert math.isfinite(shrinkage)
    assert 0.0 <= shrinkage <= 1.0, f"shrinkage {shrinkage} on panel {panel.shape}"


@given(panel=panels())
@settings(max_examples=60)
def test_shrinkage_preserves_total_variance_exactly(panel):
    """``trace(shrunk) == trace(sample)`` — variance is moved, never created.

    The module states this as a guarantee. It holds because the target is
    ``mu*I`` with ``mu = trace(sample)/K``, so both terms of the convex
    combination carry the same trace — an identity that survives any intensity
    but NOT a differently-scaled target (a target built from a median, or from
    the max eigenvalue, would silently rescale the whole risk model while every
    correlation still looked reasonable).
    """
    sigma, _ = ledoit_wolf_shrinkage(panel)
    demeaned = panel - panel.mean(axis=0, keepdims=True)
    sample = demeaned.T @ demeaned / panel.shape[0]
    trace_before = float(np.trace(sample))
    trace_after = float(np.trace(sigma))
    assume(abs(trace_before) > 1e-300)
    assert trace_after == pytest.approx(trace_before, rel=1e-9, abs=1e-300)


@given(panel=panels())
@settings(max_examples=60)
def test_the_shrunk_covariance_is_symmetric_and_positive_semidefinite(panel):
    """No shrunk matrix has a materially negative eigenvalue.

    The pod optimizer wraps this matrix in ``cvxpy.psd_wrap`` and solves a
    quadratic form against it. A genuinely indefinite Σ makes the program
    unbounded along the negative-eigenvalue direction: the optimizer discovers a
    "risk-free" combination of names and levers into it up to the gross cap.
    The tolerance scales with the trace because the eigenvalues do.
    """
    sigma, _ = ledoit_wolf_shrinkage(panel)
    assert np.allclose(sigma, sigma.T, rtol=0, atol=1e-12 * max(1.0, abs(np.trace(sigma))))
    eigenvalues = np.linalg.eigvalsh(0.5 * (sigma + sigma.T))
    floor = -1e-9 * max(1.0, abs(float(np.trace(sigma))))
    assert eigenvalues.min() >= floor, f"min eigenvalue {eigenvalues.min()} on {panel.shape}"


@given(panel=panels(min_k=1, max_k=1))
@settings(max_examples=60)
def test_a_single_series_has_nothing_to_shrink_toward(panel):
    """K=1: shrinkage is EXACTLY 0.0 and the output is EXACTLY the sample variance.

    With one series the target ``mu*I`` is the sample variance itself, so
    ``d² = 0`` by construction and there is no direction to shrink in. The
    module documents this as an exact closed form "for any input", and exactness
    is the claim worth testing: a ``d2 < eps`` guard with a tolerance, or an
    intensity computed as ``0/0``, would return a NaN covariance here and every
    downstream comparison against it would answer False.
    """
    sigma, shrinkage = ledoit_wolf_shrinkage(panel)
    demeaned = panel - panel.mean(axis=0, keepdims=True)
    expected = float((demeaned.T @ demeaned)[0, 0] / panel.shape[0])
    assert shrinkage == 0.0
    assert sigma.shape == (1, 1)
    assert float(sigma[0, 0]) == expected


@given(panel=panels(min_k=2), scale=st.floats(min_value=1e-3, max_value=1e3, **finite))
@settings(max_examples=40)
def test_the_shrinkage_intensity_is_scale_invariant(panel, scale):
    """Measuring returns in percent rather than fractions must not change the intensity.

    The intensity answers "how much of the sample covariance is noise", which is
    a dimensionless question. If it moved with the units, the estimator would be
    shrinking a different amount for the same data depending on who formatted
    it — and the covariance handed to the optimizer would depend on a
    presentation choice.
    """
    _, base = ledoit_wolf_shrinkage(panel)
    _, scaled = ledoit_wolf_shrinkage(panel * scale)
    assert scaled == pytest.approx(base, rel=1e-6, abs=1e-9)


@given(panel=panels(min_k=2))
@settings(max_examples=30)
def test_the_labelled_wrapper_never_reorders_or_renames_a_factor(panel):
    """``factor_covariance`` returns a square frame keyed by the input's own columns.

    The wrapper exists so callers never have to remember a column order; a
    transposed or re-sorted result would still be a valid-looking covariance
    matrix and would silently pair each factor's variance with a different
    factor's name.
    """
    names = [f"f{i}" for i in range(panel.shape[1])]
    frame = pd.DataFrame(panel, columns=names)
    sigma, shrinkage = factor_covariance(frame)
    assert list(sigma.index) == names
    assert list(sigma.columns) == names
    assert 0.0 <= shrinkage <= 1.0
    raw, unshrunk_intensity = factor_covariance(frame, shrink=False)
    assert unshrunk_intensity == 0.0
    assert list(raw.index) == names


@given(panel=panels(min_t=3, min_k=2))
@settings(max_examples=30)
def test_an_under_observed_asset_gets_NaN_idiosyncratic_risk_never_zero(panel):
    """Fewer than two residuals means unknown risk, and unknown is not negligible.

    A fabricated small number here would make an asset look like the safest name
    in the book precisely because nothing is known about it — and
    ``factor_model_covariance`` would then keep it (it drops only non-finite
    entries) and hand the optimizer a free lunch.
    """
    residuals = pd.DataFrame(panel, columns=[f"a{i}" for i in range(panel.shape[1])])
    residuals.iloc[1:, 0] = float("nan")
    variances = idiosyncratic_variance(residuals)
    assert math.isnan(float(variances.iloc[0]))
    for column in residuals.columns[1:]:
        assert float(variances[column]) >= 0.0


# -------------------------------------------------------------- attribution


@st.composite
def factor_panels(draw, min_t=12, max_t=30, min_k=1, max_k=3):
    """A ``(T periods, K factors)`` panel whose design matrix is identifiable.

    Rank-deficiency and near-collinearity make OLS loadings non-unique. That is a
    real data condition ``attribute_returns`` is entitled to answer arbitrarily
    on, and it is not what any property here is about, so it is excluded by
    construction (a random-normal draw, rejected on rank) rather than by
    ``assume`` on a fully generated frame — filtering that late costs a lot of
    examples for nothing.
    """
    t = draw(st.integers(min_value=min_t, max_value=max_t))
    k = draw(st.integers(min_value=min_k, max_value=max_k))
    seed = draw(st.integers(min_value=0, max_value=2**32 - 1))
    rng = np.random.default_rng(seed)
    values = rng.normal(scale=0.02, size=(t, k))
    design = np.column_stack([np.ones(t), values])
    assume(np.linalg.matrix_rank(design) == design.shape[1])
    assume(np.linalg.cond(design) < 1e6)
    return pd.DataFrame(values, columns=[f"f{i}" for i in range(k)])


@st.composite
def attribution_inputs(draw):
    """A factor panel plus an arbitrary target series of exactly matching length."""
    factors = draw(factor_panels())
    seed = draw(st.integers(min_value=0, max_value=2**32 - 1))
    rng = np.random.default_rng(seed)
    target = pd.Series(rng.normal(scale=0.03, size=len(factors)), index=factors.index)
    return factors, target


@given(
    factors=factor_panels(),
    betas=st.lists(st.floats(min_value=-3.0, max_value=3.0, **finite), min_size=3, max_size=3),
    alpha=st.floats(min_value=-0.01, max_value=0.01, **finite),
)
@settings(max_examples=40)
def test_a_return_built_from_the_factors_attributes_entirely_to_them(factors, betas, alpha):
    """An exact linear combination is recovered: right loadings, R² of 1, no residual.

    This is SPEC §11's "'alpha' that is repackaged beta is reported as such" in
    its starkest form — a return that IS the factors, with a small constant
    bolted on. If the regression could not recover a known answer here, no
    verdict built on it would mean anything; and ``is_repackaged_beta`` must
    fire regardless of how large that constant alpha looks in isolation.
    """
    loadings = np.array(betas[: factors.shape[1]], dtype=float)
    target = pd.Series(alpha + factors.to_numpy() @ loadings, index=factors.index)
    # A target with no variance has an undefined R² by construction; that
    # degenerate case is its own property below, not a counterexample to this one.
    assume(float(target.std(ddof=1)) > 1e-12)

    result = attribute_returns(target, factors)
    assert result.r_squared == pytest.approx(1.0, abs=1e-9)
    assert result.alpha == pytest.approx(alpha, abs=1e-8)
    assert np.allclose(result.loadings.to_numpy(), loadings, atol=1e-6)
    assert result.residual_contribution == pytest.approx(0.0, abs=1e-8)
    assert result.is_repackaged_beta is True


@given(inputs=attribution_inputs())
@settings(max_examples=40)
def test_a_return_orthogonal_to_every_factor_attributes_to_none_of_them(inputs):
    """A target with no factor content gets zero loadings, zero alpha, zero R².

    Constructed by projecting an arbitrary series onto the orthogonal complement
    of ``[1 | F]``, so the answer is exact rather than statistical — no
    tolerance for "small enough". This is the direction that protects an honest
    strategy: a model that sprayed loadings onto genuinely idiosyncratic returns
    would report real alpha as repackaged beta and kill a tribute for a
    correlation that is not there.
    """
    factors, raw = inputs
    design = np.column_stack([np.ones(len(factors)), factors.to_numpy()])
    fitted, _, _, _ = np.linalg.lstsq(design, raw.to_numpy(), rcond=None)
    residual = raw.to_numpy() - design @ fitted
    assume(np.linalg.norm(residual) > 1e-6 * max(1.0, float(np.linalg.norm(raw.to_numpy()))))

    result = attribute_returns(pd.Series(residual, index=factors.index), factors)
    assert np.allclose(result.loadings.to_numpy(), 0.0, atol=1e-6)
    assert result.alpha == pytest.approx(0.0, abs=1e-8)
    assert result.r_squared == pytest.approx(0.0, abs=1e-6)
    assert result.is_repackaged_beta is False


@given(inputs=attribution_inputs())
@settings(max_examples=40)
def test_the_attribution_identity_accounts_for_every_unit_of_return(inputs):
    """``total == alpha*n + Σ factor contributions + residual`` — on any inputs at all.

    ``AttributionResult`` states this as a bookkeeping identity: every unit of
    return is alpha, a named factor, or idiosyncratic residual — "none invented
    and none dropped". Unlike the two properties above it makes no assumption
    about the data, which is what makes it the right check for the report a
    tribute's verdict quotes.
    """
    factors, series = inputs
    result = attribute_returns(series, factors)
    reconstructed = (
        result.alpha * result.n_periods
        + float(result.factor_contribution.sum())
        + result.residual_contribution
    )
    scale = max(1.0, abs(result.total_return))
    assert reconstructed == pytest.approx(result.total_return, rel=1e-7, abs=1e-7 * scale)
    assert result.n_periods == len(series)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "DEFECT (reported, not fixed by this track): a return series that NEVER MOVED is "
        "reported as repackaged beta, with an R-squared computed entirely from floating-"
        "point dust. attribute_returns guards the degenerate case with `ss_tot == 0.0` — "
        "an EXACT float test — but for a constant series whose mean does not round-trip "
        "exactly (most constants do not), `sum((y - y.mean())**2)` is ~1e-30 rather than "
        "0.0, so the guard misses and r_squared becomes the ratio of two noise terms. "
        "Minimal case: 7 periods, one factor equal to [0.00, 0.01, ..., 0.06], target a "
        "flat 1.1 -> r_squared = 1.0 EXACTLY and is_repackaged_beta = True, with a fitted "
        "loading of 1.2e-15. A random search over flat targets flags roughly a third of "
        "them, R-squared as high as 0.92 on pure dust. This matters because "
        "is_repackaged_beta is a SPEC §11 verdict input ('alpha that is repackaged beta "
        "is reported as such'): a tribute that was flat over the attribution window — "
        "fully hedged, benched, or simply not filled — is convicted of disguised beta on "
        "no evidence at all, and the reported R-squared of 1.00 makes the conviction look "
        "unanswerable. Fix is a design call for the owner of factors/ (compare ss_tot "
        "against a scale-relative floor, or refuse a target with no variance outright); "
        "this track owns tests/property/ only."
    ),
)
@given(factors=factor_panels(), constant=st.floats(min_value=-10.0, max_value=10.0, **finite))
@example(
    factors=pd.DataFrame({"f0": np.arange(7, dtype=float) / 100.0}),
    constant=1.1,
)
@settings(max_examples=40)
def test_a_flat_return_is_never_reported_as_repackaged_beta(factors, constant):
    """A return that never moved is never explained by factors that did.

    ``is_repackaged_beta`` is a verdict input (SPEC §11), so the question is not
    what R² *is* on a flat series but what the flag does with it. Two paths reach
    here and both must land on False: when the mean round-trips exactly,
    ``ss_tot`` is 0.0 and R² is NaN — and ``nan >= 0.5`` is False only because
    the comparison is written in that direction. When it does not round-trip,
    ``ss_tot`` is float dust and R² is a ratio of two noise terms; the flag must
    still not fire on evidence that small.

    Loadings are asserted separately in absolute terms, because a series with no
    variance cannot load on anything no matter how the ratio comes out — and
    they are correctly ~1e-15 here, which is what makes the R² of 1.0 so
    obviously an artefact rather than a fit.
    """
    target = pd.Series(np.full(len(factors), constant), index=factors.index)
    result = attribute_returns(target, factors)
    assert np.allclose(result.loadings.to_numpy(), 0.0, atol=1e-9)
    assert result.alpha == pytest.approx(constant, rel=1e-9, abs=1e-12)
    assert result.is_repackaged_beta is False, (
        f"a flat return of {constant!r} was reported as repackaged beta "
        f"(r_squared={result.r_squared!r}, loadings={result.loadings.to_numpy()})"
    )
    assert math.isnan(result.r_squared) or result.r_squared < 0.5


@given(factors=factor_panels(), shortfall=st.integers(min_value=0, max_value=2))
@settings(max_examples=30)
def test_a_regression_with_no_residual_degrees_of_freedom_is_always_refused(factors, shortfall):
    """Fewer than ``K + 2`` aligned periods raises instead of fitting perfectly.

    With ``K + 1`` periods OLS interpolates the data exactly: R² is 1.0 and the
    residual is zero by arithmetic, not by evidence. That is the most flattering
    possible attribution and it is indistinguishable, in the result object, from
    a genuine one.
    """
    k = factors.shape[1]
    keep = max(1, k + 1 - shortfall)
    truncated = factors.iloc[:keep]
    series = pd.Series(np.zeros(keep), index=truncated.index)
    with pytest.raises(InsufficientDataError):
        attribute_returns(series, truncated)


# ------------------------------------------------ the cross-sectional model


@given(
    n_assets=st.integers(min_value=5, max_value=9),
    n_factors=st.integers(min_value=1, max_value=3),
    seed=st.integers(min_value=0, max_value=2**16),
)
@settings(max_examples=30)
def test_a_noiseless_cross_section_recovers_its_own_factor_returns(n_assets, n_factors, seed):
    """If ``returns = exposures @ f`` exactly, the regression returns ``f`` exactly.

    The Barra step. A sign flip, a transpose, or a fit against the wrong axis
    would still produce a K-vector of plausible-looking factor returns; only a
    known answer separates them, and only a generated one covers every
    (N, K) shape the function claims to solve.
    """
    rng = np.random.default_rng(seed)
    assume(n_assets > n_factors)
    assets = [f"a{i}" for i in range(n_assets)]
    names = [f"f{i}" for i in range(n_factors)]
    b = rng.normal(size=(n_assets, n_factors))
    assume(np.linalg.matrix_rank(b) == n_factors)
    truth = rng.normal(size=n_factors) * 0.01
    exposures = pd.DataFrame(b, index=assets, columns=names)
    returns = pd.Series(b @ truth, index=assets)

    factor_returns, residuals = estimate_period_factor_returns(exposures, returns)
    assert list(factor_returns.index) == names
    assert np.allclose(factor_returns.to_numpy(), truth, atol=1e-8)
    assert np.allclose(residuals.to_numpy(), 0.0, atol=1e-8)


@given(
    n_assets=st.integers(min_value=1, max_value=4),
    n_factors=st.integers(min_value=1, max_value=4),
)
def test_an_underdetermined_cross_section_is_refused_not_answered(n_assets, n_factors):
    """``N <= K`` has no unique least-squares solution, so it raises.

    ``np.linalg.lstsq`` would happily return the minimum-norm solution — a
    number, not an answer. Shipping it would mean a factor-return history whose
    early periods are arbitrary in a way nothing downstream records.
    """
    assume(n_assets <= n_factors)
    assets = [f"a{i}" for i in range(n_assets)]
    names = [f"f{i}" for i in range(n_factors)]
    exposures = pd.DataFrame(np.ones((n_assets, n_factors)), index=assets, columns=names)
    returns = pd.Series(np.zeros(n_assets), index=assets)
    with pytest.raises(InsufficientDataError):
        estimate_period_factor_returns(exposures, returns)


# --------------------------------------------------- the two-timestamp rule


@st.composite
def pit_universes(draw, n_assets=3):
    """Per-asset PIT price and volume frames on a shared regular grid."""
    length = draw(st.integers(min_value=6, max_value=24))
    step = draw(st.sampled_from([60, 300, 900, 3600]))
    start = pd.Timestamp("2026-01-01T00:00:00Z")
    stamps = pd.to_datetime(
        [start + pd.Timedelta(seconds=step * i) for i in range(length)], utc=True
    )
    prices = {}
    volumes = {}
    for index in range(n_assets):
        asset = f"asset-{index}"
        levels = draw(
            st.lists(
                st.floats(min_value=1.0, max_value=1e5, **finite),
                min_size=length,
                max_size=length,
            )
        )
        traded = draw(
            st.lists(
                st.floats(min_value=1.0, max_value=1e9, **finite),
                min_size=length,
                max_size=length,
            )
        )
        prices[asset] = pd.DataFrame(
            {"known_ts": stamps, "event_ts": stamps, "value": levels}
        )
        volumes[asset] = pd.DataFrame(
            {"known_ts": stamps, "event_ts": stamps, "value": traded}
        )
    cut = draw(st.integers(min_value=2, max_value=length - 1))
    return prices, volumes, stamps[cut], pd.Timedelta(seconds=step * length * 2), \
        pd.Timedelta(seconds=step * 2)


@given(
    universe=pit_universes(),
    future=st.lists(st.floats(min_value=1.0, max_value=1e9, **finite), min_size=4, max_size=4),
)
@settings(max_examples=40)
def test_data_that_arrives_after_eval_ts_can_never_change_an_exposure(universe, future):
    """Append arbitrary rows with ``known_ts > eval_ts``; every exposure is unchanged.

    This is the lookahead tripwire. The whole point of the two-timestamp rule is
    that a value the model could not have known must not reach it, and the only
    way to test "must not reach it" is to supply such a value and demand that
    nothing moves — bit for bit, not approximately.

    It can fail in ways an example never shows: a ``.iloc[-1]`` taken before the
    window filter, a resample that spans the cutoff, a mean over the whole frame
    rather than the trailing window. Each of those makes backtests better, which
    is why it is the one class of bug this repo treats as disqualifying.
    """
    prices, volumes, eval_ts, window, freq = universe
    baseline = cross_sectional_exposures(
        prices, eval_ts, window=window, return_freq=freq, volumes=volumes
    )

    contaminated_prices = {}
    contaminated_volumes = {}
    for asset in prices:
        stamps = pd.to_datetime(
            [eval_ts + pd.Timedelta(seconds=60 * (i + 1)) for i in range(len(future))], utc=True
        )
        rows = pd.DataFrame({"known_ts": stamps, "event_ts": stamps, "value": future})
        contaminated_prices[asset] = pd.concat([prices[asset], rows], ignore_index=True)
        contaminated_volumes[asset] = pd.concat([volumes[asset], rows], ignore_index=True)

    after = cross_sectional_exposures(
        contaminated_prices, eval_ts, window=window, return_freq=freq,
        volumes=contaminated_volumes,
    )
    assert list(after.index) == list(baseline.index)
    assert list(after.columns) == list(baseline.columns)
    difference = (after - baseline).abs().to_numpy()
    both_nan = np.isnan(after.to_numpy()) & np.isnan(baseline.to_numpy())
    assert np.all(both_nan | (difference == 0.0)), (
        "an exposure moved when data the model could not have known was appended:\n"
        f"before:\n{baseline}\nafter:\n{after}"
    )
