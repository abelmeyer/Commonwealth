"""Nightly QC + recorder health — the offline half of gap detection (SPEC §5).

``cornucopia/recorder/gap.py`` watches feeds in real time while the recorder
runs; this package audits what actually landed in ArcticDB after the fact:
gap report, pandera schema validation, row counts vs. the versioned universe
expectations. Prefect wraps it (SPEC §16 loops 1 and 2); the logic itself is
pure and clock-injected so it tests without prefect, arcticdb, or a network.

Each nightly pass emits the SAME report twice — ``data/qc/YYYY-MM-DD.md`` for
humans and ``data/qc/YYYY-MM-DD.json`` for machines — from one in-memory
``QCReport``. Machines read the JSON; nothing should ever parse the Markdown.
"""
from __future__ import annotations

from .config import QCConfig
from .report import (
    QC_JSON_SCHEMA_VERSION,
    FeedQC,
    Gap,
    QCReport,
    expected_d1_feeds,
    find_gaps,
    qc_report,
    recorder_health,
    write_report_pair,
)

__all__ = [
    "QCConfig",
    "QC_JSON_SCHEMA_VERSION",
    "FeedQC",
    "Gap",
    "QCReport",
    "expected_d1_feeds",
    "find_gaps",
    "qc_report",
    "recorder_health",
    "write_report_pair",
]
