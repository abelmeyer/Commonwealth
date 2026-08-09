"""The Millennium-style drawdown ladder (SPEC §11, deliverable 3).

SPEC §11, verbatim: "Millennium-style drawdown ladder: −5% pod DD → allocation
halved; −8% → benched."

Three things have to be decided precisely before that sentence is code, and all
three are decided here, in the open, because each one moves capital.

**1. Which drawdown?** Current drawdown from the running high-water mark, as of
the latest live mark (:meth:`~allocator.performance.LiveTrackRecord.current_drawdown`),
not the worst drawdown ever recorded. A pod benched on its all-time-worst day
could never return to full size no matter how it recovered, which is a
permanent-death rule, not a risk ladder. The consequence — that a pod which
falls to −8% and then makes a new equity high is un-benched automatically, by
arithmetic, with no human in the loop — is a real capital-policy question that
SPEC §11 does not settle. It is flagged for the operator rather than decided
here; :func:`apply_ladder` is a pure function of today's drawdown, which is the
literal reading of the SPEC, and stickiness can be layered on top without
touching this module if the operator wants it.

**2. Boundaries are inclusive.** Exactly −5% is halved; exactly −8% is benched.
"−5% → halved" reads as a threshold reached, not exceeded, and the conservative
direction (act at the boundary rather than one tick past it) is the correct
default for a risk control.

**3. Freed capital goes to cash, and is NOT redistributed.** This is the
consequential choice. If a benched pod's weight were renormalised away across
the survivors, "benched" would mean "the other pods lever up" and total
portfolio risk would be *unchanged* by a rule whose entire purpose is to cut
risk after losses. The Millennium rule takes money off the table. So the ladder
runs last in the pipeline and its output deliberately sums to less than 1, with
the remainder reported as :attr:`LadderOutcome.cash_weight`.

**Float boundaries.** Drawdowns arrive as floats computed from an equity curve,
so a value that is mathematically exactly −0.05 can land at −0.050000000000000003
or −0.049999999999999996 depending on the path. Comparing raw floats would make
the rung depend on rounding noise twelve digits down. Drawdowns are therefore
quantised to :data:`LADDER_PRECISION` = 9 decimal places (a ten-thousandth of a
basis point) before comparison. This is far finer than any real allocation
decision and coarser than float noise, and it errs conservatively: a drawdown a
hair *better* than a rung, within 5e-10, snaps down onto it and triggers the
control early rather than late.
"""
from __future__ import annotations

import math
from enum import Enum
from typing import Dict, Mapping, Tuple

from allocator.errors import PolicyError

#: Reaching this drawdown halves the pod's allocation (inclusive).
HALVE_THRESHOLD = -0.05
#: Reaching this drawdown benches the pod entirely (inclusive).
BENCH_THRESHOLD = -0.08
#: Decimal places the drawdown is quantised to before rung comparison.
LADDER_PRECISION = 9


class LadderRung(str, Enum):
    """Where a pod sits on the ladder. ``str`` mixin so records serialise plainly."""

    FULL = "full"
    HALVED = "halved"
    BENCHED = "benched"


#: The multiplier each rung applies to a pod's pre-ladder weight.
RUNG_MULTIPLIERS: "Mapping[LadderRung, float]" = {
    LadderRung.FULL: 1.0,
    LadderRung.HALVED: 0.5,
    LadderRung.BENCHED: 0.0,
}


def quantise_drawdown(drawdown: float) -> float:
    """Snap a drawdown to :data:`LADDER_PRECISION` decimals for rung comparison."""
    try:
        value = float(drawdown)
    except (TypeError, ValueError) as exc:
        raise PolicyError(f"drawdown must be a real number, got {drawdown!r}") from exc
    if not math.isfinite(value):
        raise PolicyError(f"drawdown must be finite, got {drawdown!r}")
    if value > 0.0:
        raise PolicyError(
            f"drawdown must be non-positive (0.0 at a new high-water mark), got {value!r}; "
            "a positive value means the caller passed a return, not a drawdown"
        )
    if value < -1.0:
        raise PolicyError(
            f"drawdown {value!r} is worse than -100%; the pod cannot have lost more than "
            "its capital, so this is a reconciliation failure upstream"
        )
    return round(value, LADDER_PRECISION)


