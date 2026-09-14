"""Sticker (list) USD-per-token pricing for the spend counter (ledger.py).

Not a source of truth for billing — the ledger already documents its own
entries as estimates ("Amounts are estimates unless marked invoiced",
ledger/README.md) and this table does not model promotional/intro pricing
or negotiated rates. It exists so every ``complete()`` call can write a
reasonable estimate without a human doing the arithmetic by hand.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Dict, Tuple

# USD per million tokens: (input, output). Sticker rates, claude-api skill
# pricing table, cached 2026-06-24.
_PRICING_PER_MTOK: Dict[str, Tuple[Decimal, Decimal]] = {
    "claude-haiku-4-5": (Decimal("1.00"), Decimal("5.00")),
    "claude-sonnet-5": (Decimal("3.00"), Decimal("15.00")),
    "claude-opus-5": (Decimal("5.00"), Decimal("25.00")),
    "claude-fable-5": (Decimal("10.00"), Decimal("50.00")),
    "claude-mythos-5": (Decimal("10.00"), Decimal("50.00")),
}

_TOKENS_PER_MTOK = Decimal(1_000_000)


def has_price(model: str) -> bool:
    """Whether ``model`` has a sticker rate in this table.

    The router adapter asks this BEFORE :func:`estimate_cost_usd` so an
    unpriced model can be recorded as ``unknown`` instead of the ``0`` that
    function returns — an unknown cost must never read as free.
    """
    return model in _PRICING_PER_MTOK


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    """Best-effort USD cost for one completion.

    Returns ``0`` for a model this table does not recognize (e.g. a config
    override pointing at a model released after this table was last
    updated) rather than raising — an unpriced model must never block spend
    recording, and spend recording must never block the completion it is
    costing.
    """
    prices = _PRICING_PER_MTOK.get(model)
    if prices is None:
        return Decimal("0")
    input_price, output_price = prices
    return (Decimal(input_tokens) * input_price + Decimal(output_tokens) * output_price) / _TOKENS_PER_MTOK
