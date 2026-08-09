"""The deterministic lookahead floor: the two-timestamp rule, checked in code.

SPEC §8 step 1 asks a cheap model whether a tribute has a lookahead problem.
That question has a mechanical part and a judgment part, and they should not
share a failure mode. The judgment part — "is this feature *conceptually*
using information it could not have had?" — is what the model is for. The
mechanical part is arithmetic: a row whose ``known_ts`` precedes its
``event_ts`` claims to have been known before it happened, and no reading of
any manifest makes that acceptable.

So this module checks the arithmetic before the model is asked anything, for
the same reason ``prosecutor.charges`` builds its charges before calling an
LLM: a check that only fires when a model is available, cooperative and
unpersuaded is not a check. A violation found here is *confirmed* lookahead
in the sense SPEC §9 uses the word, and the funnel treats it as permanent
death without consulting anyone.

Scope: this reads frames the caller already assembled (synthetic fixtures or
recorder output). It opens no file, loads no market data of its own, and has
no notion of the locked holdout.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

import pandas as pd

from cornucopia.recorder import schemas as S


@dataclass(frozen=True)
class ChannelIntegrity:
    """The two-timestamp audit of one channel's frame."""

    channel: str
    n_rows: int
    n_violations: int  # rows with known_ts < event_ts
    n_missing_timestamps: int  # rows with a null in either timestamp column
    first_violation_index: int = -1  # -1 when there is none

    @property
    def passed(self) -> bool:
        return self.n_violations == 0 and self.n_missing_timestamps == 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "channel": self.channel,
            "n_rows": self.n_rows,
            "n_violations": self.n_violations,
            "n_missing_timestamps": self.n_missing_timestamps,
            "first_violation_index": self.first_violation_index,
            "passed": self.passed,
        }


@dataclass(frozen=True)
class IntegrityReport:
    """The whole data door: every channel the sweep is about to replay."""

    channels: Tuple[ChannelIntegrity, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "channels", tuple(self.channels))

    @property
    def n_violations(self) -> int:
        return sum(c.n_violations for c in self.channels)

    @property
    def n_missing_timestamps(self) -> int:
        return sum(c.n_missing_timestamps for c in self.channels)

    @property
    def n_rows(self) -> int:
        return sum(c.n_rows for c in self.channels)

    @property
    def passed(self) -> bool:
        """True only if every channel is clean.

        Fail-closed and deliberately not "no violations found": a report
        built over zero channels is not evidence of anything, and
        :func:`check_frames` refuses to build one.
        """
        return bool(self.channels) and all(c.passed for c in self.channels)

    @property
    def offending_channels(self) -> Tuple[str, ...]:
        return tuple(c.channel for c in self.channels if not c.passed)

    def summary(self) -> str:
        if self.passed:
            return (
                f"two-timestamp rule holds on all {self.n_rows} rows across "
                f"{len(self.channels)} channel(s): known_ts >= event_ts everywhere"
            )
        parts = []
        if self.n_violations:
            parts.append(
                f"{self.n_violations} row(s) with known_ts < event_ts "
                f"(known before they happened)"
            )
        if self.n_missing_timestamps:
            parts.append(f"{self.n_missing_timestamps} row(s) missing a timestamp")
        return (
            "two-timestamp rule VIOLATED in "
            f"{list(self.offending_channels)}: " + "; ".join(parts)
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "n_rows": self.n_rows,
            "n_violations": self.n_violations,
            "n_missing_timestamps": self.n_missing_timestamps,
            "offending_channels": list(self.offending_channels),
            "summary": self.summary(),
            "channels": [c.to_dict() for c in self.channels],
        }


def check_frame(channel: str, frame: pd.DataFrame) -> ChannelIntegrity:
    """Audit one channel's frame against the two-timestamp rule."""
    for column in (S.EVENT_TS, S.KNOWN_TS):
        if column not in frame.columns:
            raise ValueError(
                f"channel {channel!r} frame has no {column!r} column — the "
                "two-timestamp rule cannot be checked on it, and an unchecked "
                "frame is not a clean one"
            )
    event_ts = frame[S.EVENT_TS]
    known_ts = frame[S.KNOWN_TS]
    missing = (event_ts.isna() | known_ts.isna()).to_numpy()
    # Only rows with both timestamps present can be compared; rows missing one
    # are counted separately and are just as disqualifying.
    comparable = ~missing
    violations = comparable.copy()
    violations[comparable] = (known_ts[comparable] < event_ts[comparable]).to_numpy()

    first = int(violations.argmax()) if violations.any() else -1
    return ChannelIntegrity(
        channel=channel,
        n_rows=int(len(frame)),
        n_violations=int(violations.sum()),
        n_missing_timestamps=int(missing.sum()),
        first_violation_index=first,
    )


def check_frames(frames: Mapping[str, pd.DataFrame]) -> IntegrityReport:
    """Audit every channel the sweep is about to replay.

    Raises ``ValueError`` on an empty mapping rather than returning a vacuous
    pass: "we checked nothing and found nothing wrong" is the one report this
    module must never produce.
    """
    if not frames:
        raise ValueError(
            "no frames to check — a data-integrity report over zero channels "
            "would pass vacuously, which is worse than not running one"
        )
    return IntegrityReport(
        channels=tuple(check_frame(name, frame) for name, frame in frames.items())
    )
