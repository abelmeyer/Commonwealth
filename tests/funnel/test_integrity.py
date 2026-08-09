"""The data door: the two-timestamp rule checked in arithmetic, not in prose.

The first test here is the one that matters most and is easiest to omit:
**the planted-leak fixture must actually be leaky.** During this track's own
development the leak generator was invoked without its ``planted_leak`` flag,
so ``leaked_frames()`` returned perfectly clean data — and the acceptance test
that proves the funnel kills a lookahead defect would have passed for the
wrong reason if the kill had happened to come from somewhere else. A fixture
that quietly stops containing its defect turns a kill test into a
rubber stamp, and nothing else in the suite notices.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.recorder import schemas as S
from funnel.disposition import Destination, from_integrity
from funnel.integrity import check_frame, check_frames
from funnel.rehearsal import clean_frames, leaked_frames


# --- the fixtures are what they claim to be ---------------------------------


def test_the_planted_leak_fixture_actually_leaks():
    frames = leaked_frames()
    violations = sum(
        int((f[S.KNOWN_TS] < f[S.EVENT_TS]).sum()) for f in frames.values()
    )
    assert violations > 0, (
        "leaked_frames() produced no two-timestamp violation — the kill test "
        "that depends on it would pass for the wrong reason"
    )


def test_the_clean_fixture_is_clean():
    assert check_frames(clean_frames()).passed


# --- the check itself --------------------------------------------------------


def _frame(event_ts, known_ts) -> pd.DataFrame:
    return pd.DataFrame(
        {
            S.EVENT_TS: pd.to_datetime(event_ts, utc=True),
            S.KNOWN_TS: pd.to_datetime(known_ts, utc=True),
        }
    )


def test_known_before_event_is_a_violation():
    report = check_frame("book_l2", _frame(["2026-01-01T00:00:01Z"], ["2026-01-01T00:00:00Z"]))
    assert report.n_violations == 1
    assert report.first_violation_index == 0
    assert not report.passed


def test_known_equal_to_event_is_not_a_violation():
    """Zero latency is implausible, not illegal. The rule is known_ts >= event_ts."""
    ts = ["2026-01-01T00:00:00Z"]
    assert check_frame("book_l2", _frame(ts, ts)).passed


def test_a_missing_timestamp_is_disqualifying_and_counted_separately():
    report = check_frame(
        "book_l2",
        _frame(["2026-01-01T00:00:00Z", None], ["2026-01-01T00:00:01Z", "2026-01-01T00:00:02Z"]),
    )
    assert report.n_missing_timestamps == 1
    assert report.n_violations == 0  # not comparable, so not miscounted as one
    assert not report.passed


def test_a_frame_without_the_timestamp_columns_raises():
    """An unchecked frame is not a clean frame."""
    with pytest.raises(ValueError, match="two-timestamp rule cannot be checked"):
        check_frame("book_l2", pd.DataFrame({"price": [1.0]}))


def test_an_empty_frame_mapping_raises_rather_than_passing_vacuously():
    with pytest.raises(ValueError, match="pass vacuously"):
        check_frames({})


def test_one_dirty_channel_fails_the_whole_report():
    clean = _frame(["2026-01-01T00:00:00Z"], ["2026-01-01T00:00:01Z"])
    dirty = _frame(["2026-01-01T00:00:01Z"], ["2026-01-01T00:00:00Z"])
    report = check_frames({"book_l2": clean, "trades": dirty})
    assert not report.passed
    assert report.offending_channels == ("trades",)


# --- and what it means (SPEC §9) --------------------------------------------


def test_a_violation_maps_to_permanent_death():
    report = check_frames({"trades": _frame(["2026-01-01T00:00:01Z"], ["2026-01-01T00:00:00Z"])})
    disposition = from_integrity(report)
    assert disposition.destination is Destination.GRAVEYARD
    assert disposition.cause == "lookahead"
    assert disposition.pre_registered is True
    assert "never revived" in disposition.rule


def test_a_clean_report_maps_to_nothing():
    assert from_integrity(check_frames(clean_frames())) is None
