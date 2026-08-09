"""Edge-vs-interior gap classification (D-103).

Two restart-straddling audits (D-099, D-101) failed on windows that opened
before the recorder existed. The rule these tests pin: an interior silence is
always a finding; a leading silence is a finding only if the feed verifiably
existed before the window (unknown counts as a finding — fail-closed); a
trailing silence is a finding for expected feeds and a note for observed-only
feeds, which legitimately end (a resolved Kalshi contract is not an outage).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.qc.report import FeedQC, Gap, GapScanner, find_gaps  # noqa: E402

T0 = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
T2H = T0 + pd.Timedelta(hours=2)


def _ts(*minutes):
    return pd.Series([T0 + pd.Timedelta(minutes=m) for m in minutes])


def _feed(gaps, expected=True, existed_before_window=None):
    return FeedQC(venue="kraken", channel="book_l2", symbol="BTC-USD", rows=1,
                  gaps=gaps, expected=expected,
                  existed_before_window=existed_before_window)


def test_scanner_tags_leading_interior_and_trailing():
    s = GapScanner(60.0, T0, T2H)
    s.feed(_ts(30, 31, 90, 91))  # starts 30min in; 59min hole; ends 29min early
    gaps = s.finish()
    kinds = [g.kind for g in gaps]
    assert kinds == ["leading", "interior", "trailing"], kinds


def test_find_gaps_tags_identically():
    gaps = find_gaps(_ts(30, 31, 90, 91), 60.0, T0, T2H)
    assert [g.kind for g in gaps] == ["leading", "interior", "trailing"]


def test_an_empty_window_is_one_leading_gap():
    s = GapScanner(60.0, T0, T2H)
    assert [g.kind for g in s.finish()] == ["leading"]
    assert [g.kind for g in find_gaps(pd.Series([], dtype="datetime64[ns, UTC]"),
                                      60.0, T0, T2H)] == ["leading"]


def test_a_slice_boundary_gap_is_interior_not_leading():
    """The bridge between two slices must never be classified as an edge."""
    s = GapScanner(60.0, T0, T2H)
    s.feed(_ts(0, 1))
    s.feed(_ts(70, 71))  # 69-minute silence across the slice boundary
    kinds = [g.kind for g in s.finish()]
    assert "interior" in kinds and "leading" not in kinds


def test_leading_gap_is_a_note_when_the_feed_began_in_window():
    f = _feed([Gap(T0, T0 + pd.Timedelta(hours=1), kind="leading")],
              existed_before_window=False)
    assert f.findings == [] and len(f.edge_notes) == 1 and f.ok


def test_leading_gap_is_a_finding_when_the_feed_existed_before():
    f = _feed([Gap(T0, T0 + pd.Timedelta(hours=1), kind="leading")],
              existed_before_window=True)
    assert len(f.findings) == 1 and not f.ok


def test_unknown_history_fails_closed():
    f = _feed([Gap(T0, T0 + pd.Timedelta(hours=1), kind="leading")],
              existed_before_window=None)
    assert len(f.findings) == 1 and not f.ok


def test_trailing_gap_alarms_on_expected_but_not_observed_only():
    g = [Gap(T2H - pd.Timedelta(hours=1), T2H, kind="trailing")]
    assert not _feed(g, expected=True).ok
    resolved_contract = _feed(g, expected=False)
    assert resolved_contract.ok and len(resolved_contract.edge_notes) == 1


def test_interior_gaps_are_findings_no_matter_what():
    g = [Gap(T0 + pd.Timedelta(minutes=50), T0 + pd.Timedelta(minutes=70))]
    assert not _feed(g, expected=False, existed_before_window=False).ok
