"""After Tracks T, AK and AV no standing loop is a skeleton any longer; this
module keeps the skeleton CONTRACT tested (schedule/dependency declaration,
loud NotImplementedError, registration-before-body) against a synthetic
skeleton, so the shape stays honest for any future loop that starts life here.
Wiring proofs live in ``test_qc_and_recorder_wiring.py`` (Track AK) and
``test_mentor_flow.py``/``test_allocator_flow.py`` (Track AV)."""
from __future__ import annotations

import pytest

from flows.allocator_flow import ALLOCATOR_LOOP
from flows.mentor_flow import MENTOR_LOOP
from flows.qc_flow import QC_LOOP, qc_flow
from flows.recorder_flow import RECORDER_LOOP, recorder_flow
from flows.skeleton import LoopSkeleton

ALL_LOOPS = (
    (RECORDER_LOOP, recorder_flow),
    (QC_LOOP, qc_flow),
    (MENTOR_LOOP, None),
    (ALLOCATOR_LOOP, None),
)

# No standing loop is a skeleton after Tracks T/AK/AV. The CONTRACT stays
# tested against a synthetic one, so any future loop that starts life here
# still cannot pretend to work.
_SYNTHETIC = LoopSkeleton(
    name="future-loop",
    spec_ref="SPEC §16",
    schedule="0 4 * * *",
    depends_on=("recorder-health",),
    not_implemented_reason="synthetic: exists only to pin the skeleton contract",
)

HONEST_SKELETONS = ((_SYNTHETIC, _SYNTHETIC.run),)


@pytest.mark.parametrize("loop,fn", ALL_LOOPS, ids=[s.name for s, _ in ALL_LOOPS])
def test_loop_declares_a_schedule(loop, fn):
    assert loop.schedule  # non-empty cron expr or "every Ns"


@pytest.mark.parametrize("skeleton,fn", HONEST_SKELETONS, ids=[s.name for s, _ in HONEST_SKELETONS])
def test_skeleton_does_not_pretend_to_work(skeleton, fn):
    with pytest.raises(NotImplementedError):
        fn()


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
