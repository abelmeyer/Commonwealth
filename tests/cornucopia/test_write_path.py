"""Regression tests for the 2026-08-04 dropped-batch incident (D-047).

ArcticDB validates chronological order per symbol on append. The write path
used the default multi-worker executor, which reordered concurrent batches:
batch N+1 could land before batch N, whose append then failed
(E_ASSERTION_FAILURE, overlapping index) and was dropped with nothing louder
than asyncio's "Future exception was never retrieved". Observed live on the
home node during the first 72h run. Three protections, each pinned here:

1. all Arctic writes go through a SINGLE-worker executor (FIFO submission
   from the event-loop thread ⇒ per-feed chronological appends),
2. every write future's outcome is retrieved; failures log loudly,
3. a PID lockfile refuses to start a second recorder against the same store
   (the sleep/wake "is it still running?" scenario invites exactly that).
"""
from __future__ import annotations

import concurrent.futures
import logging
import os
import subprocess

import pytest

from cornucopia.recorder.config import RecorderConfig
from cornucopia.recorder.feed import RecorderEngine, _log_write_result
from cornucopia.recorder.lock import AnotherInstanceRunning, SingleInstanceLock


def test_arctic_writes_use_a_single_worker():
    engine = RecorderEngine(RecorderConfig())
    assert engine._write_pool._max_workers == 1


def test_write_failure_is_logged_not_silent(caplog):
    future = concurrent.futures.Future()
    future.set_exception(RuntimeError("E_ASSERTION_FAILURE Can't append dataframe"))
    with caplog.at_level(logging.ERROR, logger="recorder.feed"):
        _log_write_result(future)
    assert "batch dropped" in caplog.text


def test_write_success_logs_nothing(caplog):
    future = concurrent.futures.Future()
    future.set_result(123)
    with caplog.at_level(logging.ERROR, logger="recorder.feed"):
        _log_write_result(future)
    assert caplog.text == ""


def test_lock_acquire_writes_pid_and_release_removes(tmp_path):
    lock = SingleInstanceLock(tmp_path / "recorder.pid")
    lock.acquire()
    assert lock.path.read_text() == str(os.getpid())
    lock.release()
    assert not lock.path.exists()


def test_lock_refuses_while_a_live_process_holds_it(tmp_path):
    path = tmp_path / "recorder.pid"
    path.write_text("1")  # pid 1 exists on every unix machine and is not us
    with pytest.raises(AnotherInstanceRunning, match="pkill -f run_recorder.py"):
        SingleInstanceLock(path).acquire()


def test_lock_reclaims_stale_lock_from_dead_process(tmp_path):
    proc = subprocess.Popen(["true"])
    proc.wait()
    path = tmp_path / "recorder.pid"
    path.write_text(str(proc.pid))
    lock = SingleInstanceLock(path)
    lock.acquire()  # dead owner -> stale -> reclaimed, no raise
    assert lock.path.read_text() == str(os.getpid())


def test_lock_reacquire_by_same_process_is_idempotent(tmp_path):
    lock = SingleInstanceLock(tmp_path / "recorder.pid")
    lock.acquire()
    lock.acquire()  # our own pid never counts as a foreign owner
    assert lock.path.read_text() == str(os.getpid())
