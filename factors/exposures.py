"""D1-implementable factor exposures (SPEC §11, Track BA).

SPEC §11's full D1 Barra-lite slate is "BTC beta, ETH beta, sector, realized
vol, mcap, momentum"; the charter for this track narrows that to the
**D1-implementable subset given what Cornucopia actually records today**:
``market`` (beta to a composite of the recorded universe — D1 has no single
external benchmark to regress against), ``size`` (D1 has no shares-
outstanding data, so market cap is not computable; traded notional volume
stands in, documented as a placeholder exactly like ``observatory.features
.liquidity_proxy`` documents its own crypto-native stand-ins), ``momentum``
(trailing return), and ``carry`` (mean funding rate — NaN today, since D1
records Kraken spot only and funding needs the Kraken Derivatives US
connector per PROGRESS.md; the function is real and ready, the input is
simply empty until that connector exists). Sector and realized-vol
exposures are left out of scope for this track, per the charter's "the
D1-implementable subset" — a bigger, curated sector taxonomy and a vol
exposure are natural follow-ups once the D1 universe grows past three
assets.

Every per-asset function takes a validated PIT frame (:func:`factors
.timeseries.validate_pit_frame`) and an ``eval_ts``, and returns a single
float computed strictly from rows with ``known_ts <= eval_ts``. NaN means
"not enough history yet to compute this", never "zero" — a factor model
that silently reports zero exposure for missing data would understate risk,
which is the opposite of SPEC §11's intent.

**Documented modelling choice** (flagged for integrator review per parallel-
tracks.md's "ambiguous architectural choice -> most conservative option,
flag in the PR body"): the market composite used for beta is built from
whatever assets are passed to :func:`cross_sectional_exposures` — including
the asset itself, since D1 has no external benchmark. This is standard
practice for a small self-referential universe (an "index of the investable
set") but does introduce a small self-correlation bias, more visible the
fewer constituents there are (D1 today: 3). ``size``/``momentum``/``carry``
are standardized (z-scored) across the cross-section at each ``eval_ts``,
matching Barra convention for style factors; ``market`` beta is left in its
natural units (a beta near 1.0 already means something on its own).
"""
from __future__ import annotations

import math
from typing import Mapping, Optional

import pandas as pd

from .errors import InsufficientDataError
from .timeseries import VALUE, bucketed_returns, trailing_window, validate_pit_frame

MARKET = "market"
SIZE = "size"
MOMENTUM = "momentum"
CARRY = "carry"

FACTOR_NAMES = (MARKET, SIZE, MOMENTUM, CARRY)

DEFAULT_MIN_COMPOSITE_ASSETS = 2


def momentum_exposure(price: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta) -> float:
    """Trailing simple return of ``price`` over the window — the momentum characteristic."""
    window_df = trailing_window(price, eval_ts, window)
    if len(window_df) < 2:
        return float("nan")
    first = float(window_df[VALUE].iloc[0])
    last = float(window_df[VALUE].iloc[-1])
    if first == 0.0 or math.isnan(first) or math.isnan(last):
        return float("nan")
    return last / first - 1.0


def carry_exposure(funding: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta) -> float:
    """Mean funding rate over the trailing window — the carry characteristic.

    NaN whenever ``funding`` has no rows in the window, which is the honest
    answer for D1 today: Kraken spot records no funding channel (PROGRESS.md
    — perp funding waits on the Kraken Derivatives US connector).
    """
    window_df = trailing_window(funding, eval_ts, window)
    if window_df.empty:
        return float("nan")
    return float(window_df[VALUE].mean())


def size_exposure(volume: pd.DataFrame, eval_ts: pd.Timestamp, window: pd.Timedelta) -> float:
    """Negative log mean trailing traded volume — the size characteristic.

    A market-cap proxy (see module docstring): D1 has no shares-outstanding
    data, so smaller traded notional stands in for smaller market cap.
    Negated so that, like a standard size (SMB) descriptor, a SMALLER asset
    gets a LARGER raw value before cross-sectional standardization.
    """
    window_df = trailing_window(volume, eval_ts, window)
    if window_df.empty:
        return float("nan")
    mean_volume = float(window_df[VALUE].mean())
    if mean_volume <= 0.0 or math.isnan(mean_volume):
        return float("nan")
    return -math.log(mean_volume)


def market_beta(asset_returns: pd.Series, market_returns: pd.Series) -> float:
    """OLS beta of ``asset_returns`` to ``market_returns`` on their shared index.

    ``Cov(r_i, r_m) / Var(r_m)``. NaN if fewer than two shared observations
    or the market series has zero variance (undefined, not zero — a flat
    composite gives no information about co-movement).
    """
    aligned = pd.concat({"asset": asset_returns, "market": market_returns}, axis=1, join="inner")
    aligned = aligned.dropna()
    if len(aligned) < 2:
        return float("nan")
    market_var = float(aligned["market"].var(ddof=1))
    if market_var == 0.0:
        return float("nan")
    covariance = float(aligned["asset"].cov(aligned["market"]))
    return covariance / market_var


