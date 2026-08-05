"""EdgarClient config + identity gating.

No edgartools import needed here: EdgarClient checks EDGAR_IDENTITY before
ever importing the library (client.py's ``_ensure_identity``), so these tests
run on a machine with only requirements-core installed, per D-031.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from cornucopia.edgar.client import EdgarClient, EdgarConfig, IdentityNotConfigured, _fact_to_dict


def test_identity_reads_the_exact_edgartools_env_var(monkeypatch):
    monkeypatch.setenv("EDGAR_IDENTITY", "Trading Games abel@crossbeampartners.com")
    config = EdgarConfig()
    assert config.identity == "Trading Games abel@crossbeampartners.com"


def test_fetch_without_identity_raises_before_importing_edgartools(monkeypatch):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    client = EdgarClient(EdgarConfig())
    with pytest.raises(IdentityNotConfigured):
        client.fetch_facts("AAPL")


def test_fact_to_dict_reads_financialfact_shaped_attributes():
    fake_fact = SimpleNamespace(
        concept="us-gaap:Revenues",
        taxonomy="us-gaap",
        label="Revenues",
        numeric_value=1000.0,
        unit="USD",
        period_start=None,
        period_end="2023-12-31",
        filing_date="2024-02-05",
        fiscal_year=2023,
        fiscal_period="FY",
        form_type="10-K",
        accession="0000320193-24-000123",
    )
    d = _fact_to_dict(fake_fact)
    assert d["concept"] == "us-gaap:Revenues"
    assert d["numeric_value"] == 1000.0
    assert d["filing_date"] == "2024-02-05"


def test_fact_to_dict_tolerates_missing_attributes():
    d = _fact_to_dict(SimpleNamespace())
    assert d == {
        "concept": None, "taxonomy": None, "label": None, "numeric_value": None,
        "unit": None, "period_start": None, "period_end": None, "filing_date": None,
        "fiscal_year": None, "fiscal_period": None, "form_type": None, "accession": None,
    }
