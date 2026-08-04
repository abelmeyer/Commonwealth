"""Single-instance PID lock for the recorder (D-047).

Two recorder processes writing the same ArcticDB store interleave their
append batches; ArcticDB's per-symbol ordering validation then rejects the
overlapping batch and the data is dropped. Observed live 2026-08-04
(E_ASSERTION_FAILURE overlapping-append errors after a sleep/wake cycle left
the process's liveness ambiguous — exactly the situation where an operator
starts a second copy). A lockfile makes the second start a clear, actionable
refusal instead of silent data loss.

Stale locks (machine crash, kill -9) are detected by probing the recorded pid
and reclaimed automatically.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


class AnotherInstanceRunning(RuntimeError):
    """A live process already holds the lock."""


class SingleInstanceLock:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def acquire(self) -> None:
        owner = self._live_owner()
        if owner is not None:
            raise AnotherInstanceRunning(
                f"another recorder (pid {owner}) already holds {self.path}. "
                "A second recorder writing the same store drops data (D-047). "
                "If you meant to replace it: pkill -f run_recorder.py, wait a few "
                "seconds, then start again."
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(str(os.getpid()))

    def release(self) -> None:
        try:
            if self.path.exists() and self.path.read_text().strip() == str(os.getpid()):
                self.path.unlink()
        except OSError:  # releasing best-effort must never mask the real exit path
            pass

    def _live_owner(self) -> Optional[int]:
        """Pid of a LIVE foreign process holding the lock, else None (incl. stale)."""
        try:
            pid = int(self.path.read_text().strip())
        except (FileNotFoundError, ValueError):
            return None
        if pid == os.getpid():
            return None
        try:
            os.kill(pid, 0)  # signal 0: existence probe, delivers nothing
        except ProcessLookupError:
            return None  # stale lock from a dead process — reclaimable
        except PermissionError:
            return pid  # alive but owned by another user
        return pid
