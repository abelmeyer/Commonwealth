"""The append-only forecast record — the reason this track exists.

A calibration number is only worth reading if the forecasts behind it were
fixed before the outcomes were known. Every forecasting system claims that.
This one is built so that the alternative is unavailable:

**Append-only at the OS.** The file is opened ``O_WRONLY | O_APPEND | O_CREAT``.
Under ``O_APPEND`` the kernel moves the offset to end-of-file as part of the
write itself, so a write cannot land anywhere but the end even if something
seeks first. There is no ``update``, ``edit``, ``amend``, ``correct`` or
``delete`` method on this class, and adding one would be the change to argue
about in review — not a flag to flip.

**Hash-chained.** Each line carries ``prev_hash`` and its own
``entry_hash = sha256(prev_hash ‖ canonical(entry))``. That does not stop
someone opening the file in an editor; it stops them doing it *deniably*. Any
altered byte, deleted line or reordering breaks every hash from that point on,
and :meth:`verify` names the first line that fails. The chain is re-verified on
open and again before every append, so a record edited between two writes is
caught at the next write rather than at the next audit.

**Non-decreasing clock.** Append-only stops a row being changed; it does not by
itself stop a row being *backdated*. Requiring each entry's recording time to
be at or after the tail's means a forecast can only ever be inserted after
everything already in the record.

**Two-timestamp, as everywhere else (SPEC §5).** Every entry carries
``event_ts`` (when the thing happened at its source) and ``recorded_at`` (when
we could first have known it). For a forecast the two coincide — the forecast
*is* made at registration. For a resolution they differ: the venue settled at
one time, we wrote it down at another, and the gap between them is precisely
where a dishonest forecast would hide.

The three refusals that follow from all of this:

* a forecast for an event whose resolution is already recorded →
  :class:`~mirofish.errors.ForecastAfterResolution`;
* a second resolution for the same event → :class:`~mirofish.errors.AlreadyResolved`;
* a forecast registered in the window after the venue resolved but before we
  recorded it → cannot be *refused* (the record did not yet know), so it is
  caught at resolution time and permanently marked LATE on the resolution
  entry. :mod:`mirofish.report` excludes late forecasts from scoring and states
  how many it excluded. Nothing is deleted; the disqualification is part of the
  record.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from mirofish.contracts import BaseRate, ContractRef, Forecast, MarketQuote, Outcome
from mirofish.errors import (
    AlreadyResolved,
    ClockRegression,
    ForecastAfterResolution,
    IncompleteRegistration,
    RecordTampered,
    UnusableMarketQuote,
)

ENTRY_FORECAST = "forecast"
ENTRY_RESOLUTION = "resolution"

#: The chain's anchor. The first entry's ``prev_hash``.
GENESIS_HASH = "0" * 64

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(ts: Union[str, datetime]) -> str:
    """Normalise a timestamp to fixed-width ISO-8601 UTC.

    Fixed width and always ``+00:00`` (never ``Z``) so the strings compare
    lexicographically in the same order they compare chronologically, and so
    ``datetime.fromisoformat`` reads them back on Python 3.9.

    A naive datetime is REFUSED rather than assumed to be UTC. "What timezone
    was that in" is the question that makes a pre-registration claim
    unfalsifiable, so it is never answered by a default here.
    """
    if isinstance(ts, str):
        parsed = datetime.fromisoformat(ts)
    else:
        parsed = ts
    if parsed.tzinfo is None:
        raise ValueError(
            f"timestamp {ts!r} is naive; a forecast record only accepts timezone-aware times"
        )
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _canonical(obj: Any) -> str:
    """Deterministic JSON — sorted keys, no incidental whitespace.

    The hash must not depend on dict ordering or on how a given Python version
    happened to lay out the mapping.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hash_entry(body: Dict[str, Any], prev_hash: str) -> str:
    return hashlib.sha256((prev_hash + _canonical(body)).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RecordedForecast:
    """A forecast as it exists in the record: a historical fact, read-only."""

    forecast_id: str
    seq: int
    event_ticker: str
    question: str
    category: str
    registered_at: str
    probability: float
    rationale: str
    forecaster: str
    model_id: str
    market: MarketQuote
    base_rate: BaseRate
    trial_run_id: Optional[str]
    entry_hash: str


@dataclass(frozen=True)
class RecordedResolution:
    """How an event settled, and which forecasts were too late to count."""

    event_ticker: str
    outcome: Outcome
    resolved_at: str   # event_ts: when the venue settled it
    recorded_at: str   # known_ts: when we wrote it down
    source: str
    late_forecast_ids: Tuple[str, ...]
    entry_hash: str


@dataclass(frozen=True)
class Entry:
    """One raw line of the record, with its chain links."""

    seq: int
    kind: str
    event_ticker: str
    recorded_at: str
    event_ts: str
    payload: Dict[str, Any]
    prev_hash: str
    entry_hash: str

    def body(self) -> Dict[str, Any]:
        """The hashed portion — everything but ``entry_hash`` itself."""
        return {
            "seq": self.seq,
            "kind": self.kind,
            "event_ticker": self.event_ticker,
            "recorded_at": self.recorded_at,
            "event_ts": self.event_ts,
            "payload": self.payload,
        }

    def to_line(self) -> str:
        row = dict(self.body())
        row["prev_hash"] = self.prev_hash
        row["entry_hash"] = self.entry_hash
        return _canonical(row)


def _entry_from_row(row: Dict[str, Any]) -> Entry:
    return Entry(
        seq=int(row["seq"]),
        kind=str(row["kind"]),
        event_ticker=str(row["event_ticker"]),
        recorded_at=str(row["recorded_at"]),
        event_ts=str(row["event_ts"]),
        payload=dict(row["payload"]),
        prev_hash=str(row["prev_hash"]),
        entry_hash=str(row["entry_hash"]),
    )


def read_entries(path: Union[str, Path]) -> List[Entry]:
    """Load and fully verify a record file. Raises on the first broken link.

    Verification is not optional and has no "skip" argument: a record whose
    chain does not reproduce is not a weaker record, it is not a record.
    """
    path = Path(path)
    if not path.exists():
        return []
    entries: List[Entry] = []
    prev = GENESIS_HASH
    with path.open("r", encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RecordTampered(line_number, f"line is not valid JSON ({exc})") from exc
            try:
                entry = _entry_from_row(row)
            except (KeyError, TypeError, ValueError) as exc:
                raise RecordTampered(line_number, f"line is missing chain fields ({exc})") from exc

            if entry.seq != len(entries):
                raise RecordTampered(
                    line_number, f"sequence {entry.seq} where {len(entries)} was expected "
                                 "(a line was inserted, removed or reordered)"
                )
            if entry.prev_hash != prev:
                raise RecordTampered(
                    line_number, f"prev_hash {entry.prev_hash[:12]}… does not chain to the "
                                 f"previous entry {prev[:12]}…"
                )
            expected = _hash_entry(entry.body(), entry.prev_hash)
            if expected != entry.entry_hash:
                raise RecordTampered(
                    line_number, f"entry_hash {entry.entry_hash[:12]}… does not match this "
                                 f"line's contents (recomputed {expected[:12]}…)"
                )
            entries.append(entry)
            prev = entry.entry_hash
    return entries


class ForecastRecord:
    """Append-only, hash-chained, pre-registration store for D3 forecasts.

    Construct it, register forecasts, record resolutions, read it back. There
    is no fourth verb::

        record = ForecastRecord("data/mirofish/forecasts.jsonl")
        record.register(contract, forecast, market=quote, base_rate=base)
        ...
        record.resolve("KXCPIYOY-25AUG-T3.2", Outcome.YES, resolved_at=venue_ts)

    ``clock`` is injected so tests are deterministic, but note what it is *not*
    allowed to do: a caller supplies the clock, never the individual entry's
    timestamp. Nothing in the public API accepts "the time this forecast was
    made" as an argument. The record stamps it.
    """

    def __init__(self, path: Union[str, Path], clock: Optional[Clock] = None) -> None:
        self.path = Path(path)
        self._clock = clock or utc_now
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._entries = read_entries(self.path)

    # --- reading -------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._entries)

    def now(self) -> str:
        """The record's own clock, as fixed-width ISO-8601 UTC.

        Exposed so a caller can read the recorded book *as of the same clock*
        the registration will be stamped with. It is read-only: there is no
        setter, and no public method takes a timestamp for an entry.
        """
        return iso(self._clock())

    def entries(self) -> Tuple[Entry, ...]:
        return tuple(self._entries)

    @property
    def tail_hash(self) -> str:
        return self._entries[-1].entry_hash if self._entries else GENESIS_HASH

    def verify(self) -> int:
        """Re-read the file from disk, re-chain it, and confirm it still matches.

        Returns the number of verified entries. Raises
        :class:`~mirofish.errors.RecordTampered` naming the first bad line.
        Cheap enough to call in CI and before every append, which is where it
        is called from.
        """
        on_disk = read_entries(self.path)
        if len(on_disk) < len(self._entries):
            raise RecordTampered(
                len(on_disk) + 1,
                f"the file holds {len(on_disk)} entries but {len(self._entries)} were "
                "written by this session — entries have been removed",
            )
        for index, known in enumerate(self._entries):
            if on_disk[index].entry_hash != known.entry_hash:
                raise RecordTampered(
                    index + 1,
                    "entry no longer matches the hash this session wrote for it",
                )
        self._entries = on_disk
        return len(on_disk)

    def forecasts(self, event_ticker: Optional[str] = None) -> Tuple[RecordedForecast, ...]:
        want = str(event_ticker).strip().upper() if event_ticker else None
        out = []
        for entry in self._entries:
            if entry.kind != ENTRY_FORECAST:
                continue
            if want and entry.event_ticker.upper() != want:
                continue
            out.append(_forecast_from_entry(entry))
        return tuple(out)

    def resolutions(self) -> Tuple[RecordedResolution, ...]:
        return tuple(
            _resolution_from_entry(e) for e in self._entries if e.kind == ENTRY_RESOLUTION
        )

    def resolution_for(self, event_ticker: str) -> Optional[RecordedResolution]:
        want = str(event_ticker).strip().upper()
        for entry in self._entries:
            if entry.kind == ENTRY_RESOLUTION and entry.event_ticker.upper() == want:
                return _resolution_from_entry(entry)
        return None

    # --- writing (append only) -----------------------------------------------

    def register(
        self,
        contract: ContractRef,
        forecast: Forecast,
        market: Optional[MarketQuote] = None,
        base_rate: Optional[BaseRate] = None,
        trial_run_id: Optional[str] = None,
    ) -> RecordedForecast:
        """Pre-register one forecast. The registration time is taken, not given.

        Refuses, in this order — and the order is deliberate. The two checks
        about the record's own integrity come first, so that a late or
        backdated registration fails for the reason it is actually wrong,
        rather than incidentally failing a benchmark check on the way:

        * the clock has gone backwards → a backdated entry;
        * the event already has a recorded resolution → the invariant;
        * the market quote or base rate is missing → unscorable;
        * the market quote is from after the registration clock → that is
          reading the book from the future, the same defect the two-timestamp
          rule exists to prevent.
        """
        if not isinstance(contract, ContractRef):
            raise TypeError("contract must be a mirofish.ContractRef (the SPEC §4 economic door)")
        if not isinstance(forecast, Forecast):
            raise TypeError("forecast must be a mirofish.Forecast")

        now = iso(self._clock())
        self._guard_clock(now)
        existing = self.resolution_for(contract.event_ticker)
        if existing is not None:
            raise ForecastAfterResolution(
                contract.event_ticker, now, existing.resolved_at
            )

        missing = []
        if market is None:
            missing.append("the market price at registration")
        if base_rate is None:
            missing.append("the base rate at registration")
        if missing:
            raise IncompleteRegistration(contract.event_ticker, missing)
        assert market is not None and base_rate is not None  # narrowed for type readers

        if market.quote_known_ts > now:
            raise UnusableMarketQuote(
                contract.event_ticker,
                f"the quote's known_ts {market.quote_known_ts} is after the registration "
                f"time {now}; a benchmark may not be read from the future",
                asof=now,
            )

        seq = len(self._entries)
        forecast_id = f"MF-{seq:06d}"
        payload = {
            "forecast_id": forecast_id,
            "question": contract.question,
            "category": contract.category.value,
            "series": contract.series,
            "forecast": forecast.to_dict(),
            "market": market.to_dict(),
            "base_rate": base_rate.to_dict(),
            "trial_run_id": trial_run_id,
        }
        entry = self._append(ENTRY_FORECAST, contract.event_ticker, now, now, payload)
        return _forecast_from_entry(entry)

    def resolve(
        self,
        event_ticker: str,
        outcome: Outcome,
        resolved_at: Union[str, datetime],
        source: str = "kalshi",
    ) -> RecordedResolution:
        """Record how an event settled, and disqualify any late forecast.

        ``resolved_at`` is the VENUE's settlement time (``event_ts``), which is
        not the same as now: we learn about resolutions on a poll. Any forecast
        for this event already in the record whose registration time is at or
        after ``resolved_at`` was made with the answer available, and its id is
        written onto this resolution entry as permanently late. It is not
        deleted — nothing here is — it is excluded from scoring and counted in
        the report.
        """
        ticker = str(event_ticker).strip()
        if not isinstance(outcome, Outcome):
            raise TypeError("outcome must be a mirofish.Outcome")

        existing = self.resolution_for(ticker)
        if existing is not None:
            raise AlreadyResolved(ticker, existing.recorded_at)

        settled = iso(resolved_at)
        now = iso(self._clock())
        self._guard_clock(now)
        late = tuple(
            f.forecast_id for f in self.forecasts(ticker) if f.registered_at >= settled
        )
        payload = {
            "outcome": outcome.value,
            "source": str(source).strip() or "unknown",
            "late_forecast_ids": list(late),
        }
        entry = self._append(ENTRY_RESOLUTION, ticker, now, settled, payload)
        return _resolution_from_entry(entry)

    # --- the one write path ---------------------------------------------------

    def _guard_clock(self, recorded_at: str) -> None:
        """Refuse an entry whose recording time precedes the record's tail.

        Called early by both public writers and again inside :meth:`_append`
        after the on-disk reload — the second call is not redundant, because
        the tail can have moved between the two.
        """
        tail = self._entries[-1] if self._entries else None
        if tail is not None and recorded_at < tail.recorded_at:
            raise ClockRegression(recorded_at, tail.recorded_at)

    def _append(
        self,
        kind: str,
        event_ticker: str,
        recorded_at: str,
        event_ts: str,
        payload: Dict[str, Any],
    ) -> Entry:
        """Verify the chain, then append exactly one line. The only writer here.

        Re-verifying immediately before the write is what makes the guarantee
        hold across a long-lived process: an edit made to the file between two
        registrations is caught by the next registration, not by whoever
        happens to run an audit later.
        """
        self.verify()
        self._guard_clock(recorded_at)

        entry_body = {
            "seq": len(self._entries),
            "kind": kind,
            "event_ticker": event_ticker,
            "recorded_at": recorded_at,
            "event_ts": event_ts,
            "payload": payload,
        }
        prev_hash = self.tail_hash
        entry = Entry(
            seq=entry_body["seq"],
            kind=kind,
            event_ticker=event_ticker,
            recorded_at=recorded_at,
            event_ts=event_ts,
            payload=payload,
            prev_hash=prev_hash,
            entry_hash=_hash_entry(entry_body, prev_hash),
        )

        # O_APPEND: the kernel positions at end-of-file atomically as part of
        # each write, so this descriptor cannot overwrite an existing byte.
        # No O_TRUNC, no "w", no seek — none of them appear in this module.
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, (entry.to_line() + "\n").encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)

        self._entries.append(entry)
        return entry


def _forecast_from_entry(entry: Entry) -> RecordedForecast:
    p = entry.payload
    market = p["market"]
    base = p["base_rate"]
    fc = p["forecast"]
    return RecordedForecast(
        forecast_id=str(p["forecast_id"]),
        seq=entry.seq,
        event_ticker=entry.event_ticker,
        question=str(p.get("question", "")),
        category=str(p.get("category", "")),
        registered_at=entry.recorded_at,
        probability=float(fc["probability"]),
        rationale=str(fc.get("rationale", "")),
        forecaster=str(fc.get("forecaster", "")),
        model_id=str(fc.get("model_id", "")),
        market=MarketQuote(
            yes_bid_cents=int(market["yes_bid_cents"]),
            yes_ask_cents=int(market["yes_ask_cents"]),
            quote_known_ts=str(market["quote_known_ts"]),
            depth_yes=int(market.get("depth_yes", 0)),
            depth_no=int(market.get("depth_no", 0)),
        ),
        base_rate=BaseRate(
            probability=float(base["probability"]),
            source=str(base["source"]),
            method=str(base["method"]),
        ),
        trial_run_id=p.get("trial_run_id"),
        entry_hash=entry.entry_hash,
    )


def _resolution_from_entry(entry: Entry) -> RecordedResolution:
    p = entry.payload
    return RecordedResolution(
        event_ticker=entry.event_ticker,
        outcome=Outcome(str(p["outcome"])),
        resolved_at=entry.event_ts,
        recorded_at=entry.recorded_at,
        source=str(p.get("source", "")),
        late_forecast_ids=tuple(str(x) for x in p.get("late_forecast_ids", [])),
        entry_hash=entry.entry_hash,
    )
