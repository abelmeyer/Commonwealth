"""``TapeReader`` — the tape/v1 layout behind the reader contract QC and the Capitol use (D-193).

Implements what ``cornucopia.qc.arctic_reader.ArcticReader`` implements —
``list_feeds``, ``read_window``, ``last_known_ts``, ``first_known_ts``,
``row_count`` — over a local tape root, so the QC audit, recorder health, the
Capitol and (through ``cornucopia.loaders.TapeStore``) ``PITLoader`` read it
unchanged.

What it reads, and in what order:

* **open spools first**, then **manifests** — only files a manifest lists (an
  unlisted file is in flight or orphaned). A spool whose part a manifest
  already lists is skipped for that feed-day, so the instant between "part
  written" and "spool deleted" never counts a row twice. Reading spools first
  means a spool sealed mid-read is found in the manifest read after it.
* windows on ``known_ts`` only: day directories are chosen by the ``known_ts``
  date and rows are then filtered to ``start <= known_ts <= end``. A row later
  than ``end`` is never returned, even when it sits in the same day's file.

Feeds resolve case-insensitively (D-076: the universe says ``kraken``, the
venue says ``KRAKEN``).
"""
from __future__ import annotations

import datetime as _dt
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import pandas as pd

from ..recorder import schemas as S
from . import files as F
from . import layout as L
from . import manifest as M

_CACHE_FILES = 64


