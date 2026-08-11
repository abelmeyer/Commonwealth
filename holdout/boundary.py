"""The locked holdout as a machine-checkable boundary (RULES §1).

RULES §1 has always said two things this module finally implements:

1. *"They must never be loaded, plotted, summarized, or referenced by any
   research, sweep, Mentor, or LLM before a tribute's single final judgment
   run."* Until now that was **convention plus downstream structural absence**
   — the judged/record/LLM layers genuinely cannot carry a holdout result
   (proved by ``tests/redteam/test_holdout.py``), but the *readers* had no
   notion of a holdout at all and would hand back holdout-dated rows to
   anyone who asked. That is red-team finding **H2** (docs/redteam-report.md).
2. *"Each tribute's manifest snapshots its exact holdout dates at entry."*
   Nothing computed those dates, so there was no boundary a reader could have
   checked even if it wanted to. H2's two halves are therefore one problem:
   **crystallize the dates, then enforce them at the read.**

The model is deliberately small, because a guard nobody can reason about is a
guard nobody trusts. A :class:`HoldoutBoundary` says exactly two things:

* ``forward_boundary`` — the instant after which everything is holdout. For D1
  this is the tribute's registration timestamp ("all market data recorded
  after a tribute's registration timestamp is that tribute's holdout"); for
  D3 the same instant governs which contracts are natively out-of-sample.
* ``locked_intervals`` — closed ``[start, end]`` windows that are holdout
  regardless of the forward boundary. D2's fixed 2024-07-01 → 2026-06-30 sits
  here, and so does D1's *historical* clause: "for any pre-recording
  historical window used, the most recent 20% of that window is additionally
  locked, crystallized at the tribute's registration timestamp."

A read is refused when it ends after the forward boundary **or** when it
overlaps any locked interval by even one instant. Overlap, not containment:
a window that merely clips the edge of the holdout has still read holdout
data, and the whole point of a pre-registration is that near-misses are not
graded generously.

**Direction of failure.** Every ambiguity here resolves toward refusal: an
unknown district, a missing snapshot, a naive timestamp, a boundary that
cannot be parsed. A read that should have been allowed and was refused costs
a researcher one explicit argument; a read that should have been refused and
was allowed costs the project its only holdout, permanently and silently.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple

import pandas as pd

#: RULES §1, D2 row: "2024-07-01 → 2026-06-30. FIXED." Written here as the one
#: machine-readable copy of that line; the linter and every D2 reader resolve
#: through this constant so a future edit cannot drift from the pre-registered
#: text in one place while the other keeps enforcing the old dates.
D2_HOLDOUT_START = pd.Timestamp("2024-07-01", tz="UTC")
D2_HOLDOUT_END = pd.Timestamp("2026-06-30 23:59:59.999999999", tz="UTC")

#: RULES §1, D1 historical clause: "the most recent 20% of that window".
D1_HISTORICAL_LOCKED_FRACTION = 0.20

DISTRICTS = ("D1", "D2", "D3")

#: The manifest / system-of-record key under which the snapshot is written.
#: Authors never write it — the registrar does, at registration; the manifest
#: linter rejects an author-supplied one (you cannot crystallize your own
#: boundary).
MANIFEST_KEY = "holdout_snapshot"


class HoldoutReachError(RuntimeError):
    """A read would have touched the locked holdout (RULES §1).

    Deliberately not a ``ValueError``: this is not a malformed argument, it is
    a pre-registration violation, and it should never be swallowed by an
    ``except ValueError`` written for input validation.
    """


def _require_utc(name: str, value: Any) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        raise ValueError(
            f"{name} must be tz-aware (UTC): a naive timestamp is ambiguous about "
            f"when we knew something, and ambiguity at the holdout boundary is the "
            f"one place this project cannot afford it — got {value!r}"
        )
    return ts.tz_convert("UTC")


@dataclass(frozen=True)
class HoldoutBoundary:
    """One tribute's crystallized holdout, as dates a reader can check.

    Built by :func:`crystallize` at registration and snapshotted into the
    manifest; never authored by hand (see :func:`from_snapshot`, which is the
    only way one comes back off disk).
    """

    district: str
    registered_at: pd.Timestamp
    forward_boundary: Optional[pd.Timestamp] = None
    locked_intervals: Tuple[Tuple[pd.Timestamp, pd.Timestamp], ...] = field(default_factory=tuple)
    rule: str = "RULES §1"

    def __post_init__(self) -> None:
        if self.district not in DISTRICTS:
            raise ValueError(f"unknown district {self.district!r}; expected one of {DISTRICTS}")
        if self.forward_boundary is None and not self.locked_intervals:
            # A boundary that forbids nothing is indistinguishable from having
            # no holdout at all, which for a registered tribute is always a
            # construction bug rather than a legitimate state.
            raise ValueError(
                "a HoldoutBoundary must lock something: no forward boundary and no "
                "locked interval means this tribute has no holdout, which RULES §1 "
                "does not permit for any district"
            )
        for start, end in self.locked_intervals:
            if end < start:
                raise ValueError(f"locked interval ends before it starts: {start} .. {end}")

    # -- the question every reader asks ------------------------------------

    def violation(self, start: Any, end: Any) -> Optional[str]:
        """Why reading ``[start, end]`` would touch the holdout, or ``None``.

        Returns a sentence naming the rule and the offending bound so the
        raise site can be specific — "refused" without "why" trains people to
        route around the guard.
        """
        start = _require_utc("start", start)
        end = _require_utc("end", end)
        if end < start:
            raise ValueError(f"end {end} precedes start {start}")

        if self.forward_boundary is not None and end > self.forward_boundary:
            return (
                f"window ends {end} which is after this tribute's forward holdout "
                f"boundary {self.forward_boundary} ({self.rule}: every observation "
                f"recorded after registration is holdout). Registered at "
                f"{self.registered_at}."
            )
        for locked_start, locked_end in self.locked_intervals:
            # Closed-interval overlap: touching the edge is touching it.
            if start <= locked_end and end >= locked_start:
                return (
                    f"window {start} .. {end} overlaps the locked holdout "
                    f"{locked_start} .. {locked_end} ({self.rule}, district "
                    f"{self.district})."
                )
        return None

    def check(self, start: Any, end: Any) -> None:
        """Raise :class:`HoldoutReachError` if ``[start, end]`` is holdout."""
        why = self.violation(start, end)
        if why is not None:
            raise HoldoutReachError(why)

    def allows(self, start: Any, end: Any) -> bool:
        return self.violation(start, end) is None

    def latest_readable(self) -> Optional[pd.Timestamp]:
        """The last instant research may read, or ``None`` when only interior
        intervals are locked (D2, where readable data exists on both sides)."""
        return self.forward_boundary

    # -- persistence -------------------------------------------------------

    def to_snapshot(self) -> "dict[str, Any]":
        """The manifest/system-of-record form: ISO-8601 UTC strings only.

        RULES §1: "Each tribute's manifest snapshots its exact holdout dates
        at entry." This dict IS that snapshot.
        """
        return {
            "district": self.district,
            "registered_at": _iso(self.registered_at),
            "forward_boundary": _iso(self.forward_boundary) if self.forward_boundary else None,
            "locked_intervals": [
                {"start": _iso(s), "end": _iso(e)} for s, e in self.locked_intervals
            ],
            "rule": self.rule,
        }

    @classmethod
    def from_snapshot(cls, snapshot: Mapping[str, Any]) -> "HoldoutBoundary":
        """Rebuild a boundary written by :meth:`to_snapshot`.

        Every parse failure raises rather than defaulting: a snapshot we
        cannot read is a holdout we cannot enforce, and continuing without one
        is precisely the failure this module exists to prevent.
        """
        if not isinstance(snapshot, Mapping):
            raise HoldoutReachError(
                f"holdout snapshot must be a mapping, got {type(snapshot).__name__}; "
                "refusing to proceed without an enforceable boundary"
            )
        missing = [k for k in ("district", "registered_at") if not snapshot.get(k)]
        if missing:
            raise HoldoutReachError(
                f"holdout snapshot is missing {missing}; refusing to proceed without "
                "an enforceable boundary (RULES §1)"
            )
        forward = snapshot.get("forward_boundary")
        intervals = tuple(
            (_require_utc("locked start", iv["start"]), _require_utc("locked end", iv["end"]))
            for iv in snapshot.get("locked_intervals") or ()
        )
        return cls(
            district=str(snapshot["district"]),
            registered_at=_require_utc("registered_at", snapshot["registered_at"]),
            forward_boundary=_require_utc("forward_boundary", forward) if forward else None,
            locked_intervals=intervals,
            rule=str(snapshot.get("rule") or "RULES §1"),
        )


def _iso(ts: pd.Timestamp) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").isoformat()


def crystallize(
    district: str,
    registered_at: Any,
    *,
    historical_window: Optional[Sequence[Any]] = None,
) -> HoldoutBoundary:
    """Compute a tribute's holdout dates at registration, per RULES §1.

    ``historical_window`` is the ``(start, end)`` of any *pre-recording*
    historical window the tribute intends to use (D1 only). Its most recent
    20% is additionally locked — the fraction is fixed here rather than
    passed in, because a caller who could choose it could choose zero.

    Called exactly once per tribute, by the registrar, at the moment of
    registration. Re-running it later with a later ``registered_at`` would
    move a locked boundary, which is why nothing but registration calls it and
    why the result is snapshotted rather than recomputed at read time.
    """
    if district not in DISTRICTS:
        raise ValueError(f"unknown district {district!r}; expected one of {DISTRICTS}")
    registered_at = _require_utc("registered_at", registered_at)

    locked: "list[Tuple[pd.Timestamp, pd.Timestamp]]" = []
    forward: Optional[pd.Timestamp] = None

    if district in ("D1", "D3"):
        # "all market data recorded after a tribute's registration timestamp
        # is that tribute's holdout" (D1); D3 contracts resolving after
        # registration are natively OOS — the same instant governs both.
        forward = registered_at
    if district == "D2":
        locked.append((D2_HOLDOUT_START, D2_HOLDOUT_END))

    if historical_window is not None:
        if district != "D1":
            raise ValueError(
                "the historical-window clause of RULES §1 is written for D1 "
                f"(pre-recording windows); got district {district!r}"
            )
        h_start = _require_utc("historical_window[0]", historical_window[0])
        h_end = _require_utc("historical_window[1]", historical_window[1])
        if h_end <= h_start:
            raise ValueError(f"historical window ends before it starts: {h_start} .. {h_end}")
        span = h_end - h_start
        locked_start = h_end - span * D1_HISTORICAL_LOCKED_FRACTION
        locked.append((locked_start, h_end))

    return HoldoutBoundary(
        district=district,
        registered_at=registered_at,
        forward_boundary=forward,
        locked_intervals=tuple(locked),
    )


def boundary_from_manifest(frontmatter: Mapping[str, Any]) -> HoldoutBoundary:
    """The crystallized boundary carried by a registered tribute's manifest.

    Raises :class:`HoldoutReachError` when the manifest carries no snapshot —
    an unregistered (or hand-edited) manifest cannot be read against, and the
    honest response is to refuse rather than to invent a boundary.
    """
    snapshot = frontmatter.get(MANIFEST_KEY) if isinstance(frontmatter, Mapping) else None
    if not snapshot:
        raise HoldoutReachError(
            f"this manifest carries no {MANIFEST_KEY!r}: its holdout dates were never "
            "crystallized, so no reader can enforce them. Register the tribute "
            "(intake) before loading data for it (RULES §1)."
        )
    return HoldoutBoundary.from_snapshot(snapshot)
