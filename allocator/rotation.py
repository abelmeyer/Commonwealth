"""Regime rotation per the RULES §5 tilt table, with hysteresis (SPEC §11, Track BB).

RULES.md §5 ("Regime tilt table (allocator; applies with hysteresis)"),
verbatim including its own caveat:

    Regime label from the Observatory must persist ≥ 5 trading days before any
    tilt; structural rotations ≤ 1 per 2 weeks. ⟦Numbers finalized at Phase 7
    start via amendment; placeholders:⟧

    | Regime                 | Gross | Family tilts                  |
    |------------------------|-------|-------------------------------|
    | Risk-on / low vol      | 100%  | neutral                       |
    | Stress / deleveraging  | 60%   | carry −50%, reversal +25%     |
    | Chop / low trend       | 85%   | momentum −30%                 |

:mod:`allocator.regime` ships the hysteresis state machine (Track AB,
interface-only); this module ships the TABLE — and the table has two parts the
pod-keyed :class:`~allocator.regime.RegimeTiltTable` cannot represent:

* **Gross is absolute.** "Stress → 60% gross" means the whole book shrinks to
  60% and the released 40% goes to CASH. It must not be renormalised away —
  renormalising would keep the book fully invested through a deleveraging
  regime, which inverts the row's entire purpose. So gross applies as its own
  pipeline stage (``regime_gross``), after the relative tilts and before the
  drawdown ladder, and like the ladder it releases weight rather than
  redistributing it.
* **Tilts are keyed by strategy FAMILY, not by pod.** "carry −50%" cuts every
  carry pod. The caller therefore supplies a pod → family map (the family is
  declared in each tribute's manifest, SPEC §7), and the map must cover every
  allocated pod — a pod with no declared family would otherwise be silently
  exempt from the cut aimed at it.

**Pre-registration.** The numbers above are RULES §5's own placeholders,
binding until the Phase 7 amendment replaces them. :func:`rules_rotation_table`
encodes them with a ``preregistration_ref`` naming the RULES section; a
:class:`RotationTable` with any non-neutral entry and no reference raises,
exactly like :class:`~allocator.regime.RegimeTiltTable`.

**Hysteresis is the same gate, not a second one.** The table only ever applies
through a :class:`~allocator.regime.RegimeDecision` produced by
:func:`~allocator.regime.resolve_regime` — persistence ≥ 5 days, ≤ 1 rotation
per 14 — so an oscillating Observatory label cannot flip the book. The
simulated flip test (``tests/allocator/test_rotation.py``) is the acceptance:
a boundary-oscillating signal never rotates; a sustained change rotates
exactly once.

:func:`simulate_rotation` is the state walker both the flip test and live use
drive: it feeds a label history through the gate one day at a time, carrying
``(current_regime, last_rotation_on)`` forward — the two pieces of caller-held
state :func:`resolve_regime` is pure over.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Dict, Mapping, Optional, Sequence, Tuple

from allocator.errors import PolicyError, PreRegistrationError
from allocator.regime import (
    HysteresisPolicy,
    RegimeDecision,
    RegimeObservation,
    resolve_regime,
)

#: Canonical labels for the three RULES §5 rows. The Observatory owns its own
#: vocabulary (SPEC §13); mapping its labels onto these three is a
#: pre-registered wiring decision that happens OUTSIDE this package — the
#: allocator applies the table to whatever labels it is handed and stays
#: neutral on labels the table does not name.
REGIME_RISK_ON_LOW_VOL = "risk_on_low_vol"
REGIME_STRESS_DELEVERAGING = "stress_deleveraging"
REGIME_CHOP_LOW_TREND = "chop_low_trend"

#: Strategy families named by the RULES §5 tilt column (manifest ``family``
#: values, SPEC §7).
FAMILY_CARRY = "carry"
FAMILY_REVERSAL = "reversal"
FAMILY_MOMENTUM = "momentum"


class RotationRow:
    """One regime row of the table: an absolute gross plus relative family tilts."""

    __slots__ = ("gross", "family_tilts")

    def __init__(self, gross: float, family_tilts: "Optional[Mapping[str, float]]" = None) -> None:
        g = float(gross)
        if not math.isfinite(g) or not 0.0 < g <= 1.0:
            raise PolicyError(
                f"gross must lie in (0, 1], got {gross!r}; a gross of 0 would bench the whole "
                "book, which is not a tilt, and a gross above 1 would lever the book, which "
                "no pre-registered row does"
            )
        tilts = {} if family_tilts is None else {
            str(family): float(mult) for family, mult in dict(family_tilts).items()
        }
        for family, mult in tilts.items():
            if not family.strip():
                raise PolicyError("family names must be non-empty strings")
            if not math.isfinite(mult) or mult <= 0.0:
                raise PolicyError(
                    f"tilt for family {family!r} must be a strictly positive finite "
                    f"multiplier, got {mult!r}; zeroing a family is a benching decision "
                    "and belongs to the drawdown ladder"
                )
        object.__setattr__(self, "gross", g)
        object.__setattr__(self, "family_tilts", tilts)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("RotationRow is immutable")

    @property
    def is_neutral(self) -> bool:
        return self.gross == 1.0 and not self.family_tilts

    def __repr__(self) -> str:
        return f"RotationRow(gross={self.gross!r}, family_tilts={self.family_tilts!r})"


class RotationTable:
    """The pre-registered regime → (gross, family tilts) table.

    Any non-neutral content requires a ``preregistration_ref`` naming the
    RULES.md section or amendment that declared it (SPEC §11: "tilt table
    written in RULES.md before going live").
    """

    __slots__ = ("preregistration_ref", "_rows")

    def __init__(
        self,
        preregistration_ref: str,
        rows: "Optional[Mapping[str, RotationRow]]" = None,
    ) -> None:
        table: "Dict[str, RotationRow]" = {}
        for regime, row in ({} if rows is None else dict(rows)).items():
            if not isinstance(regime, str) or not regime.strip():
                raise PolicyError("regime labels must be non-empty strings")
            if type(row) is not RotationRow:
                raise PolicyError(
                    f"rows[{regime!r}] must be a RotationRow, got {type(row).__name__}"
                )
            table[regime.strip()] = row
        has_content = any(not row.is_neutral for row in table.values())
        if has_content and (
            not isinstance(preregistration_ref, str) or not preregistration_ref.strip()
        ):
            raise PreRegistrationError(
                "a rotation table with non-neutral rows requires a preregistration_ref "
                "naming the RULES.md section or amendment that declared it (SPEC §11). "
                "A gross cut or family tilt invented after a drawdown is not a regime model."
            )
        object.__setattr__(self, "preregistration_ref", str(preregistration_ref).strip())
        object.__setattr__(self, "_rows", table)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("RotationTable is immutable")

    @classmethod
    def neutral(cls) -> "RotationTable":
        return cls(preregistration_ref="none: neutral rotation table", rows=None)

    @property
    def is_neutral(self) -> bool:
        return all(row.is_neutral for row in self._rows.values())

    @property
    def regimes(self) -> "Tuple[str, ...]":
        return tuple(sorted(self._rows))

    def row_for(self, regime: "Optional[str]") -> RotationRow:
        """The row for ``regime``; a neutral row for anything the table does not name.

        Same semantics as :meth:`RegimeTiltTable.multipliers_for`: the safe
        response to "we have no pre-registered view on this regime" is to do
        nothing, not to refuse to allocate.
        """
        if regime is not None and regime in self._rows:
            return self._rows[regime]
        return RotationRow(gross=1.0, family_tilts=None)

    def gross_for(self, regime: "Optional[str]") -> float:
        return self.row_for(regime).gross

    def pod_multipliers(
        self,
        regime: "Optional[str]",
        pod_families: "Mapping[str, str]",
        pod_ids: "Sequence[str]",
    ) -> "Dict[str, float]":
        """Per-pod RELATIVE multipliers implied by the regime's family tilts.

        Every pod must have a declared family: a pod missing from
        ``pod_families`` would be silently exempt from a cut aimed at its
        family, so that is an error, never a default. A family the row does
        not tilt gets 1.0 — no pre-registered view means no tilt.
        """
        families = {str(p): str(f) for p, f in dict(pod_families).items()}
        missing = sorted(set(pod_ids) - set(families))
        if missing:
            raise PolicyError(
                f"pods {missing} have no declared strategy family; the RULES §5 tilts are "
                "family-keyed (manifest `family`, SPEC §7), so every allocated pod must "
                "declare one"
            )
        for pod in pod_ids:
            if not families[pod].strip():
                raise PolicyError(f"pod {pod!r} declares an empty family")
        row = self.row_for(regime)
        return {pod: float(row.family_tilts.get(families[pod], 1.0)) for pod in pod_ids}

    def __repr__(self) -> str:
        return (
            f"RotationTable(preregistration_ref={self.preregistration_ref!r}, "
            f"regimes={self.regimes!r}, is_neutral={self.is_neutral})"
        )


def rules_rotation_table() -> RotationTable:
    """The RULES §5 table, exactly as pre-registered (placeholder numbers).

    Row for row against the RULES table: Risk-on / low vol → gross 100%,
    neutral tilts; Stress / deleveraging → gross 60%, carry −50% (×0.50),
    reversal +25% (×1.25); Chop / low trend → gross 85%, momentum −30%
    (×0.70). RULES §5 marks these numbers "finalized at Phase 7 start via
    amendment; placeholders" — until that amendment exists, THESE are the
    pre-registered numbers, and changing them here without a RULES amendment
    would be exactly the silent re-parameterization the table exists to
    prevent. ``tests/allocator/test_rotation.py`` pins every number against
    the RULES text.
    """
    return RotationTable(
        preregistration_ref=(
            "RULES.md §5 'Regime tilt table' (pre-registered placeholders, "
            "pending the Phase 7 amendment)"
        ),
        rows={
            REGIME_RISK_ON_LOW_VOL: RotationRow(gross=1.0, family_tilts=None),
            REGIME_STRESS_DELEVERAGING: RotationRow(
                gross=0.60,
                family_tilts={FAMILY_CARRY: 0.50, FAMILY_REVERSAL: 1.25},
            ),
            REGIME_CHOP_LOW_TREND: RotationRow(
                gross=0.85,
                family_tilts={FAMILY_MOMENTUM: 0.70},
            ),
        },
    )


class RotationStep:
    """One day of the rotation walk: the gate's decision and the carried state."""

    __slots__ = ("as_of", "decision", "regime_before", "regime_after", "last_rotation_on")

    def __init__(
        self,
        as_of: _dt.date,
        decision: RegimeDecision,
        regime_before: "Optional[str]",
        regime_after: "Optional[str]",
        last_rotation_on: "Optional[_dt.date]",
    ) -> None:
        self.as_of = as_of
        self.decision = decision
        self.regime_before = regime_before
        self.regime_after = regime_after
        self.last_rotation_on = last_rotation_on

    @property
    def rotated(self) -> bool:
        return self.decision.rotated

    def __repr__(self) -> str:
        return (
            f"RotationStep(as_of={self.as_of!r}, regime_before={self.regime_before!r}, "
            f"regime_after={self.regime_after!r}, rotated={self.rotated})"
        )


class RotationPath:
    """The full walk: every step, plus the rotations that actually happened."""

    __slots__ = ("steps",)

    def __init__(self, steps: "Tuple[RotationStep, ...]") -> None:
        self.steps = steps

    def rotations(self) -> "Tuple[RotationStep, ...]":
        return tuple(step for step in self.steps if step.rotated)

    @property
    def final_regime(self) -> "Optional[str]":
        return self.steps[-1].regime_after if self.steps else None

    @property
    def final_last_rotation_on(self) -> "Optional[_dt.date]":
        return self.steps[-1].last_rotation_on if self.steps else None

    def __repr__(self) -> str:
        return (
            f"RotationPath(steps={len(self.steps)}, rotations={len(self.rotations())}, "
            f"final_regime={self.final_regime!r})"
        )


def simulate_rotation(
    history: "Sequence[RegimeObservation]",
    policy: "Optional[HysteresisPolicy]" = None,
    initial_regime: "Optional[str]" = None,
    initial_last_rotation_on: "Optional[_dt.date]" = None,
) -> RotationPath:
    """Walk a regime history through the hysteresis gate one observation at a time.

    This is the exact loop a live deployment runs daily, extracted so the flip
    test can drive it over synthetic histories: at each date the gate sees only
    the history up to that date plus the carried ``(current_regime,
    last_rotation_on)`` state, and the state advances only when the gate
    actually rotates. Pure — same history, same initial state, same path.
    """
    observations = tuple(history)
    current = initial_regime
    last_rotation = initial_last_rotation_on
    steps = []
    for idx in range(len(observations)):
        decision = resolve_regime(
            observations[: idx + 1],
            policy=policy,
            current_regime=current,
            last_rotation_on=last_rotation,
        )
        before = current
        if decision.rotated:
            current = decision.effective_regime
            last_rotation = observations[idx].as_of
        steps.append(
            RotationStep(
                as_of=observations[idx].as_of,
                decision=decision,
                regime_before=before,
                regime_after=current,
                last_rotation_on=last_rotation,
            )
        )
    return RotationPath(tuple(steps))
