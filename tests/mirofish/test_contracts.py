"""The economic-only door (SPEC §4) and the value types behind it.

D3 is economic/financial contracts only — sports event contracts are excluded
for state-law reasons, not taste, so the exclusion has to be a wall rather than
a convention. These tests check all three layers of it, including the one that
matters most: the allowlist is read from the recorder's own config, so the
forecast harness and the poller cannot drift apart about what D3 is.
"""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from mirofish import BaseRate, Category, ContractRef, Forecast, NonEconomicContract, Outcome
from mirofish.contracts import D3_UNIVERSE_CONFIG, economic_universe, series_of
from tests.mirofish.fixtures import CPI_TICKER


def test_the_allowlist_is_the_recorders_own_universe_file():
    """Not a copy of it — the same file the D3 poller reads."""
    assert D3_UNIVERSE_CONFIG.exists(), "config/d3_universe.yaml is the source of truth"
    universe = economic_universe()
    assert "KXCPIYOY" in universe and "KXFED" in universe
    assert universe == {s.upper() for s in universe}


def test_a_series_outside_the_universe_is_refused():
    with pytest.raises(NonEconomicContract) as excinfo:
        ContractRef("KXNBAFINALS-26JUN-BOS", "Will Boston win the title?", Category.MACRO_OTHER)
    assert "not in the D3 economic universe" in str(excinfo.value)


def test_sports_vocabulary_is_refused_even_from_an_allowed_series():
    """Defence in depth: a mislabelled contract that clears the allowlist.

    The allowlist is the constraint; this is the backstop for the case where a
    permitted series is somehow carrying a sports question.
    """
    with pytest.raises(NonEconomicContract) as excinfo:
        ContractRef(
            CPI_TICKER,
            "Will the Super Bowl winner be announced before the CPI print?",
            Category.MACRO_OTHER,
        )
    assert "sports vocabulary" in str(excinfo.value)


def test_the_sports_denylist_does_not_fire_on_ordinary_economic_language():
    """A backstop that rejects real CPI questions would be worse than none."""
    for question in (
        "Will CPI year-over-year print above 3.2%?",
        "Will nonfarm payrolls exceed 150k?",
        "Will the Fed hold the target rate at 4.50% in September?",
        "Will core goods inflation turn negative?",
    ):
        ContractRef(CPI_TICKER, question, Category.INFLATION)


def test_there_is_no_sports_category_to_choose():
    """The strongest of the three layers: it cannot be expressed."""
    assert not any("sport" in member.value.lower() for member in Category)


def test_an_injected_allowlist_overrides_the_config_for_testing_only():
    contract = ContractRef(
        "XYZ-26AUG-T1", "Will the widget index rise?", Category.MACRO_OTHER,
        allowed_series=("XYZ",),
    )
    assert contract.series == "XYZ"
    # The allowlist is not part of the contract's identity once validated.
    assert contract.allowed_series is None


def test_a_missing_config_refuses_everything(tmp_path):
    """Fail-closed: a harness that cannot find its universe admits nothing.

    The alternative — treating an unreadable config as "no restriction" — would
    accept exactly the contracts the config exists to exclude, at exactly the
    moment nobody is watching.
    """
    assert economic_universe(tmp_path / "nope.yaml") == frozenset()


def test_series_parsing():
    assert series_of("KXCPIYOY-26AUG-T3.2") == "KXCPIYOY"
    assert series_of("  kxfed-26sep-t4.50 ") == "KXFED"


def test_a_contract_needs_its_question_text():
    with pytest.raises(NonEconomicContract):
        ContractRef(CPI_TICKER, "   ", Category.INFLATION)


def test_contracts_and_forecasts_are_frozen():
    contract = ContractRef(CPI_TICKER, "Will CPI print above 3.2%?", Category.INFLATION)
    with pytest.raises(FrozenInstanceError):
        contract.event_ticker = "KXFED-26SEP-T4.50"  # type: ignore[misc]


def test_a_forecast_must_carry_reasoning():
    with pytest.raises(ValueError):
        Forecast(probability=0.6, rationale="")


@pytest.mark.parametrize("probability", [-0.01, 1.01, 2.0])
def test_a_forecast_probability_must_be_a_probability(probability):
    with pytest.raises(ValueError):
        Forecast(probability=probability, rationale="because")


def test_a_base_rate_must_carry_its_provenance():
    """An unattributed base rate can be chosen after the outcome is known."""
    with pytest.raises(ValueError):
        BaseRate(probability=0.4, source="", method="frequency")
    with pytest.raises(ValueError):
        BaseRate(probability=0.4, source="FRED", method="  ")


def test_a_voided_contract_has_no_outcome_indicator():
    """Scoring VOID as NO would silently reward every forecast that said no."""
    assert Outcome.YES.indicator == 1
    assert Outcome.NO.indicator == 0
    with pytest.raises(ValueError):
        Outcome.VOID.indicator
