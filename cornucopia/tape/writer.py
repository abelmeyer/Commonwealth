"""``TapeWriter`` — the recorder's and the Kalshi poller's writer (D-193), a drop-in for
``ArcticWriter.write(channel, df) -> int``.

Two stages, and the reason for each:

1. **Spool.** ``write`` validates the batch against the channel's pandera schema
   (exactly as ``ArcticWriter`` does), appends it as one record batch to an
   Arrow IPC stream — one per channel, per process, per wall-clock hour, under
   ``<root>/_spool/<channel>/`` — and fsyncs before returning. Appending never
   rewrites a byte, and a stream is readable up to its last complete batch, so
   a crash loses at most the batch in flight. Readers see spooled rows at once.
2. **Seal.** When the hour has passed, the spool is split per feed and per UTC
   day of ``known_ts`` into write-once Parquet parts
   ``tape/v1/<channel>/<venue>.<symbol>/<date>/live-<YYYYMMDDTHH>-<nonce>.parquet``,
   each day's ``_manifest.json`` is updated, and only then is the spool
   deleted. Part names derive from the spool's name, so re-sealing after a
   crash mid-seal adopts what is already there instead of duplicating it.

A spool is ``flock``ed by the process writing it. Any writer that starts — or
its idle ticker, every minute — seals the spools no live process holds, so a
dead poller's last hour is recovered by whichever writer runs next.

Why not Parquet directly: Parquet cannot be appended, so writing it often means
writing many files, and at the ~250 Kalshi markets the poller records that is
tens of thousands of small files a day — the write-count disease of D-094 in a
different organ. Why not hold rows in memory: a restart would lose the hour.
"""
from __future__ import annotations

import datetime as _dt
import fcntl
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

import pandas as pd

from ..recorder import schemas as S
from . import files as F
from . import layout as L
from . import manifest as M

log = logging.getLogger("tape.writer")


class _OpenSpool:
    def __init__(self, path: Path, hour: str, fh: Any, stream: Any) -> None:
        self.path = path
        self.hour = hour
        self.fh = fh
        self.stream = stream

    def close(self) -> None:
        try:
            self.stream.close()
            self.fh.flush()
            os.fsync(self.fh.fileno())
        finally:
            self.fh.close()  # releases the flock


