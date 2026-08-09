"""Deliverable (4): a backtest Sharpe must be *unrepresentable*, not discouraged.

Track AB: "scaling on LIVE performance only — the API must not even accept a
backtest Sharpe as input (make the wrong call unrepresentable, not merely
discouraged)."

"Discouraged" would be a docstring saying *please pass live returns*.
"Unrepresentable" has to mean there is no expression a caller can write that
gets a backtest number into the allocator. Four properties get checked here,
and together they close the obvious routes:

* **No statistic is a parameter.** Introspection over every exported callable
  and every public method of every exported class: no parameter name refers to
  a Sharpe, an information ratio, a return series, or a P&L. You cannot pass a
  backtest Sharpe because there is nowhere to put one. This is the test that
  fails if someone later adds a well-meaning ``sharpe_override=``.
* **The carrier cannot be forged.** Direct construction, subclassing, and
  mutation of ``LiveTrackRecord`` / ``LiveScenarioSet`` all raise.
* **Lookalikes are rejected at the boundary.** A duck-typed object with every
  attribute and method the real record has is refused, because the check is
  ``type(x) is LiveTrackRecord`` rather than ``isinstance``.
* **Observations require an exchange reconciliation stamp**, which a backtest
  cannot honestly produce.
"""
from __future__ import annotations

import datetime as _dt
import inspect
import re

import numpy as np
import pytest

import allocator
from allocator import (
    LiveReturnObservation,
    LiveScenarioSet,
    LiveTrackRecord,
    NotLiveEvidenceError,
    live_track_record,
)
from tests.allocator.conftest import deterministic_returns, observations, track

# Parameter names that would let a caller inject a performance figure computed
# somewhere this package cannot vouch for.
BANNED_PARAMETER_PATTERN = re.compile(
    r"sharpe|sortino|info_ratio|information_ratio|backtest|simulat|hypothetic|"
    r"paper_|arena|pnl|p_and_l|equity|track_record_stats|performance_score|"
    r"expected_alpha|forecast",
    re.IGNORECASE,
)


# Types that *carry computed output* rather than accept input. Their
# constructors are internal plumbing — `allocate()` builds them, callers read
# them — so a Sharpe-valued field on one of them is a recorded result, not an
# injection point. Listed explicitly so that reclassifying a type as a result
# object is a visible, reviewable act rather than a silent exemption.
RESULT_TYPES = frozenset(
    {
        "AllocationResult",
        "StageWeights",
        "PerformanceScale",
        "RegimeDecision",
        "LadderOutcome",
        "ProgramResult",
        "MVvsCVaRCounterfactual",
        "DynamicVsStatic",
        "CounterfactualLine",
        # Track BB additions, same classification test as above: built by the
        # package, read by callers. PodOptimization records a solved program;
        # RotationStep/RotationPath record what the hysteresis gate decided.
        "PodOptimization",
        "RotationStep",
        "RotationPath",
    }
)

# The ONE Sharpe-valued parameter in the package, and why it is not a loophole:
# `ScalingPolicy.neutral_sharpe` is the pre-registered level at which the
# performance multiplier is exactly 1.0. It is a single scalar applied
# identically to every pod, so it cannot encode any individual pod's history —
# it shifts the whole map up or down and can never reorder pods against each
# other. `test_neutral_sharpe_cannot_encode_a_single_pods_performance` proves
# that property behaviourally rather than asserting it.
POLICY_CONSTANT_ALLOWLIST = {"ScalingPolicy.__init__": {"neutral_sharpe"}}


def _public_callables(include_result_types: bool = False):
    """Every exported callable, plus every public method of every exported class."""
    seen = []
    for name in allocator.__all__:
        obj = getattr(allocator, name)
        if inspect.isclass(obj):
            if name in RESULT_TYPES and not include_result_types:
                continue
            for method_name, method in inspect.getmembers(obj, callable):
                if method_name.startswith("_") and method_name != "__init__":
                    continue
                # `__module__` is None on slot descriptors and C-level members.
                if (getattr(method, "__module__", None) or "").startswith("allocator"):
                    seen.append((f"{name}.{method_name}", method))
        elif inspect.isfunction(obj):
            seen.append((name, obj))
    return seen


