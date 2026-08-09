"""Execution-layer exceptions.

There are very few of these on purpose. The adapter's public entry point never
raises — an order that cannot be judged, simulated or recorded comes back as a
*rejected acknowledgement*, for exactly the reason ``village.gate`` gives: a
caller that wraps execution in ``try/except`` and reads "no exception" as "no
objection" is a real pattern in trading systems, and there must be nothing here
for such a caller to catch.

These exceptions therefore exist for the *collaborators* (book sources,
position books) to signal failure inwards, where the adapter converts them into
a recorded rejection.
"""
from __future__ import annotations


class ExecutionError(Exception):
    """Base class for every execution-layer failure."""


class BookUnavailable(ExecutionError):
    """No usable book for this instrument at this time.

    Raised rather than returning an empty book: an empty book and a missing
    book are different facts, and only one of them is a market with no
    liquidity. Conflating them would let a missing data feed read as "nothing
    filled, nothing wrong".
    """


class PositionBookError(ExecutionError):
    """The position book was asked for something it cannot honestly answer."""