def ladder_rung(drawdown: float) -> LadderRung:
    """The rung a pod at ``drawdown`` sits on. Pure, total, and exact."""
    quantised = quantise_drawdown(drawdown)
    if quantised <= BENCH_THRESHOLD:
        return LadderRung.BENCHED
    if quantised <= HALVE_THRESHOLD:
        return LadderRung.HALVED
    return LadderRung.FULL


def ladder_multiplier(drawdown: float) -> float:
    """The weight multiplier for a pod at ``drawdown``: 1.0, 0.5 or 0.0."""
    return RUNG_MULTIPLIERS[ladder_rung(drawdown)]


class LadderOutcome:
    """The result of applying the ladder: post-ladder weights plus what it cost.

    ``weights`` and ``cash_weight`` together sum to the pre-ladder total (1.0
    when the ladder runs at the end of the standard pipeline).
    """

    __slots__ = ("weights", "cash_weight", "rungs", "released_weight", "quantised_drawdowns")

    def __init__(
        self,
        weights: "Mapping[str, float]",
        cash_weight: float,
        rungs: "Mapping[str, LadderRung]",
        released_weight: float,
        quantised_drawdowns: "Mapping[str, float]",
    ) -> None:
        self.weights = dict(weights)
        self.cash_weight = cash_weight
        self.rungs = dict(rungs)
        self.released_weight = released_weight
        self.quantised_drawdowns = dict(quantised_drawdowns)

    @property
    def benched(self) -> "Tuple[str, ...]":
        return tuple(sorted(p for p, r in self.rungs.items() if r is LadderRung.BENCHED))

    @property
    def halved(self) -> "Tuple[str, ...]":
        return tuple(sorted(p for p, r in self.rungs.items() if r is LadderRung.HALVED))

    def __repr__(self) -> str:
        return (
            f"LadderOutcome(cash_weight={self.cash_weight!r}, benched={self.benched!r}, "
            f"halved={self.halved!r})"
        )


def apply_ladder(
    weights: "Mapping[str, float]", drawdowns: "Mapping[str, float]"
) -> LadderOutcome:
    """Apply the ladder to pre-ladder weights, releasing cut capital to cash.

    Every pod in ``weights`` must have a drawdown in ``drawdowns`` and vice
    versa. A missing drawdown is an error, never an assumed 0.0: the one thing
    worse than benching a healthy pod is failing to bench a losing one because
    its data did not arrive.
    """
    pods = set(weights)
    measured = set(drawdowns)
    if pods != measured:
        missing = sorted(pods - measured)
        extra = sorted(measured - pods)
        raise PolicyError(
            "ladder needs exactly one drawdown per weighted pod; "
            f"missing drawdowns for {missing}, drawdowns for unweighted pods {extra}"
        )

    for pod, weight in weights.items():
        value = float(weight)
        if not math.isfinite(value):
            raise PolicyError(f"pod {pod!r} has a non-finite weight {weight!r}")
        if value < 0.0:
            raise PolicyError(
                f"pod {pod!r} has a negative weight {weight!r}; this allocator is long-only"
            )

    pre_ladder_total = float(sum(float(w) for w in weights.values()))

    rungs: "Dict[str, LadderRung]" = {}
    quantised: "Dict[str, float]" = {}
    new_weights: "Dict[str, float]" = {}
    for pod in sorted(weights):
        quantised[pod] = quantise_drawdown(drawdowns[pod])
        rung = ladder_rung(drawdowns[pod])
        rungs[pod] = rung
        new_weights[pod] = float(weights[pod]) * RUNG_MULTIPLIERS[rung]

    allocated = float(sum(new_weights.values()))
    released = pre_ladder_total - allocated
    return LadderOutcome(
        weights=new_weights,
        cash_weight=released,
        rungs=rungs,
        released_weight=released,
        quantised_drawdowns=quantised,
    )
