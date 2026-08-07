"""Shared shape for the four not-yet-built standing loops (SPEC §16).

An honest skeleton declares its schedule and its dependencies on the other
loops and says so — it does not pretend to run. Calling ``.run()`` always
raises ``NotImplementedError`` naming what is missing; ``deploy.py`` still
registers the flow (with its real cron/interval) so the schedule exists in
Prefect even before the body does, matching CLAUDE.md's "no half-finished
implementations" by making the incompleteness explicit and machine-visible
rather than papering over it with a body that looks like it works.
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
