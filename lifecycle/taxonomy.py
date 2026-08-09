"""The permanent-death vs conditional-death taxonomy (SPEC §9).

SPEC §9, verbatim:

* **Permanent death → Graveyard (never revived):** lookahead/leakage
  confirmed; no coherent mechanism; failed locked holdout; PBO > 0.5;
  fabricated/irreproducible results.
* **Conditional death → Cryochamber (frozen with predicates):** costs
  exceed edge at current fee tier/spreads; wrong regime; capacity below
  minimum viable; insufficient data for significance; venue/structural
  condition (e.g. funding inverted).

The manifest ``death.cause`` field (SPEC §7) uses a slightly coarser enum
(``lookahead|no_mechanism|failed_holdout|pbo|leakage|other``). This module's
``GRAVEYARD_CAUSES`` is the manifest enum plus ``irreproducible`` broken out
on its own, since SPEC §9 names it as a distinct kill reason and folding it
into the manifest's ``other`` catch-all would make the taxonomy untestable
as its own category. ``other`` stays as an escape hatch for a cause the
pre-registered list does not anticipate — it is not itself a taxonomy
category.
"""
from __future__ import annotations

GRAVEYARD_CAUSES = frozenset({
    "lookahead",
    "leakage",
    "no_mechanism",
    "failed_holdout",
    "pbo",
    "irreproducible",
    "shadow_refuted",
    "other",
})

CRYOCHAMBER_CAUSES = frozenset({
    "costs_exceed_edge",
    "wrong_regime",
    "capacity_below_minimum",
    "insufficient_data",
    "structural",
})


class UnknownCauseError(ValueError):
    """Raised for a death/freeze cause outside its taxonomy."""


def validate_graveyard_cause(cause: str) -> None:
    if cause not in GRAVEYARD_CAUSES:
        raise UnknownCauseError(
            f"unknown Graveyard cause {cause!r}; expected one of {sorted(GRAVEYARD_CAUSES)}"
        )


def validate_cryochamber_reason(reason: str) -> None:
    if reason not in CRYOCHAMBER_CAUSES:
        raise UnknownCauseError(
            f"unknown Cryochamber reason {reason!r}; expected one of {sorted(CRYOCHAMBER_CAUSES)}"
        )
