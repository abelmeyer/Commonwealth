"""The Capitol snapshot exporter — the repo made into JSON the site can read.

Run it with ``python -m capitol.export``. It needs no credentials, no network
and no optional dependency: that is the machine it will actually run on today,
so it is the tested default path rather than a degraded mode.

What comes out is the ten provenance-stamped files of ``capitol/CONTRACT.md``
in ``data/capitol/``. Most carry real content from committed artifacts on a
bare checkout (tributes, calibration, fill-sim, safeguards, spend, plus the
derived map and index); the rest say plainly that they could not be read and
what would change that.

The one rule everything else serves — CONTRACT rule 3: **live, empty and
unavailable are three different states and are never collapsed.**
"""
from __future__ import annotations

from capitol.export.envelope import (
    STATUS_EMPTY,
    STATUS_LIVE,
    STATUS_UNAVAILABLE,
    Snapshot,
    SnapshotContractError,
)
from capitol.export.runner import (
    DEFAULT_OUT_DIR,
    EXPORTER_VERSION,
    SNAPSHOT_NAMES,
    ExportResult,
    export_all,
)
from capitol.export.snapshots import ExportContext

__all__ = [
    "DEFAULT_OUT_DIR",
    "EXPORTER_VERSION",
    "SNAPSHOT_NAMES",
    "STATUS_EMPTY",
    "STATUS_LIVE",
    "STATUS_UNAVAILABLE",
    "ExportContext",
    "ExportResult",
    "Snapshot",
    "SnapshotContractError",
    "export_all",
]
