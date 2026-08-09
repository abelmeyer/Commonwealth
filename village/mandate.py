"""Primitive 1 — the mandate: a per-pod limit file the system cannot exceed.

SPEC §12 / D-030: "a user-committed **mandate** the system cannot exceed —
symbol universe, max order size, max exposure, max leverage, daily cap —
loaded at start and checked on every order."

The mandate is a declaration by a human, committed to disk, that a given pod
may trade *these* instruments in *these* sizes and no others. It is the outer
boundary; the account-wide risk limits (:mod:`village.limits`) are the inner
one, and the pre-trade gate enforces whichever binds tighter.

Three properties this module exists to guarantee:

1. **A mandate that does not parse is not a mandate.** Every failure path
   raises :class:`~village.errors.MandateError`. There is no code path that
   returns a partially-populated, defaulted, or empty mandate — see
   :mod:`village._load` for why a default value in a limits file is a
   default-open.
2. **Every field is required.** Adding a field here is a breaking change for
   existing mandate files, and it should be: an operator whose file predates
   ``max_net_notional`` must state a net limit, not inherit a guess.
3. **Loading is cheap enough to redo on every order.** The gate re-reads the
   file per call rather than caching the startup copy, so a mandate that is
   deleted, truncated or corrupted mid-session stops trading on the next order
   instead of at the next restart. See :mod:`village.gate`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple, Union

from village._load import (
    check_keys,
    non_empty_string,
    positive_number,
    read_mapping,
    string_tuple,
)
from village.errors import MandateError

MANDATE_FIELDS = (
    "pod_id",
    "instruments",
    "max_order_size",
    "max_order_notional",
    "max_position",
    "max_gross_notional",
    "max_net_notional",
    "max_daily_loss",
)


@dataclass(frozen=True)
class Mandate:
    """One pod's committed trading boundary.

    * ``instruments`` — the symbol universe. Anything not listed is denied,
      including instruments the pod already holds a position in.
    * ``max_order_size`` — largest single-order quantity, in instrument units.
    * ``max_order_notional`` — largest single-order notional (quantity × price).
    * ``max_position`` — largest absolute position per instrument, in units.
    * ``max_gross_notional`` — largest sum of |position| × mark across the pod.
    * ``max_net_notional`` — largest absolute signed exposure across the pod.
    * ``max_daily_loss`` — positive magnitude; the pod is halted once realised
      P&L for the day is at or below ``-max_daily_loss``.
    """

    pod_id: str
    instruments: "Tuple[str, ...]"
    max_order_size: float
    max_order_notional: float
    max_position: float
    max_gross_notional: float
    max_net_notional: float
    max_daily_loss: float
    source_path: str = ""

    def covers(self, instrument: str) -> bool:
        return instrument in self.instruments


def load_mandate(path: Union[str, Path]) -> Mandate:
    """Load and fully validate the mandate at *path*.

    Raises :class:`~village.errors.MandateError` — carrying every error found,
    not just the first — if the file is missing, unreadable, oversized, not
    UTF-8, not YAML, not a mapping, empty, missing a field, carrying an unknown
    field, or holding a value that is not a finite positive number / non-empty
    string / non-empty unique string list.
    """
    mapping, errors = read_mapping(path)
    if errors:
        raise MandateError(path, errors)

    errors = check_keys(mapping, MANDATE_FIELDS)

    pod_id = non_empty_string(mapping, "pod_id", errors)
    instruments = string_tuple(mapping, "instruments", errors)
    max_order_size = positive_number(mapping, "max_order_size", errors)
    max_order_notional = positive_number(mapping, "max_order_notional", errors)
    max_position = positive_number(mapping, "max_position", errors)
    max_gross_notional = positive_number(mapping, "max_gross_notional", errors)
    max_net_notional = positive_number(mapping, "max_net_notional", errors)
    max_daily_loss = positive_number(mapping, "max_daily_loss", errors)

    # Internal coherence. Each of these would parse fine field-by-field while
    # describing a boundary that cannot be honoured, and the gate should never
    # be the place where an incoherent mandate first shows up.
    if math.isfinite(max_order_size) and math.isfinite(max_position):
        if max_order_size > max_position:
            errors.append(
                f"max_order_size ({max_order_size}) exceeds max_position "
                f"({max_position}): a single order could not be placed without "
                "breaching the position limit"
            )
    if math.isfinite(max_net_notional) and math.isfinite(max_gross_notional):
        if max_net_notional > max_gross_notional:
            errors.append(
                f"max_net_notional ({max_net_notional}) exceeds max_gross_notional "
                f"({max_gross_notional}): net exposure can never exceed gross"
            )
    if math.isfinite(max_order_notional) and math.isfinite(max_gross_notional):
        if max_order_notional > max_gross_notional:
            errors.append(
                f"max_order_notional ({max_order_notional}) exceeds "
                f"max_gross_notional ({max_gross_notional})"
            )

    if errors:
        raise MandateError(path, errors)

    return Mandate(
        pod_id=pod_id,
        instruments=instruments,
        max_order_size=max_order_size,
        max_order_notional=max_order_notional,
        max_position=max_position,
        max_gross_notional=max_gross_notional,
        max_net_notional=max_net_notional,
        max_daily_loss=max_daily_loss,
        source_path=str(path),
    )
