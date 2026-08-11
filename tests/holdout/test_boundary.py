"""The locked holdout, as a boundary that raises (RULES §1; red-team H2).

These tests are written against the RULES text, not against the
implementation: each one quotes the clause it enforces, so a future reader
can check the code against the pre-registration without holding both in their
head at once.
"""
from __future__ import annotations

import pandas as pd
import pytest

from holdout import (
    D1_HISTORICAL_LOCKED_FRACTION,
    D2_HOLDOUT_END,
    D2_HOLDOUT_START,
    MANIFEST_KEY,
    HoldoutBoundary,
    HoldoutReachError,
    boundary_from_manifest,
    crystallize,
)

UTC = "UTC"
REGISTERED = pd.Timestamp("2026-08-12 04:55:00", tz=UTC)


def ts(value: str) -> pd.Timestamp:
    return pd.Timestamp(value, tz=UTC)


# --- D1: "all market data recorded after registration is that tribute's holdout"


def test_d1_forward_boundary_is_exactly_the_registration_instant():
    b = crystallize("D1", REGISTERED)
    assert b.forward_boundary == REGISTERED


def test_d1_allows_everything_up_to_the_boundary_and_refuses_one_nanosecond_past():
    """The boundary is inclusive of the registration instant and exclusive of
    anything after it. Tested at the nanosecond because 'the day of
    registration' is not what RULES §1 says — it says after the timestamp."""
    b = crystallize("D1", REGISTERED)
    assert b.allows(ts("2026-08-01"), REGISTERED)
    assert not b.allows(ts("2026-08-01"), REGISTERED + pd.Timedelta(nanoseconds=1))


def test_the_refusal_names_the_rule_and_the_offending_bound():
    """A refusal that does not say why trains people to route around it."""
    b = crystallize("D1", REGISTERED)
    with pytest.raises(HoldoutReachError) as exc:
        b.check(ts("2026-08-01"), ts("2026-09-01"))
    message = str(exc.value)
    assert "RULES §1" in message
    assert "2026-09-01" in message
    assert str(REGISTERED.date()) in message


# --- D1 historical clause: "the most recent 20% of that window"


def test_the_historical_clause_locks_exactly_the_most_recent_twenty_percent():
    """A five-year pre-recording window locks its final year — the fraction is
    fixed in code, not passed in, because a caller who could choose it could
    choose zero."""
    b = crystallize("D1", REGISTERED, historical_window=(ts("2020-01-01"), ts("2025-01-01")))
    (locked_start, locked_end), = [iv for iv in b.locked_intervals]
    span = ts("2025-01-01") - ts("2020-01-01")
    assert locked_end == ts("2025-01-01")
    assert locked_start == ts("2025-01-01") - span * D1_HISTORICAL_LOCKED_FRACTION
    assert b.allows(ts("2020-01-01"), locked_start - pd.Timedelta(nanoseconds=1))
    assert not b.allows(ts("2020-01-01"), locked_start)


def test_a_window_that_merely_clips_the_locked_tail_is_still_refused():
    """Overlap, not containment: reading one instant of the holdout is
    reading the holdout. Pre-registrations do not grade near-misses
    generously."""
    b = crystallize("D1", REGISTERED, historical_window=(ts("2020-01-01"), ts("2025-01-01")))
    locked_start = b.locked_intervals[0][0]
    assert not b.allows(locked_start - pd.Timedelta(days=30), locked_start)


def test_the_historical_clause_is_d1_only():
    with pytest.raises(ValueError, match="written for D1"):
        crystallize("D2", REGISTERED, historical_window=(ts("2020-01-01"), ts("2021-01-01")))


# --- D2: the FIXED window


def test_d2_locks_the_pre_registered_fixed_window_and_nothing_else():
    b = crystallize("D2", REGISTERED)
    assert b.locked_intervals == ((D2_HOLDOUT_START, D2_HOLDOUT_END),)
    assert b.forward_boundary is None  # D2's holdout is interior, not forward
    assert not b.allows(ts("2025-01-01"), ts("2025-02-01"))  # squarely inside
    assert b.allows(ts("2023-01-01"), ts("2023-02-01"))  # before it
    assert b.allows(ts("2026-07-01"), ts("2026-08-01"))  # after it


def test_d2_fixed_dates_match_the_rules_text():
    """If someone edits the constants, this fails and they must go argue with
    RULES.md — which is the point of pre-registration."""
    assert str(D2_HOLDOUT_START.date()) == "2024-07-01"
    assert str(D2_HOLDOUT_END.date()) == "2026-06-30"


# --- fail-closed behaviour


def test_a_boundary_that_locks_nothing_cannot_be_constructed():
    with pytest.raises(ValueError, match="must lock something"):
        HoldoutBoundary(district="D1", registered_at=REGISTERED)


def test_naive_timestamps_are_refused_on_both_sides():
    b = crystallize("D1", REGISTERED)
    with pytest.raises(ValueError, match="tz-aware"):
        b.check(pd.Timestamp("2026-08-01"), pd.Timestamp("2026-08-02"))
    with pytest.raises(ValueError, match="tz-aware"):
        crystallize("D1", pd.Timestamp("2026-08-12"))


def test_an_unknown_district_is_refused_rather_than_defaulted():
    with pytest.raises(ValueError, match="unknown district"):
        crystallize("D4", REGISTERED)


# --- the snapshot: "each tribute's manifest snapshots its exact holdout dates"


def test_snapshot_round_trips_exactly():
    b = crystallize("D1", REGISTERED, historical_window=(ts("2020-01-01"), ts("2025-01-01")))
    assert HoldoutBoundary.from_snapshot(b.to_snapshot()) == b


def test_a_manifest_without_a_snapshot_refuses_rather_than_inventing_one():
    """The failure mode this whole module exists to prevent: proceeding with a
    boundary nobody crystallized."""
    with pytest.raises(HoldoutReachError, match="never crystallized"):
        boundary_from_manifest({"id": "T-0002", "district": "D1"})


@pytest.mark.parametrize(
    "broken",
    [
        {},
        {"district": "D1"},
        {"registered_at": "2026-08-12T04:55:00+00:00"},
        {"district": "D1", "registered_at": ""},
        "not-a-mapping",
    ],
)
def test_an_unreadable_snapshot_refuses_rather_than_degrading(broken):
    with pytest.raises(HoldoutReachError):
        boundary_from_manifest({MANIFEST_KEY: broken})
