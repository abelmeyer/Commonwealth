"""Shared shape for the standing loops that are not yet built (SPEC §16).

An honest skeleton declares its schedule and its dependencies on the other
loops and says so — it does not pretend to run. Calling ``.run()`` always
raises ``NotImplementedError`` naming what is missing; ``deploy.py`` still
registers the flow (with its real cron/interval) so the schedule exists in
Prefect even before the body does, matching CLAUDE.md's "no half-finished
implementations" by making the incompleteness explicit and machine-visible
rather than papering over it with a body that looks like it works.
``recorder_flow.py`` and ``qc_flow.py`` still use this. ``mentor_flow.py``
and ``allocator_flow.py`` have real bodies now and use :class:`LoopMeta`
instead, below.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LoopSkeleton:
    name: str
    spec_ref: str
    schedule: str  # cron expression or "every Ns" — see deploy.py for how it's applied
    depends_on: "tuple[str, ...]" = field(default_factory=tuple)
    not_implemented_reason: str = "not yet built"

    def run(self, *_args, **_kwargs):
        raise NotImplementedError(
            f"{self.name}: {self.not_implemented_reason} "
            f"(schedule={self.schedule!r}, depends_on={self.depends_on!r}, {self.spec_ref})"
        )


@dataclass(frozen=True)
class LoopMeta:
    """Schedule + dependency metadata for a loop that has graduated from a
    ``LoopSkeleton`` placeholder to real code (``flows/mentor_flow.py``,
    ``flows/allocator_flow.py``). Same four descriptive fields as
    ``LoopSkeleton`` minus the ``NotImplementedError`` body and
    ``not_implemented_reason`` — there is nothing dishonest left to declare.
    """

    name: str
    spec_ref: str
    schedule: str  # cron expression or "every Ns"
    depends_on: "tuple[str, ...]" = field(default_factory=tuple)
