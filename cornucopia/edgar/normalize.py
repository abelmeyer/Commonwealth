"""Pure normalization: EDGAR fact payloads -> canonical fundamentals rows.

Free of any edgartools / network import (same contract as
``cornucopia.recorder.normalize`` and ``cornucopia.kalshi.normalize``): takes
plain dicts and returns plain dicts keyed by the column constants in
:mod:`cornucopia.edgar.schemas`, so it is unit-testable without the heavy
dependency installed and the two-timestamp logic lives in one audited place.

Field-name resolution is candidate-based (D-049's lesson generalized ahead of
a live incident rather than after one): a raw fact dict may come straight from
SEC's companyfacts JSON (``val``/``end``/``start``/``filed``/``fy``/``fp``/
``form``/``accn``/``tag``) or from an edgartools ``FinancialFact`` reduced to
a dict (``value``/``numeric_value``/``period_end``/``period_start``/
``filing_date``/``fiscal_year``/``fiscal_period``/``form_type``/
``accession``/``concept``). Both spellings are accepted. A fact that cannot be
read is SKIPPED and left for the caller to COUNT — never guessed at, never
silently stored with a missing timestamp.

The two-timestamp rule (SPEC §5, D2 line):

* ``known_ts`` = the filing's acceptance date. **Never** the fiscal period end.
* ``event_ts`` = the fiscal period end the fact describes.

Both are mandatory. A fact missing either is unusable for point-in-time
features and is dropped rather than written with an imputed or null value —
unlike the D1/D3 feeds, there is no honest way to impute a filing date.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import pandas as pd

from . import schemas as S

log = logging.getLogger("edgar.normalize")

_VALUE_KEYS = ("numeric_value", "value", "val")
_CONCEPT_KEYS = ("concept", "tag")
_TAXONOMY_KEYS = ("taxonomy",)
_LABEL_KEYS = ("label",)
_UNIT_KEYS = ("unit", "uom")
_PERIOD_END_KEYS = ("period_end", "end")
_PERIOD_START_KEYS = ("period_start", "start")
_FILING_DATE_KEYS = ("filing_date", "filed")
_FISCAL_YEAR_KEYS = ("fiscal_year", "fy")
_FISCAL_PERIOD_KEYS = ("fiscal_period", "fp")
_FORM_TYPE_KEYS = ("form_type", "form")
_ACCESSION_KEYS = ("accession", "accn")

_logged_fact_shape = False


def _first(payload: "dict[str, Any]", keys: "tuple[str, ...]") -> Optional[Any]:
    for key in keys:
        value = payload.get(key)
        if value is not None:
            return value
    return None


def _to_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _to_int(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _to_utc(raw: Any) -> Optional[pd.Timestamp]:
    """Parse a date/datetime/ISO-string into a tz-aware UTC Timestamp, or None."""
    if raw is None or raw == "":
        return None
    try:
        ts = pd.Timestamp(raw)
    except (TypeError, ValueError):
        return None
    if pd.isna(ts):
        return None
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _fiscal_period(raw: Any) -> Optional[str]:
    if not raw:
        return None
    value = str(raw).strip().upper()
    return value if value in S.FISCAL_PERIOD_VALUES else None


def _note_unreadable(reason: str, fact: "dict[str, Any]") -> None:
    """Log the venue's actual field names once, so a mismatch is diagnosable."""
    global _logged_fact_shape
    if not _logged_fact_shape:
        _logged_fact_shape = True
        log.warning(
            "unparseable EDGAR fact (%s); observed keys=%s",
            reason, sorted(fact),
        )


def normalize_facts(ticker: str, cik: int, raw_facts: "list[dict[str, Any]]") -> "list[dict[str, Any]]":
    """Raw EDGAR facts for one company -> canonical, schema-shaped rows.

    Facts missing a required field (value, concept, taxonomy, unit, period
    end, filing date, fiscal year, form type, accession) are skipped; the
    caller is expected to count ``len(raw_facts) - len(rows)`` as dropped,
    mirroring ``cornucopia.kalshi.poller``'s ``dropped_unparseable`` counter.
    """
    cik_int = int(cik)
    rows: "list[dict[str, Any]]" = []
    for fact in raw_facts:
        value = _to_float(_first(fact, _VALUE_KEYS))
        concept = _first(fact, _CONCEPT_KEYS)
        taxonomy = _first(fact, _TAXONOMY_KEYS)
        unit = _first(fact, _UNIT_KEYS)
        event_ts = _to_utc(_first(fact, _PERIOD_END_KEYS))
        known_ts = _to_utc(_first(fact, _FILING_DATE_KEYS))
        fiscal_year = _to_int(_first(fact, _FISCAL_YEAR_KEYS))
        form_type = _first(fact, _FORM_TYPE_KEYS)
        accession = _first(fact, _ACCESSION_KEYS)

        if (
            value is None
            or not concept
            or not taxonomy
            or not unit
            or event_ts is None
            or known_ts is None
            or fiscal_year is None
            or fiscal_year <= 1990
            or not form_type
            or not accession
        ):
            _note_unreadable("missing/unparseable required field", fact)
            continue

        period_start = _to_utc(_first(fact, _PERIOD_START_KEYS))
        rows.append(
            {
                S.SOURCE: S.SOURCE_SEC_EDGAR,
                S.SYMBOL: str(ticker),
                S.CIK: cik_int,
                S.EVENT_TS: event_ts,
                S.KNOWN_TS: known_ts,
                S.EVENT_TS_IMPUTED: False,
                S.TAXONOMY: str(taxonomy),
                S.CONCEPT: str(concept),
                S.LABEL: str(_first(fact, _LABEL_KEYS)) if _first(fact, _LABEL_KEYS) else None,
                S.VALUE: value,
                S.UNIT: str(unit),
                S.PERIOD_START: period_start,
                S.PERIOD_TYPE: "duration" if period_start is not None else "instant",
                S.FISCAL_YEAR: fiscal_year,
                S.FISCAL_PERIOD: _fiscal_period(_first(fact, _FISCAL_PERIOD_KEYS)),
                S.FORM_TYPE: str(form_type),
                S.ACCESSION: str(accession),
            }
        )
    return rows
