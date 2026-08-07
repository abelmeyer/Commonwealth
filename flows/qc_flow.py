"""QC loop (SPEC §16 loop 2) — honest skeleton, not wired.

The nightly QC audit's pure logic and Prefect wiring already exist and work
(``cornucopia.qc.flows.run_once`` / ``serve_flows``, D-042). This module is a
placeholder for registering that loop's schedule/dependency metadata inside
``flows/`` alongside the other four standing loops so ``deploy.py`` has one
place to see all five; it deliberately does not re-implement or re-wrap the
working QC flow — that would be pretending to have built something that is
already built elsewhere. Whoever consolidates the two Prefect entry points
(``run_qc.py`` and ``flows.deploy``) should replace ``.run()`` with a direct
call into ``cornucopia.qc.flows.run_once``, not new logic.
"""
from __future__ import annotations

from .skeleton import LoopSkeleton

QC_LOOP = LoopSkeleton(
    name="nightly-qc",
    spec_ref="SPEC §16 loop 2 (QC loop)",
    schedule="30 3 * * *",  # matches cornucopia.qc.config.QCConfig.nightly_cron
    depends_on=("recorder-health",),  # audits what the recorder wrote
    not_implemented_reason=(
        "not reimplemented here on purpose — real logic already lives at "
        "cornucopia.qc.flows.run_once; this skeleton is a metadata placeholder "
        "pending consolidation of the two Prefect entry points"
    ),
)


def qc_flow(*args, **kwargs):
    return QC_LOOP.run(*args, **kwargs)
