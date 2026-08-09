"""The two loops still out of this track's scope (SPEC §16) remain honest
skeletons: real schedule + dependency metadata, no pretending to work.
Recorder-health and nightly-QC are Track AK's wiring, not this one's — see
``flows/recorder_flow.py``/``flows/qc_flow.py``. The Mentor and
Allocator/Report loops graduated to real code in this track; their schedule
and dependency-declaration tests live in ``test_mentor_flow.py`` and
``test_allocator_flow.py``.
"""
from __future__ import annotations

import pytest

from flows.qc_flow import QC_LOOP, qc_flow
from flows.recorder_flow import RECORDER_LOOP, recorder_flow

ALL_SKELETONS = (
    (RECORDER_LOOP, recorder_flow),
    (QC_LOOP, qc_flow),
)


@pytest.mark.parametrize("skeleton,fn", ALL_SKELETONS, ids=[s.name for s, _ in ALL_SKELETONS])
def test_skeleton_declares_a_schedule(skeleton, fn):
    assert skeleton.schedule  # non-empty cron expr or "every Ns"


@pytest.mark.parametrize("skeleton,fn", ALL_SKELETONS, ids=[s.name for s, _ in ALL_SKELETONS])
def test_skeleton_does_not_pretend_to_work(skeleton, fn):
    with pytest.raises(NotImplementedError):
        fn()


def test_qc_depends_on_recorder():
    assert "recorder-health" in QC_LOOP.depends_on


def test_recorder_is_the_base_loop_with_no_dependencies():
    assert RECORDER_LOOP.depends_on == ()


def test_recorder_skeleton_exposes_only_run():
    """Regression guard: the recorder skeleton must never grow a callable
    that starts/stops/restarts/reconfigures the recorder process (CLAUDE.md /
    flows/__init__.py invariant 1) — checked against the actual object, not
    prose, since the docstrings necessarily discuss the forbidden actions
    while forbidding them.
    """
    public_callables = [
        name for name in dir(RECORDER_LOOP)
        if not name.startswith("_") and callable(getattr(RECORDER_LOOP, name))
    ]
    assert public_callables == ["run"]
