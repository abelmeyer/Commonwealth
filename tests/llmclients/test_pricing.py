"""Sticker-rate cost estimation."""
from __future__ import annotations

from decimal import Decimal

from llmclients.pricing import estimate_cost_usd


def test_known_model_prices_input_and_output_separately():
    cost = estimate_cost_usd("claude-haiku-4-5", input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost == Decimal("1.00") + Decimal("5.00")


def test_zero_tokens_costs_nothing():
    assert estimate_cost_usd("claude-opus-5", 0, 0) == Decimal("0")


def test_unknown_model_returns_zero_rather_than_raising():
    assert estimate_cost_usd("some-future-model-not-in-the-table", 1_000_000, 1_000_000) == Decimal("0")


def test_fractional_token_counts_scale_linearly():
    cost = estimate_cost_usd("claude-sonnet-5", input_tokens=500_000, output_tokens=0)
    assert cost == Decimal("1.50")


def test_has_price_distinguishes_priced_from_unpriced_models():
    from llmclients.pricing import has_price

    assert has_price("claude-haiku-4-5") is True
    assert has_price("free-tier/some-open-model") is False
