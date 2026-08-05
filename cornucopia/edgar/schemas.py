"""pandera schema for D2 EDGAR fundamentals (SPEC §5).

A standalone schema module — deliberately NOT registered in
``cornucopia.recorder.schemas.SCHEMAS``. That registry is the D1/D3 recorder's
channel contract and belongs to the integrator (docs/parallel-tracks.md rule
2); this module exports its own ``EDGAR_FUNDAMENTALS_SCHEMA`` /
``SCHEMAS`` / ``validate()`` for whoever wires D2 into the storage layer next.

The two-timestamp rule, applied to fundamentals (SPEC §5 D2 line):

* ``known_ts`` = the filing's acceptance timestamp (when the fact became
  public) — **never** the fiscal period end. This is the whole point: a
  10-K filed in February reporting on a December year-end must not let a
  backtest see December's numbers in December.
* ``event_ts`` = the fiscal period end the fact describes (``period_end`` in
  SEC's own companyfacts data) — informative for humans, never for features.

Column set mirrors SEC's own companyfacts API fields (``val``, ``end``,
``start``, ``filed``, ``fy``, ``fp``, ``form``, ``accn``, plus the XBRL
taxonomy/concept/unit/label) rather than any one client library's derived
enrichment, so the contract stays stable across edgartools versions.
"""
from __future__ import annotations

try:  # pandera >= 0.20 prefers the namespaced import; fall back for older pins.
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - depends on installed pandera version
    import pandera as pa

# --- column names (single source of truth; imported by normalize.py) ---
SOURCE = "source"
SYMBOL = "symbol"
CIK = "cik"
EVENT_TS = "event_ts"
KNOWN_TS = "known_ts"
EVENT_TS_IMPUTED = "event_ts_imputed"

TAXONOMY = "taxonomy"
CONCEPT = "concept"
LABEL = "label"
VALUE = "value"
UNIT = "unit"
PERIOD_START = "period_start"
PERIOD_TYPE = "period_type"
FISCAL_YEAR = "fiscal_year"
FISCAL_PERIOD = "fiscal_period"
FORM_TYPE = "form_type"
ACCESSION = "accession"

SOURCE_SEC_EDGAR = "sec_edgar"

CHANNEL_EDGAR_FUNDAMENTALS = "edgar_fundamentals"

PERIOD_TYPE_VALUES = ["instant", "duration"]
FISCAL_PERIOD_VALUES = ["FY", "Q1", "Q2", "Q3", "Q4"]

_UTC_TS = "datetime64[ns, UTC]"

EDGAR_FUNDAMENTALS_SCHEMA = pa.DataFrameSchema(
    {
        SOURCE: pa.Column(str, pa.Check.isin([SOURCE_SEC_EDGAR]), nullable=False),
        SYMBOL: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        CIK: pa.Column(int, pa.Check.gt(0), nullable=False),
        # event_ts = fiscal period end; known_ts = filing acceptance time.
        # Both mandatory: a fact whose filing time can't be resolved is
        # unusable for point-in-time features and must be dropped upstream,
        # never written with a null known_ts (SPEC §5 two-timestamp rule).
        EVENT_TS: pa.Column(_UTC_TS, nullable=False),
        KNOWN_TS: pa.Column(_UTC_TS, nullable=False),
        EVENT_TS_IMPUTED: pa.Column(bool, nullable=False),
        TAXONOMY: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        CONCEPT: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        LABEL: pa.Column(str, nullable=True),
        VALUE: pa.Column(float, nullable=False),
        UNIT: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        # duration facts (e.g. quarterly revenue) carry a period_start;
        # instant facts (e.g. balance-sheet lines) do not.
        PERIOD_START: pa.Column(_UTC_TS, nullable=True),
        PERIOD_TYPE: pa.Column(str, pa.Check.isin(PERIOD_TYPE_VALUES), nullable=False),
        FISCAL_YEAR: pa.Column(int, pa.Check.gt(1990), nullable=False),
        FISCAL_PERIOD: pa.Column(str, pa.Check.isin(FISCAL_PERIOD_VALUES), nullable=True),
        FORM_TYPE: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        ACCESSION: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
    },
    strict=True,
    coerce=True,
    ordered=False,
)

SCHEMAS = {CHANNEL_EDGAR_FUNDAMENTALS: EDGAR_FUNDAMENTALS_SCHEMA}


def validate(channel: str, df):
    """Validate a dataframe of EDGAR fundamentals rows against its schema.

    Raises ``pandera.errors.SchemaError(s)`` on any breach. Mirrors
    ``cornucopia.recorder.schemas.validate`` for consistency, scoped to this
    module's own (unregistered) channel.
    """
    if channel not in SCHEMAS:
        raise KeyError(f"unknown channel {channel!r}; expected one of {sorted(SCHEMAS)}")
    return SCHEMAS[channel].validate(df, lazy=True)
