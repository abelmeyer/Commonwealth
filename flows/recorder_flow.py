"""Recorder loop (SPEC §16 loop 1) — honest skeleton, not wired.

Today the recorder (``run_recorder.py``) runs as its own long-lived
``systemd`` process outside Prefect entirely (D-053, D-076/D-077); this
module is a placeholder for the Prefect-visible half of that loop —
liveness/health reporting only. It intentionally has no method that starts,
stops, restarts, or reconfigures the recorder process: the data clock is not
a thing a daemon touches (CLAUDE.md hard invariant, ``flows/__init__.py``
point 1). Health checking against the ArcticDB store already exists as
``cornucopia.qc.flows.check_health`` — a real Warden-style wiring here would
call that, not reimplement it, and is left for whoever picks this skeleton up.
"""
from __future__ import annotations

from .skeleton import LoopSkeleton

RECORDER_LOOP = LoopSkeleton(
    name="recorder-health",
    spec_ref="SPEC §16 loop 1 (Recorder loop)",
    schedule="every 900s",  # matches cornucopia.qc.config.QCConfig.health_interval_seconds
    depends_on=(),  # the base loop; nothing else needs to be up first
    not_implemented_reason=(
        "recorder liveness is not yet exposed as a Prefect flow in this package; "
        "the underlying check already exists at cornucopia.qc.flows.check_health "
        "and should be wired here, not reimplemented — this skeleton must never "
        "gain a start/stop/restart/reconfigure method for the recorder process itself"
    ),
)


def recorder_flow(*args, **kwargs):
    return RECORDER_LOOP.run(*args, **kwargs)
