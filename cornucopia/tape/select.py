"""Which store a node writes and reads — one switch, in the recorder's config (D-193).

``RECORDER_STORE_BACKEND`` = ``tape`` (default) or ``arctic`` (the old ArcticDB
store, kept as an escape hatch for one round); ``RECORDER_TAPE_ROOT`` = where
the tape lives (default ``<repo>/data/tape`` — ``/opt/commonwealth/data/tape``
on the droplet). The recorder, the Kalshi poller, QC, recorder health, the
Capitol's ``recorder.json`` and the funnel's store all ask here, so a node
cannot write one store and audit another.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional


def _config() -> Any:
    from ..recorder.config import RecorderConfig

    return RecorderConfig()


def backend() -> str:
    return _config().store_backend


def tape_root() -> Path:
    return Path(_config().tape_root)


def build_writer(arctic_uri: str, schemas: Optional[Mapping[str, Any]] = None,
                 *, runtime: bool = False) -> Any:
    """The configured writer. ``runtime`` starts the tape writer's idle-roll ticker."""
    cfg = _config()
    if cfg.store_backend == "arctic":
        from ..recorder.storage import ArcticWriter

        return ArcticWriter(arctic_uri, schemas=schemas)
    from .writer import TapeWriter

    return TapeWriter(cfg.tape_root, schemas=schemas, autoroll_seconds=60.0 if runtime else None)


def build_reader(arctic_uri: str) -> Any:
    """The configured QC-contract reader (``TapeReader`` or ``ArcticReader``)."""
    cfg = _config()
    if cfg.store_backend == "arctic":
        from ..qc.arctic_reader import ArcticReader

        return ArcticReader(arctic_uri)
    from .reader import TapeReader

    return TapeReader(cfg.tape_root)


def describe(arctic_uri: str) -> str:
    cfg = _config()
    return f"arctic {arctic_uri}" if cfg.store_backend == "arctic" else f"tape {cfg.tape_root}"
