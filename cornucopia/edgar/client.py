"""Thin wrapper around edgartools for one company's XBRL facts.

``edgartools`` is a heavy dependency (pulls in httpx, orjson, pandas, rich,
...) so it is imported lazily inside methods, never at module load — the same
pattern as ``cornucopia.trials``' lazy ``mlflow`` import and
``cornucopia.recorder.feed``'s lazy ``cryptofeed`` import (D-031). This module
and its tests import cleanly on a machine with only requirements-core
installed; a node that actually pulls EDGAR data installs
requirements-edgar.txt.

Facts are handed back as plain dicts (``_fact_to_dict``), not edgartools'
``FinancialFact`` objects, so :mod:`cornucopia.edgar.normalize` never imports
edgartools either and its tests need no network and no install of the library.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class EdgarConfig(BaseSettings):
    """edgartools connection settings.

    ``identity`` maps to the exact ``EDGAR_IDENTITY`` environment variable
    edgartools itself reads (SEC's fair-access policy requires a
    "Name email@domain" User-Agent on every request — see
    https://www.sec.gov/os/accessing-edgar-data) — one .env line configures
    both, the same trick ``cornucopia.trials.TrialsConfig`` uses for
    ``MLFLOW_TRACKING_URI``.
    """

    model_config = SettingsConfigDict(env_prefix="EDGAR_", env_file=".env", extra="ignore")

    identity: Optional[str] = Field(default=None)


class IdentityNotConfigured(RuntimeError):
    """Raised when a fetch is attempted with no EDGAR_IDENTITY set."""


def _fact_to_dict(fact: Any) -> "dict[str, Any]":
    """Reduce an edgartools ``FinancialFact`` to the plain-dict shape normalize.py expects.

    Reads via ``getattr`` (not attribute access) so a field edgartools drops
    or renames in a future release degrades to a missing key — caught and
    counted by ``normalize_facts`` — rather than raising here and losing every
    other fact in the batch.
    """
    return {
        "concept": getattr(fact, "concept", None),
        "taxonomy": getattr(fact, "taxonomy", None),
        "label": getattr(fact, "label", None),
        "numeric_value": getattr(fact, "numeric_value", None),
        "unit": getattr(fact, "unit", None),
        "period_start": getattr(fact, "period_start", None),
        "period_end": getattr(fact, "period_end", None),
        "filing_date": getattr(fact, "filing_date", None),
        "fiscal_year": getattr(fact, "fiscal_year", None),
        "fiscal_period": getattr(fact, "fiscal_period", None),
        "form_type": getattr(fact, "form_type", None),
        "accession": getattr(fact, "accession", None),
    }


class EdgarClient:
    """Fetches one company's XBRL facts from SEC EDGAR via edgartools."""

    def __init__(self, config: Optional[EdgarConfig] = None) -> None:
        self.config = config or EdgarConfig()

    def _ensure_identity(self) -> None:
        if not self.config.identity:
            raise IdentityNotConfigured(
                "EDGAR_IDENTITY is not set. SEC requires a 'Name email@domain' "
                "User-Agent on every request — set EDGAR_IDENTITY in .env "
                "(see https://www.sec.gov/os/accessing-edgar-data)."
            )

    def fetch_facts(self, ticker: str) -> "tuple[int, list[dict[str, Any]]]":
        """Fetch one company's XBRL facts.

        Returns ``(cik, raw_facts)`` — raw_facts is a list of plain dicts,
        ready for :func:`cornucopia.edgar.normalize.normalize_facts`. Raises
        on a company/facts lookup failure; callers fault-isolate per ticker
        (mirrors the D-032/D-038 per-symbol isolation lesson) since this
        method itself only ever handles one.
        """
        self._ensure_identity()
        import edgar  # lazy: heavy dep, see module docstring

        edgar.set_identity(self.config.identity)
        company = edgar.Company(ticker)
        entity_facts = company.get_facts()
        if entity_facts is None:
            return int(company.cik), []
        raw_facts = [_fact_to_dict(f) for f in entity_facts.get_all_facts()]
        return int(company.cik), raw_facts