class TapeReader:
    def __init__(self, root: "str | Path", schemas: Optional[Mapping[str, Any]] = None) -> None:
        self.root = Path(root)
        self._schemas = S.SCHEMAS if schemas is None else schemas
        self._file_cache: "OrderedDict[Tuple[str, int, int], Any]" = OrderedDict()
        # An open spool only grows, so (size, mtime) identifies its content;
        # QC asks about ~250 Kalshi feeds per pass and must not re-read it for each.
        self._spool_cache: "Dict[Tuple[str, int, int], pd.DataFrame]" = {}

    # -- discovery --------------------------------------------------------------
    def _channel_dir(self, channel: str) -> Path:
        return L.tape_dir(self.root) / L.check_channel(channel)

    def _spools(self, channel: str) -> List[Tuple[str, pd.DataFrame]]:
        """(part name the spool will seal to, its rows) for every open spool."""
        d = self.root / L.SPOOL_DIR / channel
        if not d.is_dir() or channel not in self._schemas:
            return []
        schema = L.arrow_schema(channel, self._schemas)
        out = []
        for path in sorted(d.iterdir()):
            if not L.SPOOL_RE.match(path.name):
                continue
            try:
                st = path.stat()
            except FileNotFoundError:
                continue  # sealed since the listing: its part is in a manifest now
            key = (str(path), st.st_size, st.st_mtime_ns)
            df = self._spool_cache.get(key)
            if df is None:
                table = F.read_spool(path, schema)
                if table is None:
                    continue
                df = table.to_pandas()
                self._spool_cache = {k: v for k, v in self._spool_cache.items() if k[0] != str(path)}
                self._spool_cache[key] = df
            if not df.empty:
                out.append((L.spool_part_name(path.name), df))
        live = {str(p) for p in d.iterdir()}
        self._spool_cache = {k: v for k, v in self._spool_cache.items()
                             if k[0] in live or not k[0].startswith(str(d))}
        return out

    def _resolve(self, channel: str, venue: str, symbol: str,
                 spools: List[Tuple[str, pd.DataFrame]]) -> Tuple[Optional[Path], Optional[str]]:
        want = f"{venue}.{symbol}".lower()
        cdir = self._channel_dir(channel)
        if cdir.is_dir():
            exact = cdir / f"{venue}.{symbol}"
            if exact.is_dir():
                return exact, exact.name
            for fdir in cdir.iterdir():
                if fdir.is_dir() and fdir.name.lower() == want:
                    return fdir, fdir.name
        for _name, df in spools:
            feeds = (df[S.VENUE].astype(str) + "." + df[S.SYMBOL].astype(str))
            hit = feeds[feeds.str.lower() == want]
            if not hit.empty:
                return None, str(hit.iloc[0])
        return None, None

    def list_feeds(self, channel: str) -> List[Tuple[str, str]]:
        feeds = set()
        cdir = self._channel_dir(channel)
        if cdir.is_dir():
            for fdir in cdir.iterdir():
                if fdir.is_dir() and L.FEED_RE.match(fdir.name) and any(
                        (dd / L.MANIFEST_NAME).exists() for dd in fdir.iterdir()):
                    feeds.add(L.split_feed(fdir.name))
        for _name, df in self._spools(channel):
            for venue, symbol in df[[S.VENUE, S.SYMBOL]].drop_duplicates().itertuples(index=False):
                feeds.add((str(venue), str(symbol)))
        return sorted(feeds)

    # -- reads ------------------------------------------------------------------
    def _manifests(self, fdir: Optional[Path]) -> Dict[str, Dict[str, Any]]:
        if fdir is None or not fdir.is_dir():
            return {}
        out = {}
        for ddir in sorted(fdir.iterdir()):
            if ddir.is_dir() and L.DATE_RE.match(ddir.name):
                man = M.read(ddir / L.MANIFEST_NAME)
                if man is not None:
                    out[ddir.name] = man
        return out

    def _read_file(self, path: Path) -> pd.DataFrame:
        import pyarrow.parquet as pq

        st = path.stat()
        key = (str(path), st.st_size, st.st_mtime_ns)
        hit = self._file_cache.get(key)
        if hit is None:
            hit = pq.read_table(path).to_pandas()
            self._file_cache[key] = hit
            while len(self._file_cache) > _CACHE_FILES:
                self._file_cache.popitem(last=False)
        else:
            self._file_cache.move_to_end(key)
        return hit

    def _gather(self, channel: str, venue: str, symbol: str,
                start: Optional[pd.Timestamp], end: Optional[pd.Timestamp]) -> Optional[pd.DataFrame]:
        spools = self._spools(channel)                     # spools BEFORE manifests (see module doc)
        fdir, feed = self._resolve(channel, venue, symbol, spools)
        if feed is None:
            return None
        manifests = self._manifests(fdir)
        lo_date = start.tz_convert("UTC").strftime("%Y-%m-%d") if start is not None else None
        hi_date = end.tz_convert("UTC").strftime("%Y-%m-%d") if end is not None else None
        frames = []
        for date, man in manifests.items():
            if (lo_date and date < lo_date) or (hi_date and date > hi_date):
                continue
            for f in man["files"]:
                frames.append(self._read_file(fdir / date / f["name"]))
        for part, df in spools:
            rows = df[(df[S.VENUE].astype(str) + "." + df[S.SYMBOL].astype(str)).str.lower() == feed.lower()]
            if rows.empty:
                continue
            dates = rows[S.KNOWN_TS].dt.strftime("%Y-%m-%d")
            keep = ~dates.map(lambda d: any(f["name"] == part for f in manifests.get(d, {}).get("files", [])))
            frames.append(rows[keep])
        cols = list(self._schemas[channel].columns)
        if not frames:
            out = pd.DataFrame({c: pd.Series(dtype="object") for c in cols})
            return out.set_index(S.KNOWN_TS, drop=False)
        df = pd.concat(frames, ignore_index=True)[cols]
        if start is not None:
            df = df[df[S.KNOWN_TS] >= start]
        if end is not None:
            df = df[df[S.KNOWN_TS] <= end]
        df = df.sort_values(S.KNOWN_TS, kind="stable")
        return df.set_index(S.KNOWN_TS, drop=False)

    def read_window(self, channel: str, venue: str, symbol: str,
                    start: pd.Timestamp, end: pd.Timestamp) -> Optional[pd.DataFrame]:
        """Rows with ``start <= known_ts <= end`` (both inclusive, ArcticDB's semantics);
        ``None`` if the feed has never been seen. Indexed on ``known_ts``, column kept."""
        if channel not in self._schemas:
            return None
        return self._gather(channel, venue, symbol, _utc(start), _utc(end))

    # the loaders' store contract uses ``read``
    read = read_window

    def row_count(self, channel: str, venue: str, symbol: str) -> Optional[int]:
        if channel not in self._schemas:
            return None
        spools = self._spools(channel)
        fdir, feed = self._resolve(channel, venue, symbol, spools)
        if feed is None:
            return None
        manifests = self._manifests(fdir)
        n = sum(int(f["rows"]) for man in manifests.values() for f in man["files"])
        listed = {f["name"] for man in manifests.values() for f in man["files"]}
        for part, df in spools:
            if part in listed:
                continue
            n += int(((df[S.VENUE].astype(str) + "." + df[S.SYMBOL].astype(str)).str.lower()
                      == feed.lower()).sum())
        return n

    def _edge(self, channel: str, venue: str, symbol: str, last: bool) -> Optional[pd.Timestamp]:
        if channel not in self._schemas:
            return None
        spools = self._spools(channel)
        fdir, feed = self._resolve(channel, venue, symbol, spools)
        if feed is None:
            return None
        values: List[int] = []
        for man in self._manifests(fdir).values():
            for f in man["files"]:
                values.append(int(f["max_known_ts" if last else "min_known_ts"]))
        for _part, df in spools:
            rows = df[(df[S.VENUE].astype(str) + "." + df[S.SYMBOL].astype(str)).str.lower() == feed.lower()]
            if not rows.empty:
                ts = rows[S.KNOWN_TS].max() if last else rows[S.KNOWN_TS].min()
                values.append(int(ts.value))
        if not values:
            return None
        return pd.Timestamp(max(values) if last else min(values), tz="UTC")

    def last_known_ts(self, channel: str, venue: str, symbol: str) -> Optional[pd.Timestamp]:
        return self._edge(channel, venue, symbol, last=True)

    def first_known_ts(self, channel: str, venue: str, symbol: str) -> Optional[pd.Timestamp]:
        return self._edge(channel, venue, symbol, last=False)


def _utc(ts: Any) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        raise ValueError(f"window bound must be tz-aware (UTC), got {ts!r}")
    return ts.tz_convert("UTC")


def utc_now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)
