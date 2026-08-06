"""Reference PIT features, labels, and IC (SPEC §5 audits #1–#2, Track F).

These are the *audit subjects* for the lookahead suite — deliberately simple
transforms whose only job is to be provably causal. They are not alpha and not
the Arena's strategy layer; they exist so audits #1 (future-NaN) and #2
(shuffle) have real feature/signal code to run against.

Causality contract, enforced identically in every transform here:

* A value "as of ``t``" uses only rows with ``known_ts <= t`` (never
  ``event_ts`` — the two-timestamp rule).
* Trailing windows are ``(t - window, t]`` on ``known_ts``.
* Rows whose ``known_ts`` is missing (NaT) are treated as if the data does not
  exist — which is exactly how audit #1 erases the future.

``forward_return`` is a **label**: it reads the future by definition and must
only ever be used as a prediction target, never as a feature input.
"""
from __future__ import annotations

from typing import Callable, Tuple

import numpy as np
import pandas as pd

from ..recorder import schemas as S

DEFAULT_WINDOW = pd.Timedelta(seconds=5)


def _causal_frame(df: pd.DataFrame, ts_col: str = S.KNOWN_TS) -> Tuple[np.ndarray, pd.DataFrame]:
    """(sorted int64-ns timestamps, aligned rows) with NaT rows dropped.

    ``ts_col`` defaults to ``known_ts`` — the only clock features may use. It
    is parameterized solely so the lookahead tests can demonstrate that an
    ``event_ts``-keyed transform is leaky; production code never passes
    anything else.
    """
    keep = df[ts_col].notna()
    sub = df.loc[keep]
    ts_ns = sub[ts_col].to_numpy(dtype="datetime64[ns]").astype("int64")
    order = np.argsort(ts_ns, kind="stable")
    return ts_ns[order], sub.iloc[order]


def _eval_ns(eval_ts: pd.DatetimeIndex) -> np.ndarray:
    if eval_ts.tz is None:
        raise ValueError("eval_ts must be tz-aware (UTC)")
    return eval_ts.to_numpy(dtype="datetime64[ns]").astype("int64")


def asof_values(df: pd.DataFrame, eval_ts: pd.DatetimeIndex, value_col: str,
                *, ts_col: str = S.KNOWN_TS) -> np.ndarray:
    """Latest value with ``ts <= t`` for each t; NaN before the first row."""
    ts_ns, rows = _causal_frame(df, ts_col)
    values = rows[value_col].to_numpy(dtype="float64")
    hi = np.searchsorted(ts_ns, _eval_ns(eval_ts), side="right")
    out = np.full(len(eval_ts), np.nan)
    have = hi > 0
    out[have] = values[hi[have] - 1]
    return out


def price_asof(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex,
               *, ts_col: str = S.KNOWN_TS) -> np.ndarray:
    return asof_values(trades, eval_ts, S.PRICE, ts_col=ts_col)


def trailing_return(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex,
                    window: pd.Timedelta = DEFAULT_WINDOW,
                    *, ts_col: str = S.KNOWN_TS) -> np.ndarray:
    """price_asof(t) / price_asof(t - window) - 1; NaN where either is missing."""
    now = price_asof(trades, eval_ts, ts_col=ts_col)
    then = price_asof(trades, eval_ts - window, ts_col=ts_col)
    return now / then - 1.0


def _window_sums(ts_ns: np.ndarray, values: np.ndarray, eval_ts: pd.DatetimeIndex,
                 window: pd.Timedelta) -> np.ndarray:
    """Sum of ``values`` over the trailing window ``(t - window, t]`` per t.

    Prefix-cumsum so each value's contribution is bit-identical whether or not
    rows beyond ``t`` exist — audit #1's byte-identity relies on this.
    """
    eval_ns = _eval_ns(eval_ts)
    window_ns = np.int64(window.value)
    prefix = np.concatenate([[0.0], np.cumsum(values)])
    hi = np.searchsorted(ts_ns, eval_ns, side="right")
    lo = np.searchsorted(ts_ns, eval_ns - window_ns, side="right")
    return prefix[hi] - prefix[lo]


def signed_volume(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex,
                  window: pd.Timedelta = DEFAULT_WINDOW) -> np.ndarray:
    """Buy size minus sell size over the trailing window (order-flow proxy)."""
    ts_ns, rows = _causal_frame(trades)
    sign = np.where(rows[S.SIDE].to_numpy() == "buy", 1.0, -1.0)
    return _window_sums(ts_ns, sign * rows[S.SIZE].to_numpy(dtype="float64"), eval_ts, window)


def trade_count(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex,
                window: pd.Timedelta = DEFAULT_WINDOW) -> np.ndarray:
    ts_ns, _ = _causal_frame(trades)
    return _window_sums(ts_ns, np.ones(len(ts_ns)), eval_ts, window)


