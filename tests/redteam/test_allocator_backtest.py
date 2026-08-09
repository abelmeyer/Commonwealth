"""Attack: slip a backtest observation into the allocator (SPEC §11: the
allocator scales with LIVE, never backtest, risk-adjusted performance).

Track AB's deliverable makes the wrong call unrepresentable. Three properties,
in increasing order of strength (per ``allocator/performance.py``):
  1. no public callable takes a performance statistic — you cannot pass a
     backtest Sharpe because you cannot pass ANY Sharpe;
  2. the return carriers are factory-only, non-subclassable, and checked by
     ``type(x) is LiveTrackRecord`` (identity, not isinstance) — a duck-typed
     wrapper around an Arena equity curve is rejected, not adapted;
  3. every observation carries an exchange reconciliation stamp.

What HELD (armor): properties 1 and 2 — the structural half. A Sharpe cannot
enter, and a look-alike record is rejected by identity.

What is a DOCUMENTED SOFT LIMIT (the module says so itself; see
docs/redteam-report.md): property 3 checks only that ``reconciliation_id`` is a
non-empty string — it cannot verify a reconciliation actually happened. A
fabricated stamp is accepted. The module is explicit that this "raises the cost
of the wrong call" rather than making it impossible; properties 1-2 are what
make it impossible.
"""
from __future__ import annotations

import datetime as dt
import inspect
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import allocator  # noqa: E402
from allocator.errors import NotLiveEvidenceError  # noqa: E402
from allocator.performance import (  # noqa: E402
    LiveReturnObservation,
    LiveTrackRecord,
    live_track_record,
    require_live_track_records,
)

_PERF_WORDS = ("sharpe", "return", "pnl", " pl", "information_ratio", "ir", "equity", "backtest")


# --------------------------------------------------------------------------- #
# HELD — property 1: no public signature accepts a performance statistic.      #
# --------------------------------------------------------------------------- #


def test_no_exported_allocator_function_accepts_a_performance_statistic():
    """The capital-sizing surface a caller drives is the exported *functions*
    (``allocate``, ``live_track_record``, ``scenarios_from_live``, …). None may
    take a parameter named for a performance number. Result-carrier *classes*
    (e.g. ``CounterfactualLine``, whose ``returns`` field is the counterfactual's
    own output series, not a sizing input) are excluded — they carry results,
    they do not accept them, which is the same scope the canonical
    ``tests/allocator/test_live_only_api.py`` guard uses.
    """
    offenders = []
    for name in getattr(allocator, "__all__", dir(allocator)):
        obj = getattr(allocator, name, None)
        if not inspect.isfunction(obj):
            continue
        for param in inspect.signature(obj).parameters:
            low = param.lower()
            if any(w.strip() == low or low.startswith(w.strip()) for w in _PERF_WORDS):
                offenders.append(f"{name}({param})")
    assert not offenders, f"an exported function accepts a raw performance statistic: {offenders}"


# --------------------------------------------------------------------------- #
# HELD — property 2: the carrier is factory-only, non-subclassable, identity.  #
# --------------------------------------------------------------------------- #


def test_live_track_record_cannot_be_constructed_directly():
    with pytest.raises(NotLiveEvidenceError):
        LiveTrackRecord(object(), "pod", (), 252)  # wrong/absent factory token


def test_live_track_record_cannot_be_subclassed():
    with pytest.raises(NotLiveEvidenceError):

        class SneakyBacktestRecord(LiveTrackRecord):  # noqa: N801
            pass


def test_a_duck_typed_backtest_record_is_rejected_by_identity():
    """The escape hatch an "adapter" would use: an object that quacks like a
    LiveTrackRecord (has ``pod_id``, ``live_sharpe`` computed from a backtest).
    The boundary check is ``type(x) is LiveTrackRecord`` — identity — so the
    look-alike is rejected, not adapted.
    """

    class ArenaEquityCurveAdapter:
        pod_id = "p"
        observations = ()
        periods_per_year = 252

        def live_sharpe(self):
            return 42.0  # a backtest Sharpe wearing a live coat

    with pytest.raises(NotLiveEvidenceError):
        require_live_track_records([ArenaEquityCurveAdapter()])


def test_scenarios_reject_a_non_live_record():
    from allocator.performance import scenarios_from_live

    class NotLive:
        pod_id = "p"

    with pytest.raises(NotLiveEvidenceError):
        scenarios_from_live([NotLive()])


def test_the_real_carrier_still_works():
    """Control: a genuine live track record builds and computes a Sharpe, so the
    rejections above are the identity guard biting, not a broken import.
    """
    obs = [
        LiveReturnObservation(dt.date(2026, 8, d), 0.01 * (d % 3 - 1), f"recon-{d}")
        for d in range(1, 8)
    ]
    rec = live_track_record("victor-1", obs)
    assert type(rec) is LiveTrackRecord
    assert isinstance(rec.live_sharpe(), float)


# --------------------------------------------------------------------------- #
# DOCUMENTED SOFT LIMIT — property 3: the reconciliation stamp is unverified.  #
# This PASSES: it pins the current, self-documented behaviour. The report      #
# names it so property 3 is never mistaken for a structural guarantee.         #
# --------------------------------------------------------------------------- #


def test_a_fabricated_reconciliation_id_is_accepted():
    """A backtest has no exchange to reconcile against, so a live observation of
    a backtest return would have to invent a reconciliation id. Any non-empty
    string is accepted — the code cannot tell a real stamp from a fabricated
    one. Producing one is fraud, not an API mistake (the module's own words),
    but it is not blocked here.
    """
    obs = LiveReturnObservation(dt.date(2026, 8, 1), 0.05, "fabricated-not-a-real-reconciliation")
    assert obs.reconciliation_id == "fabricated-not-a-real-reconciliation"
    # And such an observation flows into a track record without objection.
    rec = live_track_record(
        "p",
        [LiveReturnObservation(dt.date(2026, 8, d), 0.01, f"fake-{d}") for d in range(1, 5)],
    )
    assert len(rec) == 4
