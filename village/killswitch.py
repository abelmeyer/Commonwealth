"""Primitive 2 — the filesystem kill switch.

SPEC §12 / D-030: "the presence of a designated file halts all trading,
deliberately simple so it works when everything else is broken."

The whole point is that engaging it requires no process, no API, no
credentials and no working software — an operator with a shell, or a cron job,
or a monitoring hook, types ``touch`` and trading stops. This module is
therefore kept as small as it can be, and has exactly one job: answer "does
that path exist?" without ever answering "no" for the wrong reason.

Three deliberate choices:

1. **``os.lstat``, not ``os.path.exists``.** ``exists()`` swallows every
   ``OSError`` and returns ``False``. A permission error on the directory, a
   dead NFS mount, a symlink loop, an ELOOP/ENAMETOOLONG path — every one of
   those reads as "no kill switch, carry on" through ``exists()``. Here only
   ``FileNotFoundError``/``NotADirectoryError`` mean *absent*; any other
   ``OSError`` means ENGAGED, because a switch whose state cannot be read is
   indistinguishable from one that is on.
2. **Anything at the path engages it.** A regular file, an empty file, a
   directory, a device node — and a *broken* symlink too, which is why the
   check is ``lstat`` and not ``stat``: ``stat`` follows the link, fails to
   find the target, and would report a dangling switch as absent. Nothing
   about the file's
   *contents* is load-bearing; contents are read only as a courtesy message
   for the audit ledger, and a read failure there does not un-engage anything.
3. **Nothing here can disengage it.** There is no ``clear()``, no ``disarm()``,
   no unlink. Turning trading back on is a human at a shell removing the file —
   an action the trading system is structurally incapable of taking.
   ``tests/village/test_no_execution_capability.py`` scans the package for
   deletion calls to keep it that way.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Union

#: Repo-relative default. Operators may point the gate anywhere, but a shared
#: default means the emergency instruction ("touch this path") is one string
#: everybody already knows.
DEFAULT_KILL_SWITCH_PATH = "HALT_TRADING"

#: Longest kill-switch note carried into the audit ledger. The note is a
#: convenience, never a control input, so it is bounded rather than trusted.
MAX_REASON_BYTES = 4096


@dataclass(frozen=True)
class KillSwitchState:
    """The switch's answer. ``engaged`` True means: place nothing, halt."""

    engaged: bool
    path: str
    reason: str = ""
    note: str = ""

    @property
    def clear(self) -> bool:
        return not self.engaged


class KillSwitch:
    """Presence of ``path`` halts all trading."""

    def __init__(self, path: "Union[str, Path]" = DEFAULT_KILL_SWITCH_PATH) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def state(self) -> KillSwitchState:
        """Read the switch. Never raises — an unreadable switch is ENGAGED.

        This method returning normally is load-bearing for the gate's
        fail-closed property: the gate calls it first and unconditionally, and
        an exception escaping here would take a path through the gate's generic
        handler instead of through an explicit "halted" decision.
        """
        path_str = str(self._path)
        try:
            os.lstat(path_str)
        except (FileNotFoundError, NotADirectoryError):
            return KillSwitchState(engaged=False, path=path_str)
        except OSError as exc:
            return KillSwitchState(
                engaged=True,
                path=path_str,
                reason=f"kill switch state could not be read ({exc.__class__.__name__}: {exc}) — treating as engaged",
            )
        except Exception as exc:  # pragma: no cover - defence in depth
            return KillSwitchState(
                engaged=True,
                path=path_str,
                reason=f"kill switch check raised {exc.__class__.__name__}: {exc} — treating as engaged",
            )

        return KillSwitchState(
            engaged=True,
            path=path_str,
            reason="kill switch file is present",
            note=self._read_note(),
        )

    def _read_note(self) -> str:
        """Best-effort operator note from the switch file. Never load-bearing."""
        try:
            with open(str(self._path), "rb") as handle:
                raw = handle.read(MAX_REASON_BYTES)
        except OSError:
            return ""
        try:
            return raw.decode("utf-8", errors="replace").strip()
        except Exception:  # pragma: no cover - decode with errors= cannot raise
            return ""

    def engaged(self) -> bool:
        return self.state().engaged
