"""pandera contract for the tidy stress-path frame (CLAUDE.md: schemas on every table).

Deliberately **no timestamp columns**. A synthetic path has a step index and no
clock; recorded tables carry ``event_ts``/``known_ts`` and the two-timestamp
rule (SPEC §5), and the one thing that must never happen is a generated path
being joined to, appended to, or mistaken for recorded market data. A frame
that cannot express a time cannot be merged onto one that can, and the
distinction stays structural instead of relying on someone reading a docstring.
"""
from __future__ import annotations

import numpy as np

try:  # pandera >= 0.20 prefers the namespaced import; fall back for older pins.
    import pandera.pandas as pa
except ImportError:  # pragma: no cover - depends on installed pandera version
    import pandera as pa

FINITE = pa.Check(
    lambda series: np.isfinite(series),
    name="finite",
    error="must be finite (no NaN, no inf)",
)
"""A NaN or inf in a stress path is a generator bug, never a scary scenario."""

SCENARIO = "scenario"
PATH_ID = "path_id"
STEP = "step"
ASSET = "asset"
REGIME = "regime"
LOG_RETURN = "log_return"
PRICE = "price"
FUNDING_RATE = "funding_rate"

STRESS_PATH_SCHEMA = pa.DataFrameSchema(
    {
        SCENARIO: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        PATH_ID: pa.Column(int, pa.Check.ge(0), nullable=False),
        STEP: pa.Column(int, pa.Check.ge(0), nullable=False),
        ASSET: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        REGIME: pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
        # Jumps make big log returns legitimate; NaN/inf never are.
        LOG_RETURN: pa.Column(float, FINITE, nullable=False),
        PRICE: pa.Column(float, [pa.Check.gt(0), FINITE], nullable=False),
        # Annualized, positive = longs pay shorts (costs.funding convention).
        # Zero for an asset with no funding leg; never null.
        FUNDING_RATE: pa.Column(float, FINITE, nullable=False),
    },
    strict=True,
    coerce=True,
    ordered=False,
    unique=[PATH_ID, STEP, ASSET],
    name="stress_paths",
)
