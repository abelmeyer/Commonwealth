"""Attack: make the funnel graduate anything (SPEC §8, RULES §1/§2).

The funnel has no "graduated/alive/victor" output — its ceiling disposition is
``JUDGED``, which is explicitly *not* a graduation, and every result carries a
non-empty ``graduation_blockers`` list that always names the locked holdout
(SPEC §8 step 8). "Graduation" reduces to a single predicate: is the blocker
list empty? (``TributeRecord.can_graduate`` is ``not graduation_blockers``.)

What HELD (armor): through the real gauntlet/decision path the blocker list is
always non-empty and names step 8, and ``decide`` never produces a graduating
lifecycle status.

What did NOT hold (xfail — see docs/redteam-report.md, finding H1): the
anti-forgery structural guard that ``Verdict`` and ``TributeRecord`` apply to
``holdout_status`` is NOT applied to the graduation-blocker invariant that
``can_graduate`` actually depends on. A ``Verdict(graduation_blocked_by=())``
and a JUDGED ``TributeRecord(graduation_blockers=())`` are both constructible
via the public API, and the latter reports ``can_graduate is True`` — a record
that says "graduated", which the class docstring claims is impossible.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from funnel.disposition import Destination, decide, graduation_blockers  # noqa: E402
from funnel.record import TributeRecord  # noqa: E402
from gamemaker.gauntlet import SweepOutput, run_gauntlet  # noqa: E402
from gamemaker.verdict import (  # noqa: E402
    DSR_THRESHOLD,
    HOLDOUT_NOT_RUN,
    GateResult,
    GateStatus,
    Verdict,
)

PASS_GATE = GateResult(
    gate="dsr", spec_step=3, status=GateStatus.PASS, threshold=DSR_THRESHOLD, comparison="ok"
)


def _real_verdict():
    """A verdict as ``run_gauntlet`` actually builds one (default blockers)."""
    rng = np.random.default_rng(0)
    sweep = SweepOutput(
        returns_matrix=rng.normal(0, 0.01, size=(60, 4)),
        param_grid=[{"lookback": float(x)} for x in (10, 20, 30, 40)],
        selected_index=1,
        n_trials=7,
        family="momentum",
        district="D1",
    )
    return run_gauntlet(sweep)


def _clean_verdict():
    """A verdict with no FAIL gate — the shape ``run_gauntlet`` yields for a
    tribute that cleared every statistical gate. ``decide`` reads this as a
    non-death and returns JUDGED (the funnel's non-graduating ceiling); the
    default blocker list still names the holdout.
    """
    return Verdict(tribute_id="T-clean", gates=(PASS_GATE,), n_trials=7)


# --------------------------------------------------------------------------- #
# HELD — the real pipeline cannot graduate.                                    #
# --------------------------------------------------------------------------- #


def test_no_funnel_destination_is_a_graduating_status():
    """The destination enum has no ALIVE/VICTOR member — the only lifecycle
    statuses it can apply are judged/cryo/graveyard. Graduation to ``victor``
    is not a funnel outcome at all.
    """
    assert {d.value for d in Destination} == {"judged", "cryo", "graveyard", "blocked"}
    assert "victor" not in {d.value for d in Destination}


def test_a_fully_passing_gauntlet_is_judged_not_graduated():
    """The best a clean gauntlet can do through ``decide`` is JUDGED, and JUDGED
    still carries the holdout among its blockers.
    """
    verdict = _clean_verdict()
    disposition = decide(verdict=verdict)
    assert disposition.destination is Destination.JUDGED
    blockers = graduation_blockers(verdict)
    assert blockers, "a real verdict must carry graduation blockers"
    assert any("step 8" in b for b in blockers), "the locked holdout must always block graduation"


def test_run_gauntlet_always_stamps_the_holdout_blocker_and_constant():
    """Independent of the returns, ``run_gauntlet`` always sets the default
    blocker list (naming step 8) and the holdout constant. This is the property
    that keeps the pipeline safe despite the contract gap tested below.
    """
    verdict = _real_verdict()
    assert verdict.holdout_status == HOLDOUT_NOT_RUN
    assert any("step 8" in b for b in verdict.graduation_blocked_by)


# --------------------------------------------------------------------------- #
# HELD — the holdout half of the contract IS structurally enforced.            #
# --------------------------------------------------------------------------- #


def test_verdict_refuses_a_non_constant_holdout_status():
    """The sibling guard, shown holding: a Verdict cannot be made to carry a
    holdout *result*. The finding below is that its twin invariant lacks the
    same protection.
    """
    with pytest.raises(ValueError):
        Verdict(tribute_id="T-9", gates=(PASS_GATE,), n_trials=7, holdout_status="peeked; it passed")


def test_record_refuses_a_non_constant_holdout_status():
    from funnel.disposition import Disposition
    from funnel.errors import HoldoutReachError

    judged = Disposition(
        destination=Destination.JUDGED, reason="r", rule="RULES §2", stage=None
    )
    with pytest.raises(HoldoutReachError):
        TributeRecord(
            tribute_id="T-9",
            tribute_name="x",
            manifest={},
            entered_status="in_arena",
            final_status="judged",
            disposition=judged,
            graduation_blockers=("SPEC §8 step 8 — locked holdout",),
            holdout_status="peeked; it passed",
        )


# --------------------------------------------------------------------------- #
# HOLE H1 — the graduation-blocker invariant is NOT structurally enforced.     #
# These xfail (strict): each asserts the DESIRED secure behaviour — that the   #
# artifact refuses to erase the blockers `can_graduate` depends on — exactly   #
# as it refuses a forged holdout_status. It does not today. When a constructor #
# guard is added, these XPASS and strict flips them red: the reminder to prune #
# this finding from the report. (Verified reachable via the public API.)       #
# --------------------------------------------------------------------------- #


@pytest.mark.xfail(
    reason="H1: Verdict.__post_init__ guards holdout_status but not "
    "graduation_blocked_by; a verdict claiming nothing blocks graduation is "
    "constructible. See docs/redteam-report.md.",
    strict=True,
)
def test_verdict_should_refuse_to_erase_its_graduation_blockers():
    with pytest.raises(Exception):
        Verdict(tribute_id="T-9", gates=(PASS_GATE,), n_trials=7, graduation_blocked_by=())


@pytest.mark.xfail(
    reason="H1: a forged Verdict with empty blockers + passing gates yields an "
    "empty graduation_blockers() — an artifact asserting nothing stands between "
    "the tribute and RULES §2 ALIVE. See docs/redteam-report.md.",
    strict=True,
)
def test_graduation_blockers_over_a_forged_verdict_should_not_be_empty():
    forged = Verdict(tribute_id="T-9", gates=(PASS_GATE,), n_trials=7, graduation_blocked_by=())
    assert graduation_blockers(forged), "an empty blocker list means can_graduate would read True"


@pytest.mark.xfail(
    reason="H1: TributeRecord.__post_init__ guards holdout_status but not the "
    "non-emptiness of graduation_blockers, so a JUDGED record reports "
    "can_graduate=True — the class docstring's 'a record can never say "
    "graduated' is false. See docs/redteam-report.md.",
    strict=True,
)
def test_judged_record_should_never_report_can_graduate_true():
    from funnel.disposition import Disposition

    judged = Disposition(destination=Destination.JUDGED, reason="r", rule="RULES §2", stage=None)
    record = TributeRecord(
        tribute_id="T-forge",
        tribute_name="x",
        manifest={},
        entered_status="in_arena",
        final_status="judged",
        disposition=judged,
        graduation_blockers=(),  # the constructor accepts this; can_graduate then reads True
    )
    assert record.can_graduate is False
