"""One benched tribute, one UTC day, one record.

This is the atom of the whole package: every statistic in
:mod:`bench.performance`, and therefore every exit proposal in
:mod:`bench.exit`, is computed from a sequence of these and from nothing else.
So the record has to carry enough to make a bad day *explicable*, not just
countable.

**Why the order-flow counters are here at all.** A day with a P&L of zero has
at least four completely different causes: the strategy had no view; the
strategy had a view but no price could be quoted; the gate denied everything;
or the market had nothing to give at the price. Only the first is evidence
about the strategy. Collapsing the four into "0.00" and then aggregating over
twenty such days produces a shadow record that *looks* like twenty days of
flat performance and is in fact twenty days of no performance at all — the
exact record on which a tribute would be wrongly killed, or wrongly kept. So
every order the strategy offered is accounted for on the row:

    orders_offered = orders_unpriceable + orders_submitted
    orders_submitted = orders_filled + orders_unfilled + orders_rejected
    gate_denials <= orders_rejected

Both identities are checked at construction. A record that does not add up is
not written.

**Why marks are on the row, and why an unmarked day is not a zero day.** The
day's P&L is realized P&L plus the change in unrealized P&L, and unrealized
P&L needs a mark for every open position. When the event stream never priced a
held instrument, its unrealized P&L is *unknown*, and the honest record of an
unknown is not 0.0. ``unmarked_instruments`` is non-empty on such a day,
:attr:`mark_complete` is False, and :mod:`bench.performance` refuses to treat
the day as usable evidence. This mirrors ``execution.positions``, where an
unmarked instrument is omitted rather than marked at cost, and the pre-trade
gate then denies rather than valuing a position at a price nobody published.

**Why the record is a value, not a row in a table.** It is written to an
append-only hash-chained journal (:mod:`bench.journal`), so it has to
round-trip losslessly through plain JSON; ``as_record``/``from_record`` are
that round trip and ``tests/bench/test_records.py`` pins it.
"""
from __future__ import annotations

import datetime as _dt
import math
from collections.abc import Mapping as MappingABC
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Sequence, Tuple

from bench.errors import ShadowRecordError

#: The journal record ``kind``. One journal may be shared with the execution
#: audit ledger (orders and fills are written there by the paper adapter), so
#: every read filters on this.
SHADOW_DAY_KIND = "bench_shadow_day"

#: The journal record ``kind`` for a filed Bench-exit proposal
#: (:mod:`bench.exit`). Written into the SAME chain as the daily records it
#: cites, so its position proves it was filed after those days and before any
#: day appended later — a proposal cannot be quietly back-dated onto a record
#: that grew afterwards.
EXIT_PROPOSAL_KIND = "bench_exit_proposal"

#: Where the marks used for the day's mark-to-market came from. The Bench marks
#: from the reference price its own event stream produced, NOT from the last
#: price the adapter happened to look up: the adapter only consults the book
#: when an order is submitted, so on a day the strategy stayed silent its marks
#: would be arbitrarily old. Recorded on the row so a reader never has to guess.
MARKS_FROM_EVENT_STREAM = "event_stream_reference_price"

_PAIRS = "positions", "marks"


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _require_finite(name: str, value: Any) -> float:
    if not _finite(value):
        raise ShadowRecordError(
            f"{name} must be a finite number, got {value!r} — a non-finite value in a "
            "daily record is not writable to the journal and not summarisable after it"
        )
    return float(value)


def _require_count(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ShadowRecordError(f"{name} must be a non-negative integer, got {value!r}")
    return int(value)


def _require_iso_date(name: str, value: Any) -> str:
    try:
        _dt.date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise ShadowRecordError(
            f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}"
        ) from None
    return str(value)


