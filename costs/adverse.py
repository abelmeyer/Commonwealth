"""Adverse-selection metric: post-fill mid drift at +1s / +10s / +60s (SPEC §6).

The question this answers: *who filled us, and did they know something?* A
maker fill that is immediately followed by the mid moving through our price
was picked off; a taker fill followed by continuation means we paid the spread
for a reason. SPEC §6 reports this per strategy; here it is a per-fill pure
function plus an aggregator.

Sign convention (stated once, used everywhere): ``signed_bps`` is the mid
drift in the direction of our trade —

    ``signed_bps = (+1 if buy else −1) × (mid_after − mid_at_fill) / mid_at_fill × 1e4``

so **positive = the market moved our way (favorable), negative = adverse**.
A maker strategy's mean ``signed_bps`` at short horizons is (minus) its
adverse-selection cost, directly comparable against the half-spread it earns.

Mids are point-in-time book reconstructions as-of ``known_ts`` cutoffs
(``costs.book``), so the metric never uses book updates that had not yet
arrived — the +τ mid is "the mid knowable at fill_ts + τ".
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

import pandas as pd

from cornucopia.recorder import schemas as S
from costs.book import BUY, SELL, book_state, require_utc_timestamp

#: SPEC §6 horizons, seconds.
ADVERSE_HORIZONS_S: tuple[int, ...] = (1, 10, 60)

FILL_TS = "fill_ts"


@dataclass(frozen=True)
class Markout:
    """Mid drift over one horizon after one fill. NaN fields mean the book
    could not produce a mid at one of the two instants (empty side / no data
    yet / frame ends before the horizon) — excluded from summaries."""

    horizon_s: int
    mid_at_fill: float
    mid_after: float
    drift_bps: float
    signed_bps: float


def post_fill_markout(
    book_df: pd.DataFrame,
    *,
    fill_ts: pd.Timestamp,
    side: str,
    horizons_s: Sequence[int] = ADVERSE_HORIZONS_S,
    validate: bool = True,
) -> tuple[Markout, ...]:
    """Mid drift after one fill, at each horizon.

    Args:
        book_df: recorded L2 frame (``BOOK_SCHEMA``), one instrument.
        fill_ts: tz-aware UTC time of the fill (its ``known_ts``).
        side: our side of the fill, ``"buy"`` or ``"sell"`` — sets the sign so
            positive = favorable.
        horizons_s: horizons in seconds; default SPEC §6's (1, 10, 60).
        validate: run the pandera schema on entry (once, not per horizon).
    """
    if side not in (BUY, SELL):
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    fill_ts = require_utc_timestamp(fill_ts, "fill_ts")
    if validate:
        book_df = S.validate(S.CHANNEL_BOOK, book_df)

    mid0 = book_state(book_df, fill_ts, validate=False).mid
    sign = 1.0 if side == BUY else -1.0
    out = []
    for h in horizons_s:
        mid_h = book_state(book_df, fill_ts + pd.Timedelta(seconds=h), validate=False).mid
        if mid0 is None or mid_h is None or mid0 <= 0:
            out.append(Markout(h, math.nan, math.nan, math.nan, math.nan))
            continue
        drift = (mid_h - mid0) / mid0 * 1e4
        out.append(Markout(h, mid0, mid_h, drift, sign * drift))
    return tuple(out)


def markout_summary(
    book_df: pd.DataFrame,
    fills: Iterable[tuple[pd.Timestamp, str]] | pd.DataFrame,
    *,
    horizons_s: Sequence[int] = ADVERSE_HORIZONS_S,
    validate: bool = True,
) -> pd.DataFrame:
    """Per-horizon mean/std/count of signed markout over a set of fills.

    This is the per-strategy report SPEC §6 asks for: feed it a strategy's
    fills, read off its adverse-selection profile.

    Args:
        book_df: recorded L2 frame (``BOOK_SCHEMA``), one instrument.
        fills: iterable of ``(fill_ts, side)`` pairs, or a DataFrame with
            columns ``fill_ts`` and ``side``.
        horizons_s / validate: as :func:`post_fill_markout`.

    Returns:
        DataFrame indexed by ``horizon_s`` with columns ``mean_signed_bps``,
        ``std_signed_bps``, ``n`` (fills with a computable mid at both
        instants; fills straddling gaps or frame edges are dropped, not
        imputed).
    """
    if isinstance(fills, pd.DataFrame):
        pairs = list(fills[[FILL_TS, S.SIDE]].itertuples(index=False, name=None))
    else:
        pairs = list(fills)
    if validate:
        book_df = S.validate(S.CHANNEL_BOOK, book_df)

    rows: dict[int, list[float]] = {int(h): [] for h in horizons_s}
    for fill_ts, side in pairs:
        for m in post_fill_markout(
            book_df, fill_ts=fill_ts, side=side, horizons_s=horizons_s, validate=False
        ):
            if not math.isnan(m.signed_bps):
                rows[m.horizon_s].append(m.signed_bps)

    records = []
    for h in horizons_s:
        vals = pd.Series(rows[int(h)], dtype=float)
        records.append(
            {
                "horizon_s": int(h),
                "mean_signed_bps": float(vals.mean()) if len(vals) else math.nan,
                "std_signed_bps": float(vals.std(ddof=1)) if len(vals) > 1 else math.nan,
                "n": int(len(vals)),
            }
        )
    return pd.DataFrame.from_records(records).set_index("horizon_s")
