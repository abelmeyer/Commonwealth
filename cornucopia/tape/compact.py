"""Closing a day: the one rewrite the tape allows, and only on a closed day (D-193).

A feed-day is **closed** for its channel when (a) the next UTC day's hour 00 has
ended — the last hour whose spool can hold rows of that day — and (b) no spool
for the channel whose hour is at or before that one remains on disk. After
that, nothing can add rows to the day except a clock jump.

Compaction of a closed feed-day turns its hourly ``live-<hour>-<nonce>`` parts
into one ``live-c-<sha12>.parquet``:

1. mark: ``_compacting.json`` lists the parts and their sha256;
2. re-hash every part against its manifest entry — a corrupt part is refused,
   never folded into the day;
3. concatenate, stable-sort on ``known_ts``, write the output write-once;
4. re-read the output and require the same rows (count, known_ts bounds and
   exact equality with the input);
5. replace the manifest with the output's entry; delete the parts; drop the mark.

A crash anywhere is recovered from the mark: manifest already switched → finish
deleting the parts; not switched → drop the half-made output, parts untouched.

**A day that already holds a compacted file is never compacted again.** Once a
day has shipped, its files are in R2 by name; recompacting would ship the same
rows a second time under a new name. A (pathological) late part on such a day
stays a separate small file and ships as one.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
from pathlib import Path
from typing import Any, Iterator, List, Mapping, Optional, Tuple

from . import files as F
from . import layout as L
from . import manifest as M


class CompactionError(RuntimeError):
    """A part failed its hash, or the compacted output did not read back identical."""


def iter_days(root: Path, channels: Optional[Any] = None) -> Iterator[Tuple[str, str, str, Path]]:
    """(channel, feed, date, dir) for every well-named day directory under the tape."""
    base = L.tape_dir(root)
    if not base.is_dir():
        return
    for cdir in sorted(base.iterdir()):
        if not cdir.is_dir() or not L.CHANNEL_RE.match(cdir.name):
            continue
        if channels is not None and cdir.name not in channels:
            continue
        for fdir in sorted(cdir.iterdir()):
            if not fdir.is_dir() or not L.FEED_RE.match(fdir.name) or ".." in fdir.name:
                continue
            for ddir in sorted(fdir.iterdir()):
                if ddir.is_dir() and L.DATE_RE.match(ddir.name):
                    yield cdir.name, fdir.name, ddir.name, ddir


def open_spool_hours(root: Path, channel: str) -> List[str]:
    d = Path(root) / L.SPOOL_DIR / channel
    if not d.is_dir():
        return []
    return sorted(m.group(1) for m in (L.SPOOL_RE.match(p.name) for p in d.iterdir()) if m)


def is_closed(root: Path, channel: str, date: str, now: _dt.datetime,
              spool_hours: Optional[List[str]] = None) -> bool:
    if not L.day_is_past_all_spools(date, now):
        return False
    last = L.latest_hour_holding(date)
    hours = open_spool_hours(root, channel) if spool_hours is None else spool_hours
    return not any(h <= last for h in hours)


def _marker(d: Path) -> Path:
    return d / L.COMPACTING_MARKER


def _recover(d: Path, man: Optional[Mapping[str, Any]]) -> None:
    marker = _marker(d)
    if not marker.exists():
        return
    try:
        listed = json.loads(marker.read_text())["parts"]
    except (OSError, ValueError, KeyError, TypeError):
        listed = []
    in_manifest = {f["name"] for f in (man or {}).get("files", [])}
    if any(L.COMPACT_RE.match(n) for n in in_manifest):
        # The switch happened: the parts it replaced are leftovers.
        for part in listed:
            p = d / part["name"]
            if part["name"] not in in_manifest and p.exists() and M.sha256_file(p) == part["sha256"]:
                p.unlink()
    else:
        # The switch did not happen: drop whatever output was half made.
        for p in d.iterdir():
            if (L.COMPACT_RE.match(p.name) and p.name not in in_manifest) or p.name.startswith(".live-"):
                p.unlink()
    marker.unlink()
    M.fsync_dir(d)


def compact_day(root: Path, channel: str, feed: str, date: str) -> str:
    """Compact one closed feed-day. Caller decides closedness. Returns what happened."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    from ..recorder import schemas as S

    d = L.day_dir(root, channel, feed, date)
    with F.dir_lock(d):
        man_path = d / L.MANIFEST_NAME
        man = M.read(man_path)
        _recover(d, man)
        if man is None:
            return "no-manifest"
        names = [f["name"] for f in man["files"]]
        if any(L.COMPACT_RE.match(n) for n in names):
            return "already-compacted"
        parts = [f for f in man["files"] if L.PART_RE.match(f["name"])]
        others = [f for f in man["files"] if not L.PART_RE.match(f["name"])]
        if not parts:
            return "nothing-to-compact"
        for p in d.iterdir():  # stale temp files from a crashed write
            if p.name.startswith(".live-"):
                p.unlink()

        M.atomic_write_bytes(_marker(d), json.dumps(
            {"parts": [{"name": f["name"], "sha256": f["sha256"]} for f in parts]}).encode())
        tables = []
        for f in parts:
            path = d / f["name"]
            if M.sha256_file(path) != f["sha256"]:
                _marker(d).unlink()
                raise CompactionError(f"{path} does not match its manifest sha256; not compacting")
            tables.append(pq.read_table(path))
        merged = pa.concat_tables(tables).sort_by([(S.KNOWN_TS, "ascending")])  # Arrow sorts stably
        merged = merged.replace_schema_metadata(None)
        rows = sum(int(f["rows"]) for f in parts)
        if merged.num_rows != rows:
            _marker(d).unlink()
            raise CompactionError(f"{d}: parts read {merged.num_rows} rows, manifest says {rows}")

        tmp = d / f".live-compact.tmp-{os.getpid()}"
        pq.write_table(merged, tmp, **F.PARQUET_OPTIONS)
        with open(tmp, "rb") as fh:
            os.fsync(fh.fileno())
        sha = M.sha256_file(tmp)
        final = d / f"live-c-{sha[:12]}.parquet"
        try:
            os.link(tmp, final)
        except FileExistsError:
            if M.sha256_file(final) != sha:
                raise F.WriteOnceError(f"{final} exists with different content")
        tmp.unlink()
        M.fsync_dir(d)

        back = pq.read_table(final)
        lo, hi = F.known_ts_bounds(back)
        if (back.num_rows != rows or lo != min(int(f["min_known_ts"]) for f in parts)
                or hi != max(int(f["max_known_ts"]) for f in parts) or not back.equals(merged)):
            final.unlink()
            _marker(d).unlink()
            raise CompactionError(f"{final} did not read back identical to its parts; parts kept")

        entry = M.file_entry(final.name, rows, lo, hi, sha, final.stat().st_size)
        M.write(man_path, M.new_manifest(channel, feed, date, others + [entry]))
        for f in parts:
            (d / f["name"]).unlink()
        _marker(d).unlink()
        M.fsync_dir(d)
        return f"compacted {len(parts)} part(s) -> {final.name} ({rows} rows)"


def compact_closed(root: Path, now: _dt.datetime, channels: Optional[Any] = None) -> List[str]:
    """Compact every closed, not-yet-compacted feed-day. One line per day acted on."""
    out: List[str] = []
    spools: dict = {}
    for channel, feed, date, _d in iter_days(root, channels):
        hours = spools.setdefault(channel, open_spool_hours(root, channel))
        if not is_closed(root, channel, date, now, hours):
            continue
        result = compact_day(root, channel, feed, date)
        if result.startswith("compacted"):
            out.append(f"{channel} {feed} {date}: {result}")
    return out
