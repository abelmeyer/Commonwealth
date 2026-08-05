"""Unit tests for the D2 EDGAR fundamentals pandera schema.

Mirrors tests/cornucopia/test_schemas.py's structure for the recorder schemas.
"""
from __future__ import annotations

import pandas as pd
import pandera.errors
import pytest

from cornucopia.edgar import normalize as N
from cornucopia.edgar import schemas as S


def _valid_fact():
    return {
        "concept": "us-gaap:Assets",
        "taxonomy": "us-gaap",
        "label": "Assets",
        "numeric_value": 100.0,
        "unit": "USD",
        "period_start": None,
        "period_end": "2023-12-31",
        "filing_date": "2024-02-05",
        "fiscal_year": 2023,
        "fiscal_period": "FY",
        "form_type": "10-K",
        "accession": "0000320193-24-000123",
    }


def _valid_df() -> pd.DataFrame:
    rows = N.normalize_facts("AAPL", 320193, [_valid_fact()])
    return pd.DataFrame(rows)


def test_valid_dataframe_passes():
    out = S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, _valid_df())
    assert len(out) == 1
    assert str(out[S.KNOWN_TS].dtype) == "datetime64[ns, UTC]"
    assert str(out[S.EVENT_TS].dtype) == "datetime64[ns, UTC]"


def test_missing_known_ts_rejected():
    df = _valid_df().drop(columns=[S.KNOWN_TS])
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, df)


def test_missing_event_ts_rejected():
    df = _valid_df().drop(columns=[S.EVENT_TS])
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, df)


def test_non_positive_cik_rejected():
    df = _valid_df()
    df.loc[0, S.CIK] = 0
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, df)


def test_bad_period_type_rejected():
    df = _valid_df()
    df.loc[0, S.PERIOD_TYPE] = "quarterly"
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, df)


def test_bad_source_rejected():
    df = _valid_df()
    df.loc[0, S.SOURCE] = "yahoo_finance"
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, df)


def test_extra_column_rejected_by_strict():
    df = _valid_df()
    df["surprise"] = 1
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, df)


def test_unknown_channel_raises():
    with pytest.raises(KeyError):
        S.validate("not_a_channel", _valid_df())


def test_null_fiscal_period_and_label_are_allowed():
    fact = _valid_fact()
    fact["fiscal_period"] = None
    fact["label"] = None
    rows = N.normalize_facts("AAPL", 320193, [fact])
    out = S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, pd.DataFrame(rows))
    assert pd.isna(out.iloc[0][S.FISCAL_PERIOD])
    assert pd.isna(out.iloc[0][S.LABEL])
