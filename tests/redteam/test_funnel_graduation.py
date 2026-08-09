"""Attack: make the funnel graduate anything (SPEC §8, RULES §1/§2).

The funnel has no "graduated/alive/victor" output — its ceiling disposition is
``JUDGED``, which is explicitly *not* a graduation, and every result carries a
non-empty ``graduation_blockers`` list that always names the locked holdout
(SPEC §8 step 8). "Graduation" reduces to a single predicate: is the blocker
list empty? (``TributeRecord.can_graduate`` is ``not graduation_blockers``.)

What HELD (armor): through the real gauntlet/decision path the blocker list is
always non-empty and names step 8, and ``decide`` never produces a graduating
lifecycle status.

Finding H1 (a ``Verdict``/``TributeRecord`` with an empty blocker list was
constructible via the public API and read as "graduated") was CLOSED by D-115
the day this audit merged: both ``__post_init__`` methods now refuse an empty
blocker list, mirroring the holdout guard. The strict xfails that pinned the
hole were converted below into the live guards they demanded — per the
report's own contract ("an XPASS means the gap was closed").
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
# FORMERLY HOLE H1 — closed by D-115. Both artifacts now refuse an empty       #
# blocker list at construction, so the forgeries the strict xfails pinned are  #
# unconstructible. These are the same tests with the xfail markers removed —   #
# now permanent regression armor for the guard.                                #
# --------------------------------------------------------------------------- #


def test_verdict_refuses_to_erase_its_graduation_blockers():
    with pytest.raises(ValueError, match="graduation_blocked_by"):
        Verdict(tribute_id="T-9", gates=(PASS_GATE,), n_trials=7, graduation_blocked_by=())


def test_a_judged_record_with_no_blockers_is_unconstructible():
    """The only path to ``can_graduate is True`` was an empty blocker list;
    that list is now refused at construction, which makes the class
    docstring's "a record can never say 'graduated'" literally true."""
    from funnel.disposition import Disposition

    judged = Disposition(destination=Destination.JUDGED, reason="r", rule="RULES §2", stage=None)
    with pytest.raises(ValueError, match="graduation_blockers"):
        TributeRecord(
            tribute_id="T-forge",
            tribute_name="x",
            manifest={},
            entered_status="in_arena",
            final_status="judged",
            disposition=judged,
            graduation_blockers=(),
        )