def market_composite_returns(
    prices: Mapping[str, pd.DataFrame],
    eval_ts: pd.Timestamp,
    window: pd.Timedelta,
    freq: pd.Timedelta,
    *,
    min_assets: int = DEFAULT_MIN_COMPOSITE_ASSETS,
) -> pd.Series:
    """Equal-weighted composite return series across the given assets.

    Each asset contributes its own :func:`~factors.timeseries.bucketed_returns`;
    a bucket's composite value is the mean across whichever assets actually
    have an observation there (an outer join, never a fabricated zero for a
    missing asset), but a bucket is dropped entirely unless at least
    ``min_assets`` assets contributed to it — a "composite" built from one
    asset is just that asset, not a market.
    """
    if len(prices) < min_assets:
        raise InsufficientDataError(
            f"market_composite_returns needs at least {min_assets} assets, got {len(prices)}"
        )
    per_asset = {
        asset: bucketed_returns(frame, eval_ts, window, freq) for asset, frame in prices.items()
    }
    panel = pd.concat(per_asset, axis=1)
    counts = panel.count(axis=1)
    enough = panel[counts >= min_assets]
    if enough.empty:
        return pd.Series(dtype="float64")
    return enough.mean(axis=1, skipna=True)


def _cross_sectional_zscore(raw: pd.Series) -> pd.Series:
    """Z-score a cross-section, ignoring NaN entries and leaving them NaN.

    NaN (not zero) whenever fewer than two finite values exist or they are
    all identical (zero cross-sectional dispersion) — an undefined
    standardization, not a degenerate one.
    """
    finite = raw.dropna()
    if len(finite) < 2:
        return pd.Series(float("nan"), index=raw.index)
    std = float(finite.std(ddof=1))
    if std == 0.0:
        return pd.Series(float("nan"), index=raw.index)
    mean = float(finite.mean())
    return (raw - mean) / std


def cross_sectional_exposures(
    prices: Mapping[str, pd.DataFrame],
    eval_ts: pd.Timestamp,
    *,
    window: pd.Timedelta,
    return_freq: pd.Timedelta,
    volumes: Optional[Mapping[str, pd.DataFrame]] = None,
    funding: Optional[Mapping[str, pd.DataFrame]] = None,
    min_composite_assets: int = DEFAULT_MIN_COMPOSITE_ASSETS,
    standardize: bool = True,
) -> pd.DataFrame:
    """Assemble the assets x [market, size, momentum, carry] exposure table.

    ``prices`` defines the asset universe for this call; ``volumes`` and
    ``funding`` are optional per-asset PIT frames (an asset missing from
    either simply reads NaN for that column — funding is expected to be
    entirely absent for D1 today). Every input frame is validated
    independently (:func:`~factors.timeseries.validate_pit_frame`) so a leak
    in one series cannot be masked by clean data in another.

    ``size``/``momentum``/``carry`` are z-scored across the assets present
    in this call; ``market`` beta is left in natural units (see module
    docstring). Returns a ``DataFrame`` indexed by asset name.
    """
    if len(prices) < 2:
        raise InsufficientDataError(
            f"cross_sectional_exposures needs at least 2 assets, got {len(prices)}"
        )
    validated_prices = {a: validate_pit_frame(f, name=f"price[{a}]") for a, f in prices.items()}
    validated_volumes = (
        {a: validate_pit_frame(f, name=f"volume[{a}]") for a, f in volumes.items()}
        if volumes else {}
    )
    validated_funding = (
        {a: validate_pit_frame(f, name=f"funding[{a}]") for a, f in funding.items()}
        if funding else {}
    )

    composite = market_composite_returns(
        validated_prices, eval_ts, window, return_freq, min_assets=min_composite_assets,
    )

    rows = {}
    for asset, price_frame in validated_prices.items():
        asset_returns = bucketed_returns(price_frame, eval_ts, window, return_freq)
        rows[asset] = {
            MARKET: market_beta(asset_returns, composite),
            SIZE: (
                size_exposure(validated_volumes[asset], eval_ts, window)
                if asset in validated_volumes else float("nan")
            ),
            MOMENTUM: momentum_exposure(price_frame, eval_ts, window),
            CARRY: (
                carry_exposure(validated_funding[asset], eval_ts, window)
                if asset in validated_funding else float("nan")
            ),
        }
    table = pd.DataFrame.from_dict(rows, orient="index", columns=list(FACTOR_NAMES))

    if standardize:
        for column in (SIZE, MOMENTUM, CARRY):
            table[column] = _cross_sectional_zscore(table[column])

    return table
