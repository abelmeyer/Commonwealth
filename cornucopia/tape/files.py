"""Low-level file operations on the tape: write-once Parquet, spool reads, directory locks.

Everything here that creates a tape file goes through :func:`publish_parquet`,
which writes a temp name, fsyncs it, and **hard-links** it to its final name.
``os.link`` fails when the target exists, so no code path in this package can
overwrite a closed file — "write-once" is a property of the syscall, not of
anyone's care (D-193).
"""
from __future__ import annotations

import contextlib
import errno
import fcntl
import os
from pathlib import Path
from typing import Any, Iterator, Optional, Tuple

from ..recorder import schemas as S
from . import manifest as M

PARQUET_OPTIONS = dict(compression="zstd", version="2.6", write_statistics=True)


class WriteOnceError(RuntimeError):
    """A closed tape file would have been replaced by different bytes."""


@contextlib.contextmanager
def dir_lock(path: Path, blocking: bool = True) -> Iterator[bool]:
    """``flock`` on the directory itself (Linux allows it), so no lock file litters the tape.

    Serializes manifest updates, compaction and pruning of one feed-day across
    the recorder, the poller and the gate. Yields False when ``blocking`` is
    False and another process holds it.
    """
    fd = os.open(str(path), os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except OSError as exc:
            if not blocking and exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                yield False
                return
            raise
        try:
            yield True
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def known_ts_bounds(table: Any) -> Tuple[int, int]:
    """(min, max) of ``known_ts`` as integer UTC nanoseconds."""
    import pyarrow as pa
    import pyarrow.compute as pc

    col = table.column(S.KNOWN_TS).cast(pa.int64())
    mm = pc.min_max(col).as_py()
    return int(mm["min"]), int(mm["max"])


def describe(path: Path, name: Optional[str] = None) -> dict:
    """A manifest file entry computed from the bytes on disk."""
    import pyarrow.parquet as pq

    table = pq.read_table(path, columns=[S.KNOWN_TS])
    lo, hi = known_ts_bounds(table)
    return M.file_entry(name or Path(path).name, table.num_rows, lo, hi,
                        M.sha256_file(path), Path(path).stat().st_size)


def publish_parquet(table: Any, final: Path) -> dict:
    """Write ``table`` to ``final`` once, durably, and return its manifest entry.

    If ``final`` already exists (a crash between linking it and recording it),
    it is adopted only when its bytes are identical to what would be written —
    never replaced.
    """
    import pyarrow.parquet as pq

    final = Path(final)
    tmp = final.with_name(f".{final.name}.tmp-{os.getpid()}")
    pq.write_table(table, tmp, **PARQUET_OPTIONS)
    with open(tmp, "rb") as fh:
        os.fsync(fh.fileno())
    sha = M.sha256_file(tmp)
    try:
        os.link(tmp, final)
    except FileExistsError:
        if M.sha256_file(final) != sha:
            os.unlink(tmp)
            raise WriteOnceError(f"{final} exists with different content; refusing to replace a closed file")
    os.unlink(tmp)
    M.fsync_dir(final.parent)
    lo, hi = known_ts_bounds(table)
    return M.file_entry(final.name, table.num_rows, lo, hi, sha, final.stat().st_size)


def read_spool(path: Path, schema: Any) -> Any:
    """Every complete record batch in an Arrow IPC stream; a torn tail is dropped.

    A spool is appended and fsync'd one batch per ``write`` call, so a crash
    can tear at most the batch being written — the loss window of D-193.
    """
    import pyarrow as pa

    batches = []
    try:
        fh = open(path, "rb")
    except FileNotFoundError:
        return None
    with fh:
        try:
            reader = pa.ipc.open_stream(fh)
        except (OSError, ValueError, pa.ArrowException):
            return schema.empty_table()
        while True:
            try:
                batches.append(reader.read_next_batch())
            except StopIteration:
                break
            except (OSError, ValueError, pa.ArrowException):
                break  # torn final batch: everything before it is intact
    if not batches:
        return schema.empty_table()
    table = pa.Table.from_batches(batches)
    return table.select(schema.names).cast(schema)