def _exported_functions():
    """Exported module-level functions only — the surface a caller drives."""
    return [
        (name, getattr(allocator, name))
        for name in allocator.__all__
        if inspect.isfunction(getattr(allocator, name))
    ]


def test_the_signature_scan_actually_reaches_the_api():
    """Guard the guard: if introspection silently collected nothing, the
    banned-parameter test below would pass vacuously forever."""
    collected = _public_callables()
    names = {qualname for qualname, _ in collected}
    assert len(collected) >= 40, f"signature scan collected only {len(collected)} callables"
    for expected in (
        "allocate",
        "live_track_record",
        "performance_multiplier",
        "risk_parity_weights",
        "apply_ladder",
        "resolve_regime",
        "LiveTrackRecord.live_sharpe",
        "AllocationPolicy.__init__",
        "ScalingPolicy.__init__",
    ):
        assert expected in names, f"{expected} missing from the scanned surface"


def test_the_signature_scan_would_catch_a_banned_parameter():
    """And prove the pattern bites, rather than being a regex that matches nothing."""
    def allocate_with_backtest_sharpe(records, backtest_sharpe=None):  # pragma: no cover
        return records

    hits = [
        parameter
        for parameter in inspect.signature(allocate_with_backtest_sharpe).parameters
        if BANNED_PARAMETER_PATTERN.search(parameter)
    ]
    assert hits == ["backtest_sharpe"]


def _banned_parameters(func):
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):  # pragma: no cover - builtins
        return []
    return [
        parameter
        for parameter in signature.parameters
        if parameter not in ("self", "cls") and BANNED_PARAMETER_PATTERN.search(parameter)
    ]


def test_no_exported_function_accepts_a_performance_statistic():
    """The core structural claim, with no exemptions: nothing a caller *calls*
    has a slot for a performance number."""
    offenders = [
        f"{name}({parameter}=...)"
        for name, func in _exported_functions()
        for parameter in _banned_parameters(func)
    ]
    assert offenders == [], (
        "these parameters would let a caller inject a performance statistic the allocator "
        f"cannot verify came from live fills: {offenders}. SPEC §11 requires scaling on live "
        "performance only; the allocator must compute its own statistics from "
        "LiveTrackRecord observations."
    )


def test_policy_constructors_expose_only_the_allowlisted_policy_constant():
    """Policy objects may hold pre-registered constants, but every Sharpe-valued
    one must be listed and justified — never quietly added."""
    found = {}
    for qualname, func in _public_callables():
        banned = _banned_parameters(func)
        if banned:
            found[qualname] = set(banned)
    assert found == POLICY_CONSTANT_ALLOWLIST, (
        f"the set of Sharpe-valued policy parameters changed: expected "
        f"{POLICY_CONSTANT_ALLOWLIST}, found {found}. A new entry needs the same "
        "per-pod-invariance proof that neutral_sharpe carries."
    )


def test_neutral_sharpe_cannot_encode_a_single_pods_performance():
    """The behavioural proof behind the one allowlisted parameter.

    ``neutral_sharpe`` shifts every pod's multiplier in the same direction by
    the same amount before clipping, so it can raise or lower the whole book's
    tilt but can never make pod A rank above pod B. A parameter that cannot
    reorder pods cannot smuggle in one pod's backtest performance.
    """
    pods = [
        track(deterministic_returns(120, 0.0010, 0.004), pod="pod-strong"),
        track(deterministic_returns(120, 0.0004, 0.004, phase=1.0), pod="pod-mid"),
        track(deterministic_returns(120, 0.0001, 0.004, phase=2.0), pod="pod-weak"),
    ]
    # Wide bounds so clipping never masks the ordering being tested.
    baseline_policy = allocator.ScalingPolicy(
        neutral_sharpe=0.0, min_multiplier=0.01, max_multiplier=100.0
    )
    baseline = [
        allocator.performance_multiplier(pod, baseline_policy).multiplier for pod in pods
    ]
    baseline_order = sorted(range(len(pods)), key=lambda i: baseline[i])

    for neutral in (-5.0, -1.0, 0.5, 2.0, 10.0):
        policy = allocator.ScalingPolicy(
            neutral_sharpe=neutral, min_multiplier=0.01, max_multiplier=100.0
        )
        multipliers = [allocator.performance_multiplier(pod, policy).multiplier for pod in pods]
        order = sorted(range(len(pods)), key=lambda i: multipliers[i])
        assert order == baseline_order, (
            f"neutral_sharpe={neutral} reordered the pods {baseline_order} -> {order}; "
            "it must shift the level, never the ranking"
        )


