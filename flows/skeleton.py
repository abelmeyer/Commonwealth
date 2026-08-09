"""Shared shapes for the standing loops (SPEC §16).

Three kinds, one per stage of a loop's life. ``LoopSkeleton``: genuinely not
built — declares schedule and dependencies, ``.run()`` raises loudly, so
incompleteness is explicit and machine-visible rather than papered over.
``WiredLoop`` (Track AK): the real logic lives elsewhere and is delegated to —
``flows/qc_flow.py`` and ``flows/recorder_flow.py`` call straight through to
``cornucopia.qc.flows`` rather than reimplementing it. ``LoopMeta``
(Track AV): the loop has a real body of its own (``mentor_flow``,
``allocator_flow``). All three carry the same public shape
(``name``/``spec_ref``/``schedule``/``depends_on``) so ``deploy.py``
registers every kind uniformly.

Integrated by the C track from Tracks AK and AV, which developed
concurrently against the same charter files; this docstring describes the
union, which neither branch's text alone did.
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