def _require_identifier(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ShadowRecordError(f"{name} must be a non-empty string, got {value!r}")
    return value


def as_pairs(mapping: "Mapping[str, float]") -> "Tuple[Tuple[str, float], ...]":
    """A mapping as sorted ``(name, value)`` pairs.

    Pairs rather than a dict so the record stays a genuine immutable value
    (a frozen dataclass holding a dict is frozen in name only, and unhashable
    in practice), and sorted so two records built from the same state serialise
    to identical JSON — which is what makes the journal's hash chain a
    meaningful check rather than a dictionary-ordering artefact.
    """
    out = []
    for name, value in mapping.items():
        out.append((_require_identifier("instrument", name), _require_finite(name, value)))
    return tuple(sorted(out))


@dataclass(frozen=True)
class ShadowDay:
    """One benched tribute's paper trading for one UTC day.

    ``realized_pnl`` is realized P&L **net of fees** for this day alone — the
    counter ``execution.positions.PositionBook`` resets at each
    ``start_new_day``, which the runner calls at the boundary. ``fees`` is
    reported separately anyway, because "we made money before costs" is the
    single most common way a shadow record is read too kindly.

    ``unrealized_open`` / ``unrealized_close`` bracket the day so
    :attr:`net_pnl` is reconstructible by a reader who does not trust the
    arithmetic here — which is the point of putting both on the row rather
    than the difference.
    """

    tribute_id: str
    pod_id: str
    date: str  # ISO UTC date
    venue: str

    first_known_ts: str
    last_known_ts: str
    events_observed: int

    orders_offered: int
    orders_unpriceable: int
    orders_submitted: int
    orders_filled: int
    orders_unfilled: int
    orders_rejected: int
    gate_denials: int
    reject_codes: Tuple[Tuple[str, int], ...]
    gate_codes: Tuple[Tuple[str, int], ...]

    filled_quantity: float
    filled_notional: float
    realized_pnl: float
    fees: float
    fees_modelled: bool
    unrealized_open: float
    unrealized_close: float

    positions: Tuple[Tuple[str, float], ...]
    marks: Tuple[Tuple[str, float], ...]
    marks_source: str
    unmarked_instruments: Tuple[str, ...]

    def __post_init__(self) -> None:
        _require_identifier("tribute_id", self.tribute_id)
        _require_identifier("pod_id", self.pod_id)
        _require_identifier("venue", self.venue)
        _require_identifier("marks_source", self.marks_source)
        _require_iso_date("date", self.date)
        for name in ("first_known_ts", "last_known_ts"):
            _require_identifier(name, getattr(self, name))

        for name in (
            "events_observed",
            "orders_offered",
            "orders_unpriceable",
            "orders_submitted",
            "orders_filled",
            "orders_unfilled",
            "orders_rejected",
            "gate_denials",
        ):
            _require_count(name, getattr(self, name))

        for name in (
            "filled_quantity",
            "filled_notional",
            "realized_pnl",
            "fees",
            "unrealized_open",
            "unrealized_close",
        ):
            _require_finite(name, getattr(self, name))

        if self.fees < 0:
            raise ShadowRecordError(
                f"fees must be >= 0, got {self.fees!r}; a rebate needs a dated RULES §3 "
                "amendment, not a negative number in a shadow record"
            )
        if not isinstance(self.fees_modelled, bool):
            raise ShadowRecordError(f"fees_modelled must be a bool, got {self.fees_modelled!r}")

        offered = self.orders_unpriceable + self.orders_submitted
        if offered != self.orders_offered:
            raise ShadowRecordError(
                f"order accounting does not close: orders_offered={self.orders_offered} but "
                f"orders_unpriceable({self.orders_unpriceable}) + "
                f"orders_submitted({self.orders_submitted}) = {offered}"
            )
        submitted = self.orders_filled + self.orders_unfilled + self.orders_rejected
        if submitted != self.orders_submitted:
            raise ShadowRecordError(
                f"order accounting does not close: orders_submitted={self.orders_submitted} but "
                f"filled({self.orders_filled}) + unfilled({self.orders_unfilled}) + "
                f"rejected({self.orders_rejected}) = {submitted}"
            )
        if self.gate_denials > self.orders_rejected:
            raise ShadowRecordError(
                f"gate_denials({self.gate_denials}) exceeds orders_rejected"
                f"({self.orders_rejected}); a denial is a rejection"
            )

        for name in ("reject_codes", "gate_codes"):
            for code, count in getattr(self, name):
                _require_identifier(f"{name} code", code)
                _require_count(f"{name}[{code}]", count)
        for name in _PAIRS:
            for instrument, value in getattr(self, name):
                _require_identifier(f"{name} instrument", instrument)
                _require_finite(f"{name}[{instrument}]", value)
        for instrument in self.unmarked_instruments:
            _require_identifier("unmarked instrument", instrument)

        held = {instrument for instrument, qty in self.positions if qty != 0.0}
        marked = {instrument for instrument, _ in self.marks}
        expected_unmarked = held - marked
        if set(self.unmarked_instruments) != expected_unmarked:
            raise ShadowRecordError(
                "unmarked_instruments must be exactly the held instruments with no mark; "
                f"got {sorted(self.unmarked_instruments)}, expected {sorted(expected_unmarked)}"
            )

    # ------------------------------------------------------------- derived

    @property
    def unrealized_change(self) -> float:
        return self.unrealized_close - self.unrealized_open

    @property
    def net_pnl(self) -> float:
        """The day's mark-to-market P&L, net of fees.

        Realized P&L is already net of fees (the position book subtracts them),
        so fees are not subtracted twice here. ``tests/bench/test_records.py``
        pins that, because double-counting costs is the error that would make
        a shadow record look worse than the truth, and this package is
        deliberately arranged to fail conservative *except* where doing so
        would kill a tribute for the wrong reason.
        """
        return self.realized_pnl + self.unrealized_change

    @property
    def mark_complete(self) -> bool:
        """True when every open position had a mark at the close.

        False makes the day unusable as evidence — see the module docstring.
        """
        return not self.unmarked_instruments

    @property
    def traded(self) -> bool:
        return self.orders_filled > 0

    @property
    def blocked_orders(self) -> int:
        """Orders that never reached the market: unpriceable, or gate-denied.

        These say something about the shadow *environment*, not about the
        strategy, which is why they are counted together and reported as a rate
        by :mod:`bench.performance` rather than folded into the P&L.
        """
        return self.orders_unpriceable + self.gate_denials

    def position_map(self) -> "Dict[str, float]":
        return dict(self.positions)

    def mark_map(self) -> "Dict[str, float]":
        return dict(self.marks)

    # --------------------------------------------------------- journal I/O

    def as_record(self) -> "Dict[str, Any]":
        """The journal payload. Plain JSON types only, sorted deterministically."""
        return {
            "kind": SHADOW_DAY_KIND,
            "tribute_id": self.tribute_id,
            "pod_id": self.pod_id,
            "date": self.date,
            "venue": self.venue,
            "first_known_ts": self.first_known_ts,
            "last_known_ts": self.last_known_ts,
            "events_observed": self.events_observed,
            "orders_offered": self.orders_offered,
            "orders_unpriceable": self.orders_unpriceable,
            "orders_submitted": self.orders_submitted,
            "orders_filled": self.orders_filled,
            "orders_unfilled": self.orders_unfilled,
            "orders_rejected": self.orders_rejected,
            "gate_denials": self.gate_denials,
            "reject_codes": [list(pair) for pair in self.reject_codes],
            "gate_codes": [list(pair) for pair in self.gate_codes],
            "filled_quantity": self.filled_quantity,
            "filled_notional": self.filled_notional,
            "realized_pnl": self.realized_pnl,
            "fees": self.fees,
            "fees_modelled": self.fees_modelled,
            "unrealized_open": self.unrealized_open,
            "unrealized_close": self.unrealized_close,
            "net_pnl": self.net_pnl,
            "positions": [list(pair) for pair in self.positions],
            "marks": [list(pair) for pair in self.marks],
            "marks_source": self.marks_source,
            "unmarked_instruments": list(self.unmarked_instruments),
            "mark_complete": self.mark_complete,
        }

    @classmethod
    def from_record(cls, record: "Mapping[str, Any]") -> "ShadowDay":
        """Rebuild a record read back from the journal.

        ``net_pnl`` and ``mark_complete`` are written to the journal for the
        benefit of anyone reading the raw JSONL, and are **recomputed** rather
        than trusted here: a stored derived field that disagrees with its
        inputs is a tampered or corrupted record, and the recomputation is what
        makes the disagreement detectable rather than authoritative.
        """
        if not isinstance(record, MappingABC):
            raise ShadowRecordError(
                f"shadow day record must be a mapping, got {type(record).__name__}"
            )
        try:
            day = cls(
                tribute_id=record["tribute_id"],
                pod_id=record["pod_id"],
                date=record["date"],
                venue=record["venue"],
                first_known_ts=record["first_known_ts"],
                last_known_ts=record["last_known_ts"],
                events_observed=record["events_observed"],
                orders_offered=record["orders_offered"],
                orders_unpriceable=record["orders_unpriceable"],
                orders_submitted=record["orders_submitted"],
                orders_filled=record["orders_filled"],
                orders_unfilled=record["orders_unfilled"],
                orders_rejected=record["orders_rejected"],
                gate_denials=record["gate_denials"],
                reject_codes=tuple((str(c), int(n)) for c, n in record.get("reject_codes", ())),
                gate_codes=tuple((str(c), int(n)) for c, n in record.get("gate_codes", ())),
                filled_quantity=record["filled_quantity"],
                filled_notional=record["filled_notional"],
                realized_pnl=record["realized_pnl"],
                fees=record["fees"],
                fees_modelled=record["fees_modelled"],
                unrealized_open=record["unrealized_open"],
                unrealized_close=record["unrealized_close"],
                positions=tuple((str(k), float(v)) for k, v in record.get("positions", ())),
                marks=tuple((str(k), float(v)) for k, v in record.get("marks", ())),
                marks_source=record["marks_source"],
                unmarked_instruments=tuple(str(x) for x in record.get("unmarked_instruments", ())),
            )
        except KeyError as exc:
            raise ShadowRecordError(f"shadow day record is missing field {exc}") from None
        except (TypeError, ValueError) as exc:
            raise ShadowRecordError(f"shadow day record is malformed: {exc}") from None

        stored_pnl = record.get("net_pnl")
        if stored_pnl is not None and not math.isclose(
            float(stored_pnl), day.net_pnl, rel_tol=1e-12, abs_tol=1e-9
        ):
            raise ShadowRecordError(
                f"shadow day {day.tribute_id} {day.date} stores net_pnl={stored_pnl!r} but its "
                f"components give {day.net_pnl!r} — the record was altered after it was written"
            )
        return day


def sort_days(days: "Sequence[ShadowDay]") -> "Tuple[ShadowDay, ...]":
    """Days in date order. Does not deduplicate — see :mod:`bench.performance`,
    which treats a repeated date as an error rather than silently collapsing it."""
    return tuple(sorted(days, key=lambda day: day.date))
