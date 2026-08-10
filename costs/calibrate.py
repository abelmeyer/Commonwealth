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
* ADV is total traded value in the frame scaled to 24h by the frame's
  *active* span — see ``max_gap`` below.
* ``max_gap`` guards both of the above against recorder outages, which are a
  real property of recorded frames (not a market fact): the 1s grid above is
  built by resampling then dropping empty seconds, so a gap in the recording
  — the feed dropped, the process restarted — collapses to a single missing-
  to-present price step and gets counted as one ordinary 1-second return.
  Found on the first real fixture (D-096): a shared ~50.6h recorder gap
  across all three Kraken symbols produced a single return that was 88% of
  SOL-USD's total return variance — an outage counted as a single second of
  realized volatility. Any step in the 1s grid wider than ``max_gap`` is
  excluded from the σ sample and from the ADV span (so ADV divides traded
  value by time the recorder was actually up, not by wall-clock elapsed
  time). This is a no-op on gap-free frames (synthetic fixtures, live
  continuous recording): every step is well under the default 10-minute
  ``max_gap``, which sits an order of magnitude above the largest organic
  inter-trade gap seen on real data (~200s on the illiquid end) and two
  orders below the smallest genuine outage observed (~17 min).
"""
from __future__ import annotations

import logging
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
    max_gap: pd.Timedelta = pd.Timedelta(minutes=10),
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
        max_gap: 1s-grid steps wider than this are treated as recorder
            outages, not real 1-second returns — excluded from both the σ
            sample and the active time ADV is scaled by. See module
            docstring.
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
    n_crossed = 0
    n_one_sided = 0
    for ts in cutoffs:
        sp = book_state(book_df, ts, validate=False).spread_bps
        if sp is None:
            n_one_sided += 1
        elif sp < 0:
            n_crossed += 1
        else:
            spreads.append((ts.hour, sp))
    if not spreads:
        raise ValueError("no two-sided book states found; cannot measure spread")
    # LOUD, always (D-114 / RULES Amendment 5 bound 3): this filter silently
    # discarding 95%+ of samples is how nine unrepresentative book states
    # became a shipped 130x cost reduction (Track AY, #96). A crossed state is
    # not noise — on a coherent venue book it should be ~impossible, so a
    # material crossed fraction means the RECONSTRUCTION is corrupt and the
    # survivors are not a random sample. Amendment 5 bound: a calibration
    # where fewer than half the sampled states survive is not adoptable.
    n_sampled = len(cutoffs)
    log = logging.getLogger("costs.calibrate")
    log.info(
        "spread sampling: %d/%d states kept (%d crossed, %d one-sided)",
        len(spreads), n_sampled, n_crossed, n_one_sided,
    )
    if len(spreads) < n_sampled / 2:
        log.warning(
            "spread calibration kept only %d of %d sampled book states "
            "(%d crossed, %d one-sided) — the surviving minority is NOT a "
            "trustworthy sample and per RULES Amendment 5 this measurement "
            "is not adoptable; suspect a corrupt book reconstruction "
            "(depth-capped stream without removals, D-114) before trusting "
            "any number derived from it",
            len(spreads), n_sampled, n_crossed, n_one_sided,
        )
    spread_series = pd.Series([s for _, s in spreads], dtype=float)
    spread_median = float(spread_series.median())
    spread_std = float(spread_series.std(ddof=1)) if len(spread_series) > 1 else 0.0

    by_hour = pd.DataFrame(spreads, columns=["hour", "spread"]).groupby("hour")["spread"].median()
    tod_mult = tuple(
        float(by_hour[h] / spread_median) if h in by_hour.index and spread_median > 0 else 1.0
        for h in range(24)
    )

    # --- sigma and ADV from trades, excluding recorder-outage grid steps ---
    # kind="stable": known_ts ties (batched prints sharing one feed timestamp
    # — common in real data, ~45% of rows on the SOL-USD fixture) must break
    # by row order, i.e. feed-delivery order, matching the two-timestamp-rule
    # convention costs.book already documents and tests. An unstable sort
    # would let resample(...).last() pick an arbitrary tied price depending
    # on incidental input row order.
    px = (
        trades_df.set_index(S.KNOWN_TS)[S.PRICE]
        .sort_index(kind="stable")
        .resample("1s")
        .last()
        .dropna()
    )
    if len(px) > 2:
        step_seconds = px.index.to_series().diff().dt.total_seconds()
        rets = np.log(px).diff()
        is_gap = step_seconds > max_gap.total_seconds()
        good_rets = rets[~is_gap].dropna()
        if len(good_rets) < 2:
            raise ValueError("too few non-gap 1s price points to measure sigma")
        sigma_daily = float(good_rets.std(ddof=1) * math.sqrt(_SECONDS_PER_DAY))
        outage_seconds = float(step_seconds[is_gap].sum())
    else:
        raise ValueError("too few 1s price points to measure sigma")

    active_seconds = span.total_seconds() - outage_seconds
    if active_seconds <= 0:
        raise ValueError("recorder outages consume the entire span; cannot measure ADV")
    traded_value = float((trades_df[S.PRICE] * trades_df[S.SIZE]).sum())
    adv_usd = traded_value * (_SECONDS_PER_DAY / active_seconds)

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