def test_allocate_accepts_no_result_object():
    """Result types are outputs. If one became an input, a caller could hand the
    allocator a fabricated PerformanceScale and choose its own weights."""
    signature = inspect.signature(allocator.allocate)
    annotations = " ".join(str(p.annotation) for p in signature.parameters.values())
    for result_type in sorted(RESULT_TYPES):
        assert result_type not in annotations, (
            f"allocate() accepts a {result_type}; result objects must not be inputs"
        )


def test_forged_performance_scale_cannot_reach_allocate():
    """Concretely: build a PerformanceScale claiming a 10x multiplier and confirm
    there is no parameter through which it could influence an allocation."""
    forged = allocator.PerformanceScale(
        pod_id="pod-a", multiplier=10.0, reason="forged", observations=999, live_sharpe=9.9
    )
    with pytest.raises(TypeError):
        allocator.allocate(
            [track(deterministic_returns(120, 0.0006, 0.004), pod="pod-a")],
            performance_scales=[forged],
        )


def test_the_only_performance_input_is_a_live_track_record():
    """``allocate`` takes records — and its signature mentions no other return data."""
    signature = inspect.signature(allocator.allocate)
    assert list(signature.parameters) == [
        "records",
        "policy",
        "regime_history",
        "current_regime",
        "last_rotation_on",
        "as_of",
    ], "allocate() grew a parameter; check it cannot carry performance data"


# --------------------------------------------------------------------------
# The carrier types cannot be forged
# --------------------------------------------------------------------------


def test_live_track_record_refuses_direct_construction():
    with pytest.raises(NotLiveEvidenceError, match="cannot be constructed directly"):
        LiveTrackRecord(object(), "pod", (), 252)


def test_live_scenario_set_refuses_direct_construction():
    with pytest.raises(NotLiveEvidenceError, match="cannot be constructed directly"):
        LiveScenarioSet(object(), ("pod",), (), np.zeros((1, 1)), 252)


@pytest.mark.parametrize("base", [LiveTrackRecord, LiveScenarioSet, LiveReturnObservation])
def test_carrier_types_cannot_be_subclassed(base):
    """A subclass could relax the invariants — e.g. override ``net_returns`` to
    serve an Arena equity curve while still passing every downstream check."""
    with pytest.raises(NotLiveEvidenceError, match="may not be subclassed"):
        type("Forged", (base,), {})


def test_live_track_record_is_immutable():
    record = track([0.01, -0.005, 0.002], pod="pod-a")
    with pytest.raises(AttributeError):
        record.pod_id = "pod-b"
    with pytest.raises(AttributeError):
        del record.observations


def test_scenario_matrix_is_not_writable():
    """The scenario panel must not be mutable through the view handed out."""
    scenarios = allocator.scenarios_from_live([track([0.01, -0.005, 0.002], pod="a")])
    with pytest.raises(ValueError):
        scenarios.matrix()[0, 0] = 99.0


# --------------------------------------------------------------------------
# Lookalikes are rejected at the boundary
# --------------------------------------------------------------------------


class BacktestLookalike:
    """Everything the real record has, sourced from an Arena run.

    This is the object a well-meaning future session would write to "just reuse
    the allocator for a backtest sanity check". It must be refused.
    """

    def __init__(self, pod_id, returns, periods_per_year=252):
        self.pod_id = pod_id
        self._returns = np.asarray(returns, dtype=float)
        self.periods_per_year = periods_per_year
        self.observations = tuple(
            LiveReturnObservation(_dt.date(2026, 1, 1) + _dt.timedelta(days=i), float(r), f"sim-{i}")
            for i, r in enumerate(returns)
        )

    def __len__(self):
        return self._returns.size

    def net_returns(self):
        return self._returns

    def known_timestamps(self):
        return tuple(o.known_ts for o in self.observations)

    def equity_curve(self):
        return np.cumprod(1.0 + self._returns)

    def live_sharpe(self):
        return 3.5  # the number a backtest would love to bring

    def current_drawdown(self):
        return 0.0

    def max_drawdown(self):
        return 0.0


