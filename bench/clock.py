"""The clock the shadow stack agrees on.

The pre-trade gate (:mod:`village.gate`) measures the age of the position
snapshot against its own clock and denies anything staler than
``max_snapshot_age_seconds``. The paper adapter stamps its acknowledgements
from a clock too. In *live* shadow trading both are the wall clock and there is
nothing to arrange — "now" really is now.

Replaying a recorded or synthetic window is where it matters. There, the
strategy's "now" is each event's ``known_ts``, which is not the wall clock and
is usually years away from it. A gate reading the wall clock against a snapshot
stamped 2026-08-09 denies **every** order as stale, and the resulting shadow
record — zero fills, hundreds of denials — looks like a strategy that could not
trade rather than like a harness that was wired wrong. That failure is quiet
and it is fatal to the evidence, which is why this exists rather than being
left to each caller.

:class:`EventClock` is one object read by three things (the gate, the adapter,
the runner) and written by exactly one (the runner, from the event stream). It
is not a general-purpose fake clock: it refuses to go backwards, because a
clock that can move back makes a staleness check meaningless — a snapshot could
become fresh again after it had gone stale.

Wiring, in full::

    clock = EventClock(start=first_event.known_ts)
    gate = PreTradeGate(..., clock=clock)
    adapter = PaperExecutionAdapter(gate, book, positions, ledger, clock=clock)
    runner = ShadowRunner(..., adapter=adapter, clock=clock)

Pass no ``clock`` to the runner and it advances nothing; the gate and adapter
then use their own default, which is the wall clock — the correct choice for a
continuously running live Bench and the wrong one for a replay.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from bench.errors import BenchConfigurationError


def as_utc(value, name: str) -> datetime:
    """Coerce ``value`` to a timezone-aware UTC ``datetime``, or refuse.

    A naive timestamp is refused rather than assumed to be UTC. The assumption
    is usually right and is exactly the kind of silent, usually-right guess the
    two-timestamp rule exists to forbid: when it is wrong it shifts every
    day boundary in the shadow record by hours, and nothing in the record shows
    that it happened.
    """
    try:
        moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise BenchConfigurationError(f"{name} is not a timestamp: {value!r} ({exc})") from None
    if moment.tzinfo is None:
        raise BenchConfigurationError(
            f"{name} is timezone-naive ({value!r}); the Bench refuses to guess a "
            "timezone, because guessing one silently moves every day boundary"
        )
    return moment.astimezone(timezone.utc)


class EventClock:
    """A monotonic clock driven from the event stream.

    ``__slots__`` for the same reason the paper adapter uses it: the object
    should be structurally unable to acquire state nobody declared.
    """

    __slots__ = ("_now",)

    def __init__(self, start) -> None:
        self._now = as_utc(start, "start")

    def __call__(self) -> datetime:
        return self._now

    @property
    def now(self) -> datetime:
        return self._now

    def advance_to(self, moment) -> None:
        """Move the clock to ``moment``. Never backwards; equal is fine.

        Equal is fine because many events legitimately share one ``known_ts``
        (a book tick is several rows). Backwards is refused loudly rather than
        clamped: a stream that goes back in time is a stream assembled wrongly,
        and the Arena's engine raises on exactly the same condition. Silently
        clamping would let a mis-sorted stream produce a plausible-looking
        shadow record.
        """
        moment = as_utc(moment, "moment")
        if moment < self._now:
            raise BenchConfigurationError(
                f"the shadow clock cannot go backwards: asked for {moment.isoformat()} "
                f"while at {self._now.isoformat()} — the event stream is not sorted by "
                "known_ts (build it with arena.events.build_event_stream)"
            )
        self._now = moment


def utc_date(value, name: str = "timestamp") -> str:
    """The ISO **UTC** calendar date of ``value``.

    The Bench's day boundary is midnight UTC, everywhere, with no venue or
    operator calendar overlaid on it. That choice is arbitrary in the way any
    day boundary is arbitrary; what is not arbitrary is that it be written
    down and identical in every record, because a daily P&L series whose day
    boundary moved is not a series.
    """
    return as_utc(value, name).date().isoformat()


def optional_utc(value, name: str) -> "Optional[datetime]":
    return None if value is None else as_utc(value, name)
