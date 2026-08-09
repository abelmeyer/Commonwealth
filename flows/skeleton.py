"""Shared shapes for the standing loops (SPEC §16): ``LoopSkeleton`` for the
two genuinely not-yet-built loops, ``WiredLoop`` for loops whose real logic
already lives elsewhere and is only delegated to here.

An honest skeleton declares its schedule and its dependencies on the other
loops and says so — it does not pretend to run. Calling ``.run()`` always
raises ``NotImplementedError`` naming what is missing; ``deploy.py`` still
registers the flow (with its real cron/interval) so the schedule exists in
Prefect even before the body does, matching CLAUDE.md's "no half-finished
implementations" by making the incompleteness explicit and machine-visible
rather than papering over it with a body that looks like it works.

A wired loop carries the same public shape (``name``/``spec_ref``/
``schedule``/``depends_on``/``run``) so ``deploy.py`` can register both kinds
uniformly, but ``.run()`` delegates to an injected implementation instead of
raising — see ``flows/qc_flow.py`` and ``flows/recorder_flow.py``, which wire
straight through to ``cornucopia.qc.flows`` rather than reimplementing it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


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
class WiredLoop:
    """A standing loop whose real implementation lives outside this package.
    ``_impl`` is called with whatever args/kwargs ``.run()`` receives — never
    wrapped, never swallowed, so a failure inside it propagates unchanged to
    the caller (Prefect in production; a test directly).
    """

    name: str
    spec_ref: str
    schedule: str
    _impl: Callable[..., Any]
    depends_on: "tuple[str, ...]" = field(default_factory=tuple)

    def run(self, *args, **kwargs):
        return self._impl(*args, **kwargs)