def book_imbalance(book: pd.DataFrame, eval_ts: pd.DatetimeIndex,
                   window: pd.Timedelta = DEFAULT_WINDOW) -> np.ndarray:
    """(bid size − ask size) / (bid size + ask size) over the trailing window."""
    ts_ns, rows = _causal_frame(book)
    size = rows[S.SIZE].to_numpy(dtype="float64")
    is_bid = (rows[S.SIDE].to_numpy() == "bid").astype("float64")
    bid = _window_sums(ts_ns, is_bid * size, eval_ts, window)
    ask = _window_sums(ts_ns, (1.0 - is_bid) * size, eval_ts, window)
    total = bid + ask
    with np.errstate(invalid="ignore", divide="ignore"):
        out = (bid - ask) / total
    out[total == 0.0] = np.nan
    return out


def compute_features(trades: pd.DataFrame, book: pd.DataFrame,
                     eval_ts: pd.DatetimeIndex,
                     window: pd.Timedelta = DEFAULT_WINDOW) -> pd.DataFrame:
    """The full reference feature set at each eval time — audit #1's subject."""
    return pd.DataFrame(
        {
            "price_asof": price_asof(trades, eval_ts),
            "trailing_return": trailing_return(trades, eval_ts, window),
            "signed_volume": signed_volume(trades, eval_ts, window),
            "trade_count": trade_count(trades, eval_ts, window),
            "book_imbalance": book_imbalance(book, eval_ts, window),
        },
        index=eval_ts,
    )


# --- labels & IC (audit #2's harness) --------------------------------------

def forward_return(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex,
                   horizon: pd.Timedelta) -> np.ndarray:
    """LABEL: return from t to t+horizon. Reads the future by definition —
    a prediction target only, never a feature input."""
    now = price_asof(trades, eval_ts)
    later = price_asof(trades, eval_ts + horizon)
    return later / now - 1.0


def spearman_ic(signal: np.ndarray, label: np.ndarray, *, min_obs: int = 30) -> float:
    """Spearman rank information coefficient over the valid (non-NaN) pairs.

    Computed as the Pearson correlation of average ranks (ties averaged) —
    the definition — rather than via ``pandas.corr(method="spearman")``, which
    imports scipy (not in requirements-dev; the audit suite must run on the
    lean CI install, D-031).
    """
    s = pd.Series(np.asarray(signal, dtype="float64"))
    lbl = pd.Series(np.asarray(label, dtype="float64"))
    ok = s.notna() & lbl.notna()
    if int(ok.sum()) < min_obs:
        raise ValueError(f"only {int(ok.sum())} valid pairs; need >= {min_obs} for a meaningful IC")
    rs = s[ok].rank(method="average").to_numpy()
    rl = lbl[ok].rank(method="average").to_numpy()
    if np.ptp(rs) == 0 or np.ptp(rl) == 0:
        raise ValueError("signal or label is constant over the valid pairs; IC is undefined")
    return float(np.corrcoef(rs, rl)[0, 1])


def shuffle_trade_returns(trades: pd.DataFrame, *, seed: int) -> pd.DataFrame:
    """Pipeline-level label shuffle for audit #2 (SPEC §5).

    Rebuilds the price path from the same per-trade multiplicative returns in
    a random order, keeping timestamps, sides, and sizes untouched. Any signal
    honestly computed from the past has ~0 IC against forward returns of the
    shuffled path; a pipeline that peeks at the future keeps its IC — which is
    how the shuffle audit exposes it.
    """
    df = trades.sort_values(S.KNOWN_TS, kind="stable").reset_index(drop=True)
    prices = df[S.PRICE].to_numpy(dtype="float64")
    if len(prices) < 3:
        raise ValueError("need at least 3 trades to shuffle returns")
    rng = np.random.default_rng(seed)
    rel = prices[1:] / prices[:-1]
    shuffled = prices[0] * np.concatenate([[1.0], np.cumprod(rng.permutation(rel))])
    df[S.PRICE] = shuffled
    return S.validate(S.CHANNEL_TRADES, df)


SignalFn = Callable[[pd.DataFrame, pd.DatetimeIndex], np.ndarray]


def label_shuffled_ic(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex,
                      signal_fn: SignalFn, *, horizon: pd.Timedelta, seed: int) -> float:
    """Run one shuffle-audit round: shuffle → recompute signal → IC vs labels.

    ``signal_fn(shuffled_trades, eval_ts) -> np.ndarray`` is the pipeline under
    audit; it is recomputed on the shuffled data so leakage *through the
    pipeline* (not just a cached array) is what gets measured.
    """
    shuffled = shuffle_trade_returns(trades, seed=seed)
    signal = signal_fn(shuffled, eval_ts)
    label = forward_return(shuffled, eval_ts, horizon)
    return spearman_ic(signal, label)
