"""The filesystem kill switch (SPEC §12, D-030 primitive 2).

Two properties, tested separately because they fail separately:

* **Presence halts.** Any object at the path — file, empty file, directory,
  dangling symlink — engages it.
* **Doubt halts.** If the check itself cannot get a clean answer, the switch
  reads ENGAGED. This is the property ``os.path.exists`` silently destroys:
  it swallows every ``OSError`` and returns ``False``, so a permission error
  or a dead mount would read as "no kill switch, carry on".
"""
from __future__ import annotations

import os

import pytest

from village.killswitch import KillSwitch


def test_absent_file_means_clear(tmp_path):
    switch = KillSwitch(tmp_path / "HALT_TRADING")

    state = switch.state()

    assert state.engaged is False
    assert state.clear is True
    assert switch.engaged() is False


def test_present_file_engages(tmp_path):
    path = tmp_path / "HALT_TRADING"
    path.write_text("halted by ops for the funding spike", encoding="utf-8")

    state = KillSwitch(path).state()

    assert state.engaged is True
    assert "funding spike" in state.note


def test_empty_file_engages(tmp_path):
    """Contents are a courtesy note, never a control input. An empty switch
    file is exactly as engaged as an annotated one."""
    path = tmp_path / "HALT_TRADING"
    path.write_text("", encoding="utf-8")

    state = KillSwitch(path).state()

    assert state.engaged is True
    assert state.note == ""


def test_directory_engages(tmp_path):
    path = tmp_path / "HALT_TRADING"
    path.mkdir()

    assert KillSwitch(path).engaged() is True


def test_dangling_symlink_engages(tmp_path):
    """``os.stat`` follows the link, fails to find the target, and would call
    this absent. ``lstat`` sees the link itself."""
    path = tmp_path / "HALT_TRADING"
    os.symlink(str(tmp_path / "does-not-exist"), str(path))

    assert KillSwitch(path).engaged() is True


def test_undecodable_contents_still_engage(tmp_path):
    path = tmp_path / "HALT_TRADING"
    path.write_bytes(b"\xff\xfe\x00\x01")

    state = KillSwitch(path).state()

    assert state.engaged is True


def test_unreadable_note_still_engages(tmp_path, monkeypatch):
    """The note read failing must not un-engage the switch."""
    path = tmp_path / "HALT_TRADING"
    path.write_text("stop", encoding="utf-8")

    import builtins

    real_open = builtins.open

    def exploding_open(*args, **kwargs):
        if args and str(args[0]) == str(path):
            raise OSError("simulated read failure")
        return real_open(*args, **kwargs)

    monkeypatch.setattr(builtins, "open", exploding_open)

    state = KillSwitch(path).state()

    assert state.engaged is True
    assert state.note == ""


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(PermissionError("permission denied"), id="permission_denied"),
        pytest.param(OSError("stale NFS file handle"), id="stale_mount"),
        pytest.param(OSError("too many levels of symbolic links"), id="symlink_loop"),
        pytest.param(TimeoutError("filesystem timed out"), id="timeout"),
    ],
)
def test_an_unanswerable_check_engages(tmp_path, monkeypatch, error):
    """A switch whose state cannot be read is indistinguishable from one that
    is on, so it is treated as on. This is the fail-closed core of primitive 2."""
    path = tmp_path / "HALT_TRADING"

    def exploding_lstat(*args, **kwargs):
        raise error

    monkeypatch.setattr(os, "lstat", exploding_lstat)

    state = KillSwitch(path).state()

    assert state.engaged is True
    assert "treating as engaged" in state.reason


def test_a_non_oserror_from_the_check_also_engages(tmp_path, monkeypatch):
    """Defence in depth: even a bug that raises something unexpected from the
    stat call must not produce a clear switch."""

    def exploding_lstat(*args, **kwargs):
        raise RuntimeError("something nobody predicted")

    monkeypatch.setattr(os, "lstat", exploding_lstat)

    state = KillSwitch(tmp_path / "HALT_TRADING").state()

    assert state.engaged is True


def test_the_switch_has_no_way_to_disengage_itself(tmp_path):
    """Turning trading back on is a human removing the file. The object
    exposes no method that could do it, by name or by accident."""
    path = tmp_path / "HALT_TRADING"
    path.write_text("stop", encoding="utf-8")
    switch = KillSwitch(path)

    forbidden = {"clear", "disarm", "disengage", "reset", "remove", "unlink", "delete", "release"}
    methods = {name for name in dir(switch) if not name.startswith("_")}

    assert forbidden & methods == set()
    assert switch.engaged() is True
    assert path.exists()
