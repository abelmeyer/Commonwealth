"""The tape/v1 layout: path grammar, name validation, and each channel's Arrow schema (D-191, D-193).

    <root>/tape/v1/<channel>/<venue>.<symbol>/<YYYY-MM-DD>/<part>.parquet
    <root>/tape/v1/<channel>/<venue>.<symbol>/<YYYY-MM-DD>/_manifest.json
    <root>/_spool/<channel>/<YYYYMMDDTHH>-<nonce>.arrows      (live writers only)

The day is the UTC day of ``known_ts`` — the honest clock — never of ``event_ts``.

One set of patterns serves the writer, the reader and the droplet gate, so a name
the writer can produce is exactly a name the gate will accept, and nothing else.
This module is pure Python (no pyarrow at import); :func:`arrow_schema` imports
pyarrow lazily.
"""
from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

from ..recorder import schemas as S

TAPE_VERSION_DIR = ("tape", "v1")
SPOOL_DIR = "_spool"
MANIFEST_NAME = "_manifest.json"  # = manifest.MANIFEST_NAME
COMPACTING_MARKER = "_compacting.json"

CHANNEL_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# venue has no dot (ArcticWriter's scheme, kept); a symbol may (Kalshi "T3.0").
FEED_RE = re.compile(r"^[A-Za-z0-9_]{1,32}\.[A-Za-z0-9_.\-]{1,96}$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
HOUR_RE = re.compile(r"^[0-9]{8}T[0-9]{2}$")
NONCE_RE = re.compile(r"^[a-z0-9]{1,24}$")
# A live hourly part, sealed from a spool; and the one compacted file of a closed day.
PART_RE = re.compile(r"^live-([0-9]{8}T[0-9]{2})-([a-z0-9]{1,24})\.parquet$")
COMPACT_RE = re.compile(r"^live-c-([0-9a-f]{12})\.parquet$")
LIVE_FILE_RE = re.compile(r"^live-[A-Za-z0-9_\-]{1,80}\.parquet$")
SPOOL_RE = re.compile(r"^([0-9]{8}T[0-9]{2})-([a-z0-9]{1,24})\.arrows$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class LayoutError(ValueError):
    """A name that is not part of the tape/v1 grammar."""


def tape_dir(root: Path) -> Path:
    return Path(root).joinpath(*TAPE_VERSION_DIR)


def spool_dir(root: Path, channel: str) -> Path:
    return Path(root) / SPOOL_DIR / check_channel(channel)


def feed_name(venue: str, symbol: str) -> str:
    """``venue.symbol`` — refused unless it is a safe single path component."""
    name = f"{venue}.{symbol}"
    return check_feed(name)


def split_feed(feed: str) -> Tuple[str, str]:
    venue, _, symbol = check_feed(feed).partition(".")
    return venue, symbol


def check_channel(channel: str) -> str:
    if not isinstance(channel, str) or not CHANNEL_RE.match(channel):
        raise LayoutError(f"not a channel name: {channel!r}")
    return channel


def check_feed(feed: str) -> str:
    if not isinstance(feed, str) or not FEED_RE.match(feed) or ".." in feed:
        raise LayoutError(f"not a feed name (venue.symbol, no '/', no '..'): {feed!r}")
    return feed


def check_date(date: str) -> str:
    if not isinstance(date, str) or not DATE_RE.match(date):
        raise LayoutError(f"not a YYYY-MM-DD date: {date!r}")
    try:
        _dt.date.fromisoformat(date)
    except ValueError as exc:
        raise LayoutError(f"not a real date: {date!r}") from exc
    return date


def check_live_file(name: str) -> str:
    if not isinstance(name, str) or not LIVE_FILE_RE.match(name):
        raise LayoutError(f"not a live tape file name: {name!r}")
    return name


def day_dir(root: Path, channel: str, feed: str, date: str) -> Path:
    return tape_dir(root) / check_channel(channel) / check_feed(feed) / check_date(date)


def part_name(hour: str, nonce: str) -> str:
    if not HOUR_RE.match(hour) or not NONCE_RE.match(nonce):
        raise LayoutError(f"bad part components: {hour!r} {nonce!r}")
    return f"live-{hour}-{nonce}.parquet"


def spool_part_name(spool_file: str) -> str:
    """The part a spool seals into — deterministic, which makes sealing idempotent."""
    m = SPOOL_RE.match(spool_file)
    if not m:
        raise LayoutError(f"not a spool file name: {spool_file!r}")
    return part_name(m.group(1), m.group(2))


def hour_key(ts: _dt.datetime) -> str:
    return ts.astimezone(_dt.timezone.utc).strftime("%Y%m%dT%H")


def hour_start(hour: str) -> _dt.datetime:
    return _dt.datetime.strptime(hour, "%Y%m%dT%H").replace(tzinfo=_dt.timezone.utc)


def day_is_past_all_spools(date: str, now: _dt.datetime) -> bool:
    """True once the next day's hour 00 has ended — the last hour whose spool can
    hold rows of ``date`` (a batch buffered at 23:59:59 lands a few seconds later)."""
    d = _dt.date.fromisoformat(check_date(date))
    boundary = _dt.datetime(d.year, d.month, d.day, tzinfo=_dt.timezone.utc) + _dt.timedelta(days=1, hours=1)
    return now >= boundary


def latest_hour_holding(date: str) -> str:
    """The last spool hour that may hold rows whose known_ts falls on ``date``."""
    d = _dt.date.fromisoformat(check_date(date)) + _dt.timedelta(days=1)
    return f"{d.strftime('%Y%m%d')}T00"


# -- Arrow schema from the channel's pandera schema --------------------------

def _arrow_type(pa: Any, dtype: str) -> Any:
    d = dtype.lower()
    if d.startswith("datetime64[ns"):
        return pa.timestamp("ns", tz="UTC")
    if d in ("str", "string", "object"):
        return pa.string()
    if d in ("float64", "float"):
        return pa.float64()
    if d in ("int64", "int"):
        return pa.int64()
    if d in ("bool", "boolean"):
        return pa.bool_()
    raise LayoutError(f"no Arrow type for pandera dtype {dtype!r}")


def arrow_schema(channel: str, schemas: Optional[Mapping[str, Any]] = None) -> Any:
    """Exactly the channel's pandera columns, in schema order; timestamps UTC ns."""
    import pyarrow as pa

    registry = S.SCHEMAS if schemas is None else schemas
    if channel not in registry:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(registry)}")
    fields = []
    for name, col in registry[channel].columns.items():
        fields.append(pa.field(name, _arrow_type(pa, str(col.dtype)), nullable=bool(col.nullable)))
    return pa.schema(fields)
