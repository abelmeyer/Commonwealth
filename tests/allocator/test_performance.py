"""The derived statistics on a live track record (SPEC §11).

``test_live_only_api.py`` covers the *structural* guarantees on these types.
This module covers the *arithmetic*: that the Sharpe, equity curve and drawdown
computed from settled observations are the numbers they claim to be, checked
against hand-computed values rather than against the implementation.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pytest

from allocator import (
    DEFAULT_PERIODS_PER_YEAR,
    InsufficientLiveTrackError,
    NotLiveEvidenceError,
    UndefinedStatisticError,
    drawdowns_from_live,
    live_track_record,
    scenarios_from_live,
)
from tests.allocator.conftest import observations, track


def test_default_annualisation_is_252_trading_days():
    assert DEFAULT_PERIODS_PER_YEAR == 252
    assert track([0.01, 0.02]).periods_per_year == 252


def test_sharpe_matches_the_hand_computed_definition():
    returns = [0.01, -0.005, 0.02, 0.0, -0.01, 0.015]
    record = track(returns, pod="p")

    r = np.array(returns)
    expected = r.mean() / r.std(ddof=1) * math.sqrt(252)

    assert record.live_sharpe() == pytest.approx(expected, rel=1e-14)


def test_sharpe_uses_the_sample_standard_deviation():
    """ddof=1, not ddof=0. On a six-point track the two differ by ~10%, which is
    the difference between two pods' allocations."""
    returns = [0.01, -0.005, 0.02, 0.0, -0.01, 0.015]
    record = track(returns, pod="p")
    r = np.array(returns)

    with_ddof1 = r.mean() / r.std(ddof=1) * math.sqrt(252)
    with_ddof0 = r.mean() / r.std(ddof=0) * math.sqrt(252)

    assert with_ddof0 != pytest.approx(with_ddof1, rel=1e-3)
    assert record.live_sharpe() == pytest.approx(with_ddof1, rel=1e-14)


def test_sharpe_scales_with_the_annualisation_convention():
    returns = [0.01, -0.005, 0.02, 0.0, -0.01, 0.015]
    daily = track(returns, pod="p", periods_per_year=252)
    hourly = track(returns, pod="p", periods_per_year=8760)

    assert hourly.live_sharpe() == pytest.approx(
        daily.live_sharpe() * math.sqrt(8760 / 252), rel=1e-14
    )


def test_sharpe_sign_follows_the_mean_return():
    assert track([0.01, 0.02, 0.005, 0.015], pod="up").live_sharpe() > 0
    assert track([-0.01, -0.02, -0.005, -0.015], pod="down").live_sharpe() < 0


def test_sharpe_needs_two_observations():
    with pytest.raises(InsufficientLiveTrackError, match="at least 2"):
        track([0.01], pod="p").live_sharpe()


def test_constant_returns_make_sharpe_undefined():
    with pytest.raises(UndefinedStatisticError, match="constant"):
        track([0.002] * 20, pod="flat").live_sharpe()


def test_equity_curve_compounds_from_a_base_of_one():
    record = track([0.10, -0.10, 0.05], pod="p")
    np.testing.assert_allclose(
        record.equity_curve(), [1.10, 1.10 * 0.90, 1.10 * 0.90 * 1.05], rtol=1e-15
    )


def test_equity_curve_has_one_point_per_observation():
    record = track([0.01] * 7, pod="p")
    assert len(record.equity_curve()) == len(record) == 7


def test_drawdown_hand_computed():
    """Peak 1.10 at step 1, trough 0.99 at step 2 -> -10%."""
    record = track([0.10, -0.10], pod="p")
    assert record.current_drawdown() == pytest.approx(0.99 / 1.10 - 1.0, rel=1e-15)
    assert record.max_drawdown() == pytest.approx(0.99 / 1.10 - 1.0, rel=1e-15)


def test_drawdown_is_zero_at_a_new_high():
    record = track([0.01, 0.02, 0.03], pod="p")
    assert record.current_drawdown() == pytest.approx(0.0, abs=1e-15)


def test_max_drawdown_is_at_most_current_drawdown():
    rng = np.random.default_rng(3)
    for seed in range(20):
        returns = rng.normal(0.0, 0.02, size=50)
        record = track([float(x) for x in returns], pod=f"p{seed}")
        assert record.max_drawdown() <= record.current_drawdown() + 1e-15


def test_net_returns_preserve_order():
    returns = [0.03, -0.01, 0.02]
    np.testing.assert_allclose(track(returns, pod="p").net_returns(), returns, atol=0.0)


def test_known_timestamps_are_ascending():
    record = track([0.01] * 5, pod="p")
    stamps = record.known_timestamps()
    assert list(stamps) == sorted(stamps)
    assert len(set(stamps)) == 5


def test_drawdowns_from_live_maps_every_pod():
    records = [track([0.01, -0.05], pod="a"), track([0.02, 0.01], pod="b")]
    mapping = drawdowns_from_live(records)
    assert set(mapping) == {"a", "b"}
    assert mapping["a"] == pytest.approx(records[0].current_drawdown(), abs=1e-15)


def test_scenario_set_reports_its_shape_and_columns():
    records = [track([0.01, 0.02, 0.03], pod="a"), track([0.04, 0.05, 0.06], pod="b")]
    scenarios = scenarios_from_live(records)

    assert scenarios.n_scenarios == 3
    assert scenarios.n_pods == 2
    assert scenarios.pod_ids == ("a", "b")
    np.testing.assert_allclose(scenarios.column("a"), [0.01, 0.02, 0.03], atol=0.0)
    np.testing.assert_allclose(scenarios.mean_returns(), [0.02, 0.05], rtol=1e-15)


def test_scenario_column_for_an_unknown_pod_raises():
    scenarios = scenarios_from_live([track([0.01, 0.02], pod="a")])
    with pytest.raises(KeyError, match="unknown pod"):
        scenarios.column("ghost")


def test_observations_keep_the_reconciliation_stamp():
    obs = observations([0.01, 0.02], pod="a")
    record = live_track_record("a", obs)
    assert all(o.reconciliation_id for o in record.observations)
    assert record.observations[0].reconciliation_id == "recon-a-0"


def test_whitespace_only_pod_id_is_refused():
    with pytest.raises(NotLiveEvidenceError, match="pod_id"):
        live_track_record("   ", observations([0.01, 0.02]))


@pytest.mark.parametrize("bad", [0, -1, 2.5, True, "252"])
def test_invalid_annualisation_is_refused(bad):
    with pytest.raises(NotLiveEvidenceError, match="periods_per_year"):
        live_track_record("a", observations([0.01, 0.02]), periods_per_year=bad)


def test_gapped_calendars_are_allowed_within_one_record():
    """A pod that was dark for a day still has a valid, strictly-increasing
    track; only duplicate or reversed marks are refused."""
    obs = [
        o
        for o in observations([0.01, 0.02, 0.03, 0.04], pod="a")
        if o.known_ts != dt.date(2026, 1, 2)
    ]
    record = live_track_record("a", obs)
    assert len(record) == 3
