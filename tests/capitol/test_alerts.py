"""The alert board: does it say the true thing, and does it ever say a false calm?

The failure this file exists to prevent is a green board over a dead tape. Every
test here is about the difference between "checked and fine" and "could not
check", which the rest of the Capitol keeps apart everywhere else.
"""
from __future__ import annotations

import datetime as dt

import pytest

from capitol.export import alerts as A

NOW = dt.datetime(2026, 9, 12, 22, 0, tzinfo=dt.timezone.utc)


class Snap:
    """The shape `build` reads off a Snapshot: status, data, note."""

    def __init__(self, status="live", data=None, note=""):
        self.status = status
        self.data = data or {}
        self.note = note


def feed(state, expected=True, venue="kraken", symbol="BTC-USD", channel="trades"):
    return {"venue": venue, "symbol": symbol, "channel": channel,
            "state": state, "expected": expected}


def ids(result):
    return [a["id"] for a in result["alerts"]]


# --- the calm that must be earned -------------------------------------------

def test_everything_healthy_is_clear_and_says_so():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("live"), feed("live", symbol="ETH-USD")]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-12T21:00:00Z"})},
        NOW,
    )
    assert board["state"] == A.CLEAR
    assert board["alerts"] == []
    assert "Nothing needs you" in board["clear_sentence"]


def test_a_missing_input_is_never_reported_as_calm():
    """The whole point: an absent answer raises its own alert rather than
    passing silently, because a green board over a dead tape is the exact
    failure this page exists to prevent."""
    board = A.build({}, NOW)
    assert board["state"] == A.WARN
    assert ids(board) == ["qc.unreadable", "recorder.absent"]
    assert board["clear_sentence"] == ""


def test_an_unreadable_recorder_says_we_could_not_look_not_that_it_stopped():
    board = A.build(
        {"recorder": Snap(status="unavailable", note="no data/arctic/ store on this machine")},
        NOW,
    )
    alert = [a for a in board["alerts"] if a["id"] == "recorder.unreadable"][0]
    assert alert["severity"] == A.WARN, "ignorance is not an outage"
    assert "does NOT mean the recorder has stopped" in alert["means"]


# --- the recorder ------------------------------------------------------------

def test_every_expected_feed_silent_is_the_blocking_one():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("silent"), feed("never", symbol="ETH-USD")]})},
        NOW,
    )
    assert board["state"] == A.BLOCKING
    top = board["alerts"][0]
    assert top["id"] == "recorder.stopped"
    assert "cannot be bought back" in top["means"]
    assert top["where"] == "the droplet"
    assert "runbook" in top["do"]


def test_one_silent_feed_among_healthy_ones_is_still_blocking_and_names_it():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("live"), feed("silent", symbol="SOL-USD")]})},
        NOW,
    )
    alert = [a for a in board["alerts"] if a["id"] == "recorder.feed_silent"][0]
    assert alert["severity"] == A.BLOCKING
    assert any("SOL-USD" in line for line in alert["detail"])


def test_a_late_feed_is_a_warning_not_a_stop():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("late"), feed("live")]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-12T03:30:00Z"})},
        NOW,
    )
    assert board["state"] == A.WARN
    assert ids(board) == ["recorder.feed_late"]


def test_an_unexpected_feed_and_a_paused_channel_raise_nothing():
    """`off` is a decision (C25) and an observed-only feed is not promised."""
    board = A.build(
        {"recorder": Snap(data={"feeds": [
            feed("off", channel="book_l2"),
            feed("silent", expected=False, venue="kalshi", symbol="KXFED-A"),
            feed("final", venue="kalshi", channel="kalshi_resolutions"),
            feed("live"),
        ]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-12T21:00:00Z"})},
        NOW,
    )
    assert board["state"] == A.CLEAR


# --- the nightly audit -------------------------------------------------------

def test_a_failing_audit_blocks():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("live")]}),
         "cornucopia": Snap(data={"verdict": "FAIL", "as_of": "2026-09-12T21:00:00Z",
                                  "note": "6 feeds missing"})},
        NOW,
    )
    alert = [a for a in board["alerts"] if a["id"] == "qc.fail"][0]
    assert alert["severity"] == A.BLOCKING
    assert "never assumed apart" in alert["means"]


def test_an_audit_that_has_not_run_in_two_days_is_its_own_warning():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("live")]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-08T03:30:00Z"})},
        NOW,
    )
    alert = [a for a in board["alerts"] if a["id"] == "qc.stale"][0]
    assert "not run recently" in alert["means"]
    assert "114h old" in alert["title"]


def test_a_pass_from_last_night_raises_nothing():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("live")]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-12T03:30:00Z"})},
        NOW,
    )
    assert board["state"] == A.CLEAR


# --- the Warden --------------------------------------------------------------

def test_a_warden_sweep_that_could_not_judge_blocks_and_names_the_tribute():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("live")]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-12T03:30:00Z"})},
        NOW,
        warden_report={"failed": ["T-0004"], "revived": []},
    )
    alert = [a for a in board["alerts"] if a["id"] == "warden.failed"][0]
    assert alert["severity"] == A.BLOCKING
    assert "Nothing was revived" in alert["means"]
    assert alert["detail"] == ["T-0004"]


def test_a_clean_sweep_and_no_sweep_both_raise_nothing():
    base = {"recorder": Snap(data={"feeds": [feed("live")]}),
            "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-12T03:30:00Z"})}
    assert A.build(base, NOW, warden_report={"failed": [], "revived": []})["state"] == A.CLEAR
    assert A.build(base, NOW, warden_report=None)["state"] == A.CLEAR


# --- the board's own arithmetic ---------------------------------------------

def test_the_worst_thing_true_is_what_the_board_says_and_blocking_sorts_first():
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("late"), feed("silent", symbol="SOL-USD")]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": "2026-09-12T03:30:00Z"})},
        NOW,
    )
    assert board["state"] == A.BLOCKING
    assert board["counts"] == {A.BLOCKING: 1, A.WARN: 1}
    assert board["alerts"][0]["severity"] == A.BLOCKING


@pytest.mark.parametrize("bad", ["", "not-a-date", None])
def test_an_unparseable_timestamp_never_crashes_the_board(bad):
    board = A.build(
        {"recorder": Snap(data={"feeds": [feed("live")]}),
         "cornucopia": Snap(data={"verdict": "PASS", "as_of": bad})},
        NOW,
    )
    assert board["state"] in A.SEVERITIES


def test_every_alert_carries_a_machine_and_something_to_do():
    """A line that says something is wrong and not where to go gets ignored."""
    board = A.build({"recorder": Snap(data={"feeds": [feed("silent")]}),
                     "cornucopia": Snap(status="unavailable")}, NOW)
    assert board["alerts"]
    for alert in board["alerts"]:
        assert alert["where"].strip()
        assert len(alert["do"]) > 20
        assert len(alert["means"]) > 40
