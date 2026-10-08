"""What the recorder is writing *right now*, read from the store itself.

``cornucopia.json`` is the nightly audit — a verdict on yesterday's tape,
parsed from the reports the QC job wrote. It cannot say whether the recorder
is alive this minute, and on a machine that is not the recorder node it says
nothing at all. ``recorder.json`` is the other half: the newest row per feed
in the recorded store (the tape, D-193), aged against the same per-channel tolerances the QC
audit uses, so the Capitol can show "recording" / "late" / "silent" per feed
without waiting for a nightly report (D-149).

Everything here is read-only and reuses the QC package's own instruments —
:class:`cornucopia.tape.reader.TapeReader` (or, with
``RECORDER_STORE_BACKEND=arctic``, ``ArcticReader``) for the store and
:class:`cornucopia.qc.config.QCConfig` for the tolerances — so the two
snapshots can never disagree about what "late" means.

Two honest absences, kept apart:

* **no store on this machine** (the home node, a CI runner) — ``data/tape/``
  (or, on the ArcticDB backend, ``data/arctic/``) does not exist. That is
  :class:`SourceUnavailable`: "we could not look", never "nothing is recorded".
  The store directory is checked *before* the library is opened, because
  ``arcticdb.Arctic("lmdb://…")`` would otherwise create an empty store on a
  machine that should never have one.
* **a store with no feeds** — the reader opened and listed nothing: ``empty``.

A channel listed under ``paused_channels`` in the universe file is reported as
``off`` rather than silent: a decision, never an outage (C25, D-144).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import yaml

from capitol.export.local_sources import SourceUnavailable

#: Relative to the repo root; the recorder's and the QC's default store (D-193).
TAPE_DIR = "data/tape"
#: The ArcticDB store, read only when RECORDER_STORE_BACKEND=arctic.
ARCTIC_DIR = "data/arctic"
D1_UNIVERSE = "config/d1_universe.yaml"

STATE_LIVE = "live"        # newest row within one tolerance of now
STATE_LATE = "late"        # within LATE_MULTIPLE tolerances — a hiccup or a restart
STATE_SILENT = "silent"    # beyond that — the feed has stopped
STATE_OFF = "off"          # the channel is paused in the universe file (a decision)
STATE_NEVER = "never"      # an expected feed with no row ever written
STATE_FINAL = "final"      # an event channel that has had its event (see below)
STATES = (STATE_LIVE, STATE_LATE, STATE_SILENT, STATE_OFF, STATE_NEVER, STATE_FINAL)

LATE_MULTIPLE = 10

#: Channels whose rows are EVENTS, not a heartbeat. A Kalshi market resolves
#: exactly once; its resolution row is the answer, not a pulse, so ageing it
#: would report hundreds of correctly-recorded outcomes as silent feeds a week
#: later — the same false alarm the paused channel used to raise (C25, D-151).
#: An event channel reads ``final`` once it has a row and ``never`` until then.
EVENT_CHANNELS = ("kalshi_resolutions",)

FeedId = Tuple[str, str, str]


@dataclass(frozen=True)
class Universe:
    """The D1 universe file, as the recorder and the QC both read it."""

    expected: Tuple[FeedId, ...]
    paused_channels: Tuple[str, ...]


def load_universe(repo_root: "Path", path: str = D1_UNIVERSE) -> Universe:
    """Expected feeds and paused channels from ``config/d1_universe.yaml``.

    Uses the QC package's own expansion (``expected_d1_feeds``) so a feed the
    audit expects is exactly a feed this snapshot expects. ``paused_channels``
    is the universe-file key D-144 introduced: channel keys (``l2_book``)
    switched off on purpose, mapped to the recorder's channel names the same
    way the expected feeds are.
    """
    from cornucopia.qc.report import _UNIVERSE_CHANNELS, expected_d1_feeds

    file = repo_root / path
    try:
        universe = yaml.safe_load(file.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SourceUnavailable(f"{path} could not be read ({type(exc).__name__})")
    if not isinstance(universe, dict) or "venues" not in universe:
        raise SourceUnavailable(f"{path} has no top-level 'venues' block")
    expected = tuple(expected_d1_feeds(universe))
    paused: List[str] = []
    for cfg in universe["venues"].values():
        for key in cfg.get("paused_channels") or ():
            channel = _UNIVERSE_CHANNELS.get(key)
            if channel is None:
                raise SourceUnavailable(f"{path}: unknown paused channel key {key!r}")
            paused.append(channel)
    return Universe(expected=expected, paused_channels=tuple(sorted(set(paused))))


def store_dir() -> str:
    """The store this node records into, relative to the repo root."""
    from cornucopia.tape.select import backend

    return ARCTIC_DIR if backend() == "arctic" else TAPE_DIR


def open_reader(repo_root: "Path", arctic_uri: "Optional[str]" = None) -> Any:
    """The QC reader over this machine's store — the tape by default — or raise.

    Raises :class:`SourceUnavailable` when the store directory is absent
    (checked first — opening an ArcticDB one would create it) or its reader
    cannot be imported. Both notes say the same thing in different words: this
    machine is not the recorder node.
    """
    STORE_DIR = store_dir()
    store = repo_root / STORE_DIR
    if STORE_DIR == TAPE_DIR:
        if not store.is_dir():
            raise SourceUnavailable(
                f"no {STORE_DIR}/ store on this machine — the recorder writes on the droplet, "
                "and this snapshot is only truthful where the store is"
            )
        try:
            from cornucopia.tape.reader import TapeReader
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise SourceUnavailable(f"the tape reader could not be imported ({type(exc).__name__})")
        return TapeReader(store)
    if arctic_uri is None:
        if not store.is_dir():
            raise SourceUnavailable(
                f"no {STORE_DIR}/ store on this machine — the recorder writes on the droplet, "
                "and this snapshot is only truthful where the store is"
            )
        arctic_uri = f"lmdb://{store}"
    try:
        from cornucopia.qc.arctic_reader import ArcticReader
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise SourceUnavailable(f"the store reader could not be imported ({type(exc).__name__})")
    try:
        return ArcticReader(arctic_uri)
    except ImportError:
        raise SourceUnavailable(
            "arcticdb is not installed on this machine, so the store could not be opened — "
            "this is the recorder node's dependency, not the Capitol's"
        )
    except Exception as exc:  # noqa: BLE001 - the store is a native library; any failure is "could not look"
        raise SourceUnavailable(f"the store could not be opened ({type(exc).__name__})")


def tolerances() -> "Dict[str, float]":
    """Per-channel liveness tolerances, seconds — the QC audit's own."""
    from cornucopia.qc.config import QCConfig

    return dict(QCConfig().tolerances())


