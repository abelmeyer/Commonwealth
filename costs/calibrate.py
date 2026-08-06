"""Measure aggregate-cost parameters from recorded frames.

This is the replacement path the guesses in ``costs.aggregate`` name: once the
recorder has accumulated Kraken spot book + trades (D-036), this module turns
those frames into an :class:`~costs.aggregate.AssetCostParams` — measured
spread level/dispersion and hourly shape from the book, σ and ADV from the
trades. What it does NOT calibrate, on purpose:

* ``maker_adverse_bps`` — needs fills (ours, or simulated via ``costs.maker``
  + ``costs.adverse``), not raw frames; left None (half-spread heuristic).
* impact ``Y`` — RULES §3 permits recalibration ONLY from our own live fills,
  via a dated amendment. A calibration function for Y from recorded data
  would be an invitation to break that rule, so none exists.

Estimator notes (each choice is the simple, hard-to-fool one):

* Spread stats sample the reconstructed book at up to ``max_samples`` evenly
  spaced ``known_ts`` cutoffs rather than every update — reconstruction is
  O(frame) per cutoff and the median/std of a liquid spread stabilizes with
  a few hundred samples.
* σ_daily is the std of 1-second log-returns of the last trade price, scaled
  by √86 400. Sub-second microstructure noise is deliberately averaged out by
  the 1s grid; a fancier estimator (e.g. realized kernels) can replace this
  when it matters, and would be a conservative-direction change only if it
  raises measured σ.
* ADV is total traded value in the frame scaled to 24h by the frame's span.
  Short frames extrapolate noisily — the function refuses spans under
  ``min_span`` rather than returning a confident number from thin data.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from cornucopia.recorder import schemas as S
from costs.aggregate import AssetCostParams
from costs.book import book_state, require_single_instrument

_SECONDS_PER_DAY = 86_400.0


def calibrate_asset_params(
    book_df: pd.DataFrame,
    trades_df: pd.DataFrame,
    *,
    max_samples: int = 200,
    min_span: pd.Timedelta = pd.Timedelta(minutes=1),
    fee_volume_30d_usd: float = 0.0,
    validate: bool = True,
) -> AssetCostParams:
    """Measure :class:`AssetCostParams` from one instrument's recorded frames.

    Args:
        book_df: recorded L2 frame (``BOOK_SCHEMA``).
        trades_df: recorded prints (``TRADES_SCHEMA``), same instrument.
        max_samples: cap on book reconstructions for the spread statistics.
        min_span: minimum ``known_ts`` span of ``trades_df`` — shorter frames
            raise instead of extrapolating ADV/σ from almost nothing.
        fee_volume_30d_usd: passed through to the result (0 = entry tier,
            the RULES §3 backtest tier).
        validate: run the pandera schemas on entry.

    Returns:
        ``AssetCostParams`` with measured spread/σ/ADV and a measured hourly
        spread-multiplier profile (hours with no samples fall back to 1.0);
        ``maker_adverse_bps`` stays None — see module docstring.
    """
    if validate:
        book_df = S.validate(S.CHANNEL_BOOK, book_df)
        trades_df = S.validate(S.CHANNEL_TRADES, trades_df)
    require_single_instrument(book_df, "book_df")
    require_single_instrument(trades_df, "trades_df")
    if book_df.empty or trades_df.empty:
        raise ValueError("calibration needs non-empty book and trades frames")
    pair_book = (book_df[S.VENUE].iloc[0], book_df[S.SYMBOL].iloc[0])
    pair_trades = (trades_df[S.VENUE].iloc[0], trades_df[S.SYMBOL].iloc[0])
    if pair_book != pair_trades:
        raise ValueError(f"book is {pair_book} but trades are {pair_trades}")

    span = trades_df[S.KNOWN_TS].max() - trades_df[S.KNOWN_TS].min()
    if span < min_span:
        raise ValueError(f"trades span {span} < min_span {min_span}: too thin to calibrate")

    # --- spread statistics from sampled book reconstructions ---
    cutoffs = book_df[S.KNOWN_TS].drop_duplicates().sort_values()
    if len(cutoffs) > max_samples:
        idx = np.linspace(0, len(cutoffs) - 1, max_samples).round().astype(int)
        cutoffs = cutoffs.iloc[idx]
    spreads: list[tuple[int, float]] = []
    for ts in cutoffs:
        sp = book_state(book_df, ts, validate=False).spread_bps
        if sp is not None and sp >= 0:
            spreads.append((ts.hour, sp))
    if not spreads:
        raise ValueError("no two-sided book states found; cannot measure spread")
    spread_series = pd.Series([s for _, s in spreads], dtype=float)
    spread_median = float(spread_series.median())
    spread_std = float(spread_series.std(ddof=1)) if len(spread_series) > 1 else 0.0

    by_hour = pd.DataFrame(spreads, columns=["hour", "spread"]).groupby("hour")["spread"].median()
    tod_mult = tuple(
        float(by_hour[h] / spread_median) if h in by_hour.index and spread_median > 0 else 1.0
        for h in range(24)
    )

    # --- sigma and ADV from trades ---
    px = (
        trades_df.set_index(S.KNOWN_TS)[S.PRICE]
        .sort_index()
        .resample("1s")
        .last()
        .dropna()
    )
    if len(px) > 2:
        rets = np.log(px).diff().dropna()
        sigma_daily = float(rets.std(ddof=1) * math.sqrt(_SECONDS_PER_DAY))
    else:
        raise ValueError("too few 1s price points to measure sigma")

    traded_value = float((trades_df[S.PRICE] * trades_df[S.SIZE]).sum())
    adv_usd = traded_value * (_SECONDS_PER_DAY / span.total_seconds())

    return AssetCostParams(
        venue=str(book_df[S.VENUE].iloc[0]).lower(),
        spread_bps_median=spread_median,
        spread_bps_std=spread_std,
        sigma_daily=sigma_daily,
        adv_usd=adv_usd,
        maker_adverse_bps=None,
        tod_spread_mult=tod_mult,
        fee_volume_30d_usd=fee_volume_30d_usd,
    )
