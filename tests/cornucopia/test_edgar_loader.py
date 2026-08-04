"""D2 EDGAR loader: fetch + normalize + validate, fault-isolated per ticker.

Uses a fake client (canned facts) — no network, no edgartools import.
"""
from __future__ import annotations

from cornucopia.edgar import schemas as S
from cornucopia.edgar.loader import load_fundamentals


def _fact(**overrides):
    fact = {
        "concept": "us-gaap:Assets",
        "taxonomy": "us-gaap",
        "unit": "USD",
        "numeric_value": 100.0,
        "period_end": "2023-12-31",
        "filing_date": "2024-02-05",
        "fiscal_year": 2023,
        "fiscal_period": "FY",
        "form_type": "10-K",
        "accession": "acc-1",
    }
    fact.update(overrides)
    return fact


class FakeClient:
    def __init__(self, by_ticker):
        self.by_ticker = by_ticker

    def fetch_facts(self, ticker):
        entry = self.by_ticker[ticker]
        if isinstance(entry, Exception):
            raise entry
        return entry


def test_two_good_tickers_are_concatenated_and_validated():
    client = FakeClient(
        {
            "AAPL": (320193, [_fact(), _fact(numeric_value=200.0)]),
            "MSFT": (789019, [_fact(concept="us-gaap:Liabilities")]),
        }
    )
    result = load_fundamentals(["AAPL", "MSFT"], client=client)
    assert result.ok
    assert len(result.dataframe) == 3
    assert set(result.dataframe[S.SYMBOL]) == {"AAPL", "MSFT"}
    assert result.per_ticker["AAPL"] == (320193, 2, 2, 0)


def test_bad_ticker_is_isolated_not_fatal():
    client = FakeClient(
        {
            "BADCO": RuntimeError("CompanyNotFoundError: no such company"),
            "AAPL": (320193, [_fact()]),
        }
    )
    result = load_fundamentals(["BADCO", "AAPL"], client=client)
    assert not result.ok
    assert [t for t, _ in result.failures] == ["BADCO"]
    assert len(result.dataframe) == 1, "the good ticker must still be loaded"


def test_unreadable_facts_are_counted_not_silently_dropped():
    client = FakeClient({"AAPL": (320193, [_fact(), _fact(numeric_value=None)])})
    result = load_fundamentals(["AAPL"], client=client)
    assert result.per_ticker["AAPL"].dropped == 1
    assert "dropped_unparseable=1" in result.summary()


def test_all_tickers_failing_yields_empty_dataframe_not_a_raise():
    client = FakeClient({"BADCO": RuntimeError("boom")})
    result = load_fundamentals(["BADCO"], client=client)
    assert result.dataframe.empty
    assert not result.ok
