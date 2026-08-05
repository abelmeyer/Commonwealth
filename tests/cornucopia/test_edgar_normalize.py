"""D2 EDGAR fact normalization: two-timestamp rule + defensive field parsing.

All tests use plain dicts — no edgartools import, no network (mirrors
tests/cornucopia/test_kalshi.py's normalization tests).
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.edgar import normalize as N
from cornucopia.edgar import schemas as S


def _edgartools_shape_fact(**overrides):
    fact = {
        "concept": "us-gaap:Revenues",
        "taxonomy": "us-gaap",
        "label": "Revenues",
        "numeric_value": 383_285_000_000.0,
        "unit": "USD",
        "period_start": "2023-01-01",
        "period_end": "2023-12-31",
        "filing_date": "2024-02-05",
        "fiscal_year": 2023,
        "fiscal_period": "FY",
        "form_type": "10-K",
        "accession": "0000320193-24-000123",
    }
    fact.update(overrides)
    return fact


def _sec_raw_shape_fact(**overrides):
    fact = {
        "tag": "Assets",
        "taxonomy": "us-gaap",
        "unit": "USD",
        "val": 352_755_000_000,
        "end": "2023-09-30",
        "filed": "2023-11-03",
        "fy": 2023,
        "fp": "FY",
        "form": "10-K",
        "accn": "0000320193-23-000106",
    }
    fact.update(overrides)
    return fact


# -- two-timestamp rule ---------------------------------------------------

def test_known_ts_is_filing_date_never_period_end():
    rows = N.normalize_facts("AAPL", 320193, [_edgartools_shape_fact()])
    assert len(rows) == 1
    df = S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, pd.DataFrame(rows))
    row = df.iloc[0]
    assert row[S.KNOWN_TS] == pd.Timestamp("2024-02-05", tz="UTC")
    assert row[S.EVENT_TS] == pd.Timestamp("2023-12-31", tz="UTC")
    assert row[S.KNOWN_TS] > row[S.EVENT_TS], "filing must be knowable strictly after the period it describes"
    assert not row[S.EVENT_TS_IMPUTED]


def test_period_type_derived_from_presence_of_period_start():
    duration = N.normalize_facts("AAPL", 320193, [_edgartools_shape_fact()])[0]
    assert duration[S.PERIOD_TYPE] == "duration"

    instant = N.normalize_facts("AAPL", 320193, [_edgartools_shape_fact(period_start=None)])[0]
    assert instant[S.PERIOD_TYPE] == "instant"
    assert instant[S.PERIOD_START] is None


# -- defensive field-name resolution (D-049's lesson, applied proactively) --

def test_sec_raw_field_spellings_are_accepted():
    rows = N.normalize_facts("AAPL", 320193, [_sec_raw_shape_fact()])
    assert len(rows) == 1
    df = S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, pd.DataFrame(rows))
    row = df.iloc[0]
    assert row[S.CONCEPT] == "Assets"
    assert row[S.VALUE] == 352_755_000_000.0
    assert row[S.FORM_TYPE] == "10-K"
    assert row[S.ACCESSION] == "0000320193-23-000106"


def test_negative_value_is_kept_not_dropped():
    rows = N.normalize_facts("X", 1, [_edgartools_shape_fact(numeric_value=-42_000_000.0)])
    assert len(rows) == 1
    df = S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, pd.DataFrame(rows))
    assert df.iloc[0][S.VALUE] == -42_000_000.0, "a net loss must not be rejected as invalid"


# -- unreadable facts are skipped, never guessed at ------------------------

@pytest.mark.parametrize(
    "field",
    ["numeric_value", "concept", "taxonomy", "unit", "period_end", "filing_date", "fiscal_year", "form_type", "accession"],
)
def test_fact_missing_a_required_field_is_dropped(field):
    fact = _edgartools_shape_fact(**{field: None})
    assert N.normalize_facts("AAPL", 320193, [fact]) == []


def test_fiscal_year_zero_is_dropped():
    fact = _edgartools_shape_fact(fiscal_year=0)
    assert N.normalize_facts("AAPL", 320193, [fact]) == []


def test_unparseable_filing_date_is_dropped_not_imputed():
    fact = _edgartools_shape_fact(filing_date="not-a-date")
    assert N.normalize_facts("AAPL", 320193, [fact]) == []


def test_readable_fact_survives_an_unreadable_neighbour():
    facts = [_edgartools_shape_fact(numeric_value=None), _edgartools_shape_fact()]
    rows = N.normalize_facts("AAPL", 320193, facts)
    assert len(rows) == 1


# -- fiscal_period is metadata: nulled, not fatal, when unrecognized -------

def test_unrecognized_fiscal_period_is_nulled_but_fact_kept():
    rows = N.normalize_facts("AAPL", 320193, [_edgartools_shape_fact(fiscal_period="H1")])
    assert len(rows) == 1
    assert rows[0][S.FISCAL_PERIOD] is None


def test_fiscal_period_case_is_normalized():
    rows = N.normalize_facts("AAPL", 320193, [_edgartools_shape_fact(fiscal_period="fy")])
    assert rows[0][S.FISCAL_PERIOD] == "FY"