def _iso(ts: Any) -> str:
    stamp = ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _state(age: "Optional[float]", tolerance: float, paused: bool, event_channel: bool = False) -> str:
    if paused:
        return STATE_OFF
    if age is None:
        return STATE_NEVER
    if event_channel:
        return STATE_FINAL
    if age <= tolerance:
        return STATE_LIVE
    if age <= tolerance * LATE_MULTIPLE:
        return STATE_LATE
    return STATE_SILENT


def read_recorder_state(
    reader: Any,
    universe: Universe,
    tolerance_by_channel: "Mapping[str, float]",
    now: datetime,
    channels: "Optional[Sequence[str]]" = None,
) -> "List[dict]":
    """One record per feed: the expected ones first, then everything else on disk.

    ``reader`` needs only ``list_feeds(channel)`` and
    ``last_known_ts(channel, venue, symbol)`` — the two methods
    ``ArcticReader`` provides — so the tests can drive this with a fake and
    the real store is never touched outside the recorder node.
    """
    from cornucopia.recorder import schemas as S

    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    channels = tuple(channels or S.SCHEMAS)
    paused = set(universe.paused_channels)
    seen = set()
    feeds: "List[dict]" = []

    def record(venue: str, channel: str, symbol: str, expected: bool) -> None:
        key = (venue.lower(), channel, symbol.lower())
        if key in seen:
            return
        seen.add(key)
        last = reader.last_known_ts(channel, venue, symbol)
        tolerance = float(tolerance_by_channel.get(channel, tolerance_by_channel.get("slow", 7200.0)))
        entry: "dict" = {
            "venue": venue,
            "channel": channel,
            "symbol": symbol,
            "expected": expected,
            "tolerance_seconds": tolerance,
        }
        age: "Optional[float]" = None
        if last is not None:
            last_dt = last.to_pydatetime() if hasattr(last, "to_pydatetime") else last
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            age = max(0.0, (now - last_dt).total_seconds())
            entry["last_known_utc"] = _iso(last_dt)
            entry["age_seconds"] = round(age, 1)
        entry["state"] = _state(age, tolerance, channel in paused, channel in EVENT_CHANNELS)
        feeds.append(entry)

    for venue, channel, symbol in universe.expected:
        record(venue, channel, symbol, expected=True)
    for channel in channels:
        for venue, symbol in reader.list_feeds(channel):
            record(venue, channel, symbol, expected=False)
    return feeds


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