def test_allocate_rejects_a_duck_typed_backtest_lookalike():
    fake = BacktestLookalike("pod-sim", deterministic_returns(120, 0.001, 0.005))
    with pytest.raises(NotLiveEvidenceError, match="accepts only LiveTrackRecord"):
        allocator.allocate([fake])


def test_scenarios_reject_a_duck_typed_backtest_lookalike():
    fake = BacktestLookalike("pod-sim", deterministic_returns(120, 0.001, 0.005))
    with pytest.raises(NotLiveEvidenceError, match="LiveTrackRecord"):
        allocator.scenarios_from_live([fake])


def test_performance_scaling_rejects_a_duck_typed_lookalike():
    fake = BacktestLookalike("pod-sim", deterministic_returns(120, 0.001, 0.005))
    with pytest.raises(allocator.PolicyError, match="LiveTrackRecord"):
        allocator.performance_multiplier(fake)


def test_mixing_one_lookalike_into_a_real_list_is_still_rejected():
    """The failure mode that matters: nine real pods and one smuggled in."""
    real = track(deterministic_returns(120, 0.0006, 0.004), pod="pod-real")
    fake = BacktestLookalike("pod-sim", deterministic_returns(120, 0.001, 0.005))
    with pytest.raises(NotLiveEvidenceError):
        allocator.allocate([real, fake])


# --------------------------------------------------------------------------
# Observations demand live provenance
# --------------------------------------------------------------------------


@pytest.mark.parametrize("bad_id", ["", "   ", None, 17])
def test_observation_requires_a_reconciliation_stamp(bad_id):
    with pytest.raises(NotLiveEvidenceError, match="reconciliation_id"):
        LiveReturnObservation(_dt.date(2026, 1, 1), 0.01, bad_id)


def test_observation_rejects_a_datetime_in_place_of_a_date():
    """known_ts is a daily mark. Accepting a datetime would silently admit two
    observations on the same trading day."""
    with pytest.raises(NotLiveEvidenceError, match="known_ts"):
        LiveReturnObservation(_dt.datetime(2026, 1, 1, 12, 0), 0.01, "recon-1")


@pytest.mark.parametrize("bad_return", [float("nan"), float("inf"), float("-inf")])
def test_observation_rejects_non_finite_returns(bad_return):
    with pytest.raises(NotLiveEvidenceError, match="finite"):
        LiveReturnObservation(_dt.date(2026, 1, 1), bad_return, "recon-1")


def test_observation_rejects_a_total_wipeout():
    with pytest.raises(NotLiveEvidenceError, match="wipes out"):
        LiveReturnObservation(_dt.date(2026, 1, 1), -1.0, "recon-1")


def test_factory_rejects_out_of_order_observations():
    """Sorting silently would make a late settlement indistinguishable from a
    double-counted day, and both inflate a Sharpe."""
    obs = observations([0.01, 0.02, 0.03])
    scrambled = [obs[0], obs[2], obs[1]]
    with pytest.raises(NotLiveEvidenceError, match="strictly increasing"):
        live_track_record("pod-a", scrambled)


def test_factory_rejects_duplicate_dates():
    obs = observations([0.01, 0.02])
    duplicate = [obs[0], LiveReturnObservation(obs[0].known_ts, 0.02, "recon-dup")]
    with pytest.raises(NotLiveEvidenceError, match="strictly increasing"):
        live_track_record("pod-a", duplicate)


def test_factory_rejects_raw_floats_as_observations():
    with pytest.raises(NotLiveEvidenceError, match="LiveReturnObservation"):
        live_track_record("pod-a", [0.01, 0.02, 0.03])


def test_factory_rejects_an_empty_track():
    with pytest.raises(NotLiveEvidenceError, match="at least one settled observation"):
        live_track_record("pod-a", [])


def test_sharpe_is_computed_not_stored():
    """The record holds observations, never a statistic — so there is no field
    a caller could have set to a backtest value."""
    record = track([0.01, -0.005, 0.002], pod="pod-a")
    assert set(LiveTrackRecord.__slots__) == {"pod_id", "observations", "periods_per_year"}
    assert callable(record.live_sharpe)