class TapeWriter:
    """Append-only tape writer keyed by (channel, feed = ``venue.symbol``, UTC day)."""

    def __init__(
        self,
        root: "str | Path",
        schemas: Optional[Mapping[str, Any]] = None,
        *,
        now_fn: Callable[[], float] = time.time,
        nonce: Optional[str] = None,
        autoroll_seconds: Optional[float] = None,
        recover: bool = True,
    ) -> None:
        self.root = Path(root)
        self._schemas = S.SCHEMAS if schemas is None else schemas
        self._now = now_fn
        self._nonce = nonce or f"{os.getpid():x}{secrets.token_hex(3)}"
        if not L.NONCE_RE.match(self._nonce):
            raise L.LayoutError(f"bad nonce {self._nonce!r}")
        self._lock = threading.RLock()
        self._open: Dict[str, _OpenSpool] = {}
        self._arrow: Dict[str, Any] = {}
        self._closed = False
        L.tape_dir(self.root).mkdir(parents=True, exist_ok=True)
        if recover:
            self.recover()
        self._ticker: Optional[threading.Thread] = None
        if autoroll_seconds:
            self._stop = threading.Event()
            self._ticker = threading.Thread(
                target=self._tick_loop, args=(float(autoroll_seconds),),
                name="tape-roll", daemon=True,
            )
            self._ticker.start()

    # -- the ArcticWriter contract ---------------------------------------------
    def write(self, channel: str, df: pd.DataFrame) -> int:
        """Spool one validated batch; return the number of rows written.

        Same validation as ``ArcticWriter.write`` (the channel's pandera schema,
        lazy). The rows are durable on return: fsync'd into the hour's spool.
        """
        if df is None or df.empty:
            return 0
        if channel not in self._schemas:
            raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(self._schemas)}")
        df = self._schemas[channel].validate(df, lazy=True)
        # Refuse an unsafe feed name before a byte is written (a symbol with '/').
        for venue, symbol in df[[S.VENUE, S.SYMBOL]].drop_duplicates().itertuples(index=False):
            L.feed_name(str(venue), str(symbol))
        table = self._to_table(channel, df)
        with self._lock:
            if self._closed:
                raise RuntimeError("TapeWriter is closed")
            now = self._utcnow()
            self._roll_due(now)
            spool = self._spool_for(channel, now)
            spool.stream.write_table(table)
            spool.fh.flush()
            os.fsync(spool.fh.fileno())
        return len(df)

    # -- lifecycle --------------------------------------------------------------
    def roll(self) -> int:
        """Seal every open spool whose hour has passed. Returns spools sealed."""
        with self._lock:
            return self._roll_due(self._utcnow())

    def recover(self) -> int:
        """Seal every spool on this root that no live process holds. Returns spools sealed."""
        sealed = 0
        with self._lock:
            mine = {s.path for s in self._open.values()}
            spool_root = self.root / L.SPOOL_DIR
            for channel in sorted(self._schemas):
                d = spool_root / channel
                if not d.is_dir():
                    continue
                for path in sorted(d.iterdir()):
                    if path in mine or not L.SPOOL_RE.match(path.name):
                        continue
                    try:
                        fh = open(path, "rb")
                    except FileNotFoundError:
                        continue
                    try:
                        try:
                            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except OSError:
                            continue  # a live writer holds it
                        if not path.exists():
                            continue  # sealed by its owner between listing and locking
                        self._seal(channel, path)
                        sealed += 1
                    finally:
                        fh.close()
        return sealed

    def close(self) -> None:
        """Seal everything this writer holds. Safe to call twice."""
        if self._ticker is not None:
            self._stop.set()
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for channel in list(self._open):
                self._close_and_seal(channel)

    # -- internals --------------------------------------------------------------
    def _utcnow(self) -> _dt.datetime:
        return _dt.datetime.fromtimestamp(self._now(), tz=_dt.timezone.utc)

    def _tick_loop(self, every: float) -> None:  # pragma: no cover - timing thread
        while not self._stop.wait(every):
            try:
                self.roll()
                self.recover()
            except Exception:  # noqa: BLE001 - a failed roll retries next tick
                log.exception("tape roll failed; will retry")

    def _arrow_schema(self, channel: str) -> Any:
        if channel not in self._arrow:
            self._arrow[channel] = L.arrow_schema(channel, self._schemas)
        return self._arrow[channel]

    def _to_table(self, channel: str, df: pd.DataFrame) -> Any:
        import pyarrow as pa

        schema = self._arrow_schema(channel)
        table = pa.Table.from_pandas(df[schema.names], schema=schema, preserve_index=False)
        return table.replace_schema_metadata(None)

    def _spool_for(self, channel: str, now: _dt.datetime) -> _OpenSpool:
        import pyarrow as pa

        hour = L.hour_key(now)
        spool = self._open.get(channel)
        if spool is not None and spool.hour == hour:
            return spool
        if spool is not None:
            self._close_and_seal(channel)
        d = L.spool_dir(self.root, channel)
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{hour}-{self._nonce}.arrows"
        if path.exists():
            # This process already sealed a spool for this hour (a roll forced by
            # close/reopen); a fresh nonce keeps the old part name unique.
            self._nonce = f"{os.getpid():x}{secrets.token_hex(3)}"
            path = d / f"{hour}-{self._nonce}.arrows"
        fh = open(path, "xb")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        stream = pa.ipc.new_stream(fh, self._arrow_schema(channel),
                                   options=pa.ipc.IpcWriteOptions(compression="zstd"))
        fh.flush()
        os.fsync(fh.fileno())
        M.fsync_dir(d)
        spool = _OpenSpool(path, hour, fh, stream)
        self._open[channel] = spool
        return spool

    def _roll_due(self, now: _dt.datetime) -> int:
        hour = L.hour_key(now)
        due = [c for c, s in self._open.items() if s.hour < hour]
        for channel in due:
            self._close_and_seal(channel)
        return len(due)

    def _close_and_seal(self, channel: str) -> None:
        spool = self._open.pop(channel)
        spool.close()
        self._seal(channel, spool.path)

    def _seal(self, channel: str, path: Path) -> None:
        """Spool -> one write-once part per (feed, day), manifests updated, spool deleted."""
        schema = self._arrow_schema(channel)
        table = F.read_spool(path, schema)
        if table is None:
            return
        if table.num_rows:
            name = L.spool_part_name(path.name)
            for venue, symbol, date, part in _split_by_feed_day(table):
                self._publish(channel, L.feed_name(venue, symbol), date, name, part)
        os.unlink(path)
        M.fsync_dir(path.parent)
        log.info("sealed %s spool %s (%d rows)", channel, path.name, table.num_rows)

    def _publish(self, channel: str, feed: str, date: str, name: str, table: Any) -> None:
        d = L.day_dir(self.root, channel, feed, date)
        d.mkdir(parents=True, exist_ok=True)
        with F.dir_lock(d):
            man_path = d / L.MANIFEST_NAME
            man = M.read(man_path) or M.new_manifest(channel, feed, date)
            if any(f["name"] == name for f in man["files"]):
                return  # sealed before a crash; already recorded
            final = d / name
            if final.exists():
                # Linked (so complete and fsync'd) but not recorded before a
                # crash: adopt it as it is — never rewrite it — provided it
                # holds exactly the rows this seal would have written.
                entry = F.describe(final)
                if entry["rows"] != table.num_rows:
                    raise F.WriteOnceError(
                        f"{final} holds {entry['rows']} rows, the spool {table.num_rows}; "
                        "refusing to guess which is right"
                    )
            else:
                entry = F.publish_parquet(table, final)
            man["files"].append(entry)
            M.write(man_path, M.new_manifest(channel, feed, date, man["files"]))


def _split_by_feed_day(table: Any):
    """Yield (venue, symbol, UTC date of known_ts, rows sorted stably on known_ts).

    Done in Arrow, not pandas: an hour of Kalshi books is the largest thing the
    droplet (1 GB) ever holds at once, and Arrow keeps it columnar and compact.
    One stable sort makes every (feed, day) a contiguous slice.
    """
    import pyarrow.compute as pc

    keyed = table.append_column("_date", pc.strftime(table.column(S.KNOWN_TS), format="%Y-%m-%d"))
    keys = [S.VENUE, S.SYMBOL, "_date"]
    keyed = keyed.sort_by([(k, "ascending") for k in keys] + [(S.KNOWN_TS, "ascending")])
    counts = keyed.group_by(keys).aggregate([(S.KNOWN_TS, "count")])
    counts = counts.sort_by([(k, "ascending") for k in keys])
    offset = 0
    for row in counts.to_pylist():
        n = row[f"{S.KNOWN_TS}_count"]
        part = keyed.slice(offset, n).drop_columns(["_date"])
        offset += n
        yield str(row[S.VENUE]), str(row[S.SYMBOL]), str(row["_date"]), part.replace_schema_metadata(None)
