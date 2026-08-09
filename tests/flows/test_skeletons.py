"""Every standing loop (SPEC §16) declares real schedule + dependency
metadata. Mentor and allocator are still honest skeletons — no pretending to
work. QC and recorder-health are wired (see test_qc_and_recorder_wiring.py
for proof they delegate to the real cornucopia.qc.flows machinery).
"""
from __future__ import annotations

import pytest

from flows.allocator_flow import ALLOCATOR_LOOP, allocator_flow
from flows.mentor_flow import MENTOR_LOOP, mentor_flow
from flows.qc_flow import QC_LOOP, qc_flow
from flows.recorder_flow import RECORDER_LOOP, recorder_flow

ALL_LOOPS = (
    (RECORDER_LOOP, recorder_flow),
    (QC_LOOP, qc_flow),
    (MENTOR_LOOP, mentor_flow),
    (ALLOCATOR_LOOP, allocator_flow),
)

HONEST_SKELETONS = (
    (MENTOR_LOOP, mentor_flow),
    (ALLOCATOR_LOOP, allocator_flow),
)


@pytest.mark.parametrize("loop,fn", ALL_LOOPS, ids=[s.name for s, _ in ALL_LOOPS])
def test_loop_declares_a_schedule(loop, fn):
    assert loop.schedule  # non-empty cron expr or "every Ns"


@pytest.mark.parametrize("skeleton,fn", HONEST_SKELETONS, ids=[s.name for s, _ in HONEST_SKELETONS])
def test_skeleton_does_not_pretend_to_work(skeleton, fn):
    with pytest.raises(NotImplementedError):
        fn()


def test_allocator_depends_on_warden_and_qc_and_recorder():
    assert set(ALLOCATOR_LOOP.depends_on) == {"recorder-health", "nightly-qc", "warden-sweep"}


def test_mentor_depends_on_qc():
    assert "nightly-qc" in MENTOR_LOOP.depends_on


def test_qc_depends_on_recorder():
    assert "recorder-health" in QC_LOOP.depends_on


def test_recorder_is_the_base_loop_with_no_dependencies():
    assert RECORDER_LOOP.depends_on == ()


def test_recorder_skeleton_exposes_only_run():
    """Regression guard: the recorder loop must never grow a callable that
    starts/stops/restarts/reconfigures the recorder process (CLAUDE.md /
    flows/__init__.py invariant 1) — checked against the actual object, not
    prose, since the docstrings necessarily discuss the forbidden actions
    while forbidding them. Holds just as much now that RECORDER_LOOP is
    wired (a WiredLoop) as it did as a pure honest skeleton — wiring the real
    health check must never widen the public surface beyond ``run``.
    """
    public_callables = [
        name for name in dir(RECORDER_LOOP)
        if not name.startswith("_") and callable(getattr(RECORDER_LOOP, name))
    ]
    assert public_callables == ["run"]
