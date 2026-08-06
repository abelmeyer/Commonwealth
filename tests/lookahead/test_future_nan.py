"""Lookahead audit #1 — future-NaN test (SPEC §5). LIVE as of Track F.

Erase every row with ``known_ts > t`` (values → NaN, timestamps → NaT: the
future does not exist) and assert every feature value at times ≤ t is
**byte-identical** to the value computed with the future present. Any
difference means some feature reached past ``t`` — through ``event_ts``, a
future-inclusive window, or any other channel.

The audit runs against the real pipeline: synthetic recorded frames
(tools/synth_market_data.py) → MemoryStore → PITLoader →
cornucopia.loaders.features. No live data (D-031).

**Proof the audit can fail** (a lookahead test that cannot fail is worse than
a skip): two deliberately leaky features are planted below —
one keyed on ``event_ts`` (sees boundary rows already emitted but not yet
received) and one whose window reaches forward — and the same byte-identity
check is asserted to REJECT both. The loader's two-timestamp guard is likewise
proven against ``--planted-leak`` frames, which it must refuse to serve.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.loaders import MemoryStore, PITLoader, PITViolation  # noqa: E402
from cornucopia.loaders import features as F  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

T0 = pd.Timestamp("2026-01-01T00:00:00Z")
SPAN = pd.Timedelta(seconds=100)          # 400 ticks @ 250ms
WINDOW = pd.Timedelta(seconds=5)


@pytest.fixture(scope="module")
def loaded():
    """Synthetic recorded data pulled through the real PIT load path."""
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(periods=400, freq="250ms", seed=42))
    store.ingest(S.CHANNEL_BOOK, M.generate_book(periods=400, freq="250ms", seed=42, depth_levels=3))
    loader = PITLoader(store)
    trades = loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, T0, T0 + SPAN)
    book = loader.load_book(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, T0, T0 + SPAN)
    assert not trades.empty and not book.empty
    return trades, book


def _erase_future(df: pd.DataFrame, t: pd.Timestamp) -> pd.DataFrame:
    """Rows with known_ts > t become all-NaN/NaT — the future does not exist."""
    out = df.copy()
    mask = out[S.KNOWN_TS] > t
    assert mask.any(), "cutoff must actually erase something or the audit is vacuous"
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out.loc[mask, col] = pd.NaT
        else:
            if pd.api.types.is_bool_dtype(out[col]):
                out[col] = out[col].astype(object)
            out.loc[mask, col] = np.nan
    return out


def _feature_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_numpy(dtype="float64").tobytes()


_CUTOFF_SECONDS = [30, 60, 89]


@pytest.mark.parametrize("cutoff_s", _CUTOFF_SECONDS)
def test_features_at_t_are_byte_identical_after_future_nan(loaded, cutoff_s):
    trades, book = loaded
    t = T0 + pd.Timedelta(seconds=cutoff_s)
    eval_ts = pd.date_range(T0 + pd.Timedelta(seconds=10), t, freq="500ms", tz="UTC")

    with_future = F.compute_features(trades, book, eval_ts, WINDOW)
    without_future = F.compute_features(
        _erase_future(trades, t), _erase_future(book, t), eval_ts, WINDOW
    )

    assert with_future.notna().to_numpy().any(), "audit must compare real values, not all-NaN"
    assert _feature_bytes(with_future) == _feature_bytes(without_future), (
        f"features at times <= {t} changed when the future was erased — "
        "some feature is reading known_ts > t"
    )


# --- proof the audit can fail: planted leaky features -----------------------

def _leaky_event_ts_price(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex) -> np.ndarray:
    """PLANTED VIOLATION: last price keyed on event_ts. At any t between a
    trade's event_ts and its known_ts (feed latency), this sees a print the
    desk could not yet have received."""
    return F.price_asof(trades, eval_ts, ts_col=S.EVENT_TS)


def _leaky_forward_window_volume(trades: pd.DataFrame, eval_ts: pd.DatetimeIndex) -> np.ndarray:
    """PLANTED VIOLATION: signed volume over (t, t + window] — a window that
    reaches forward (the shift(-1) class of bug)."""
    return F.signed_volume(trades, eval_ts + WINDOW, WINDOW)


@pytest.mark.parametrize("leaky_fn", [_leaky_event_ts_price, _leaky_forward_window_volume],
                         ids=["event_ts_keyed", "forward_window"])
def test_audit_catches_planted_leaky_feature(loaded, leaky_fn):
    trades, _ = loaded
    t = T0 + pd.Timedelta(seconds=60)
    # evaluate ON event timestamps: for the event_ts-keyed leak this is exactly
    # where a print exists whose known_ts (event + feed latency) is still ahead.
    eval_ts = pd.DatetimeIndex(trades[S.EVENT_TS][(trades[S.EVENT_TS] > T0 + pd.Timedelta(seconds=10))
                                                  & (trades[S.EVENT_TS] <= t)])

    with_future = leaky_fn(trades, eval_ts)
    without_future = leaky_fn(_erase_future(trades, t), eval_ts)

    assert with_future.tobytes() != without_future.tobytes(), (
        "the audit failed to catch a deliberately leaky feature — "
        "it would also miss a real one"
    )


def test_honest_features_pass_on_the_same_adversarial_grid(loaded):
    """The tripwire grid (eval on event timestamps) is not itself what trips
    the leaky features: honest known_ts features stay byte-identical there."""
    trades, book = loaded
    t = T0 + pd.Timedelta(seconds=60)
    eval_ts = pd.DatetimeIndex(trades[S.EVENT_TS][(trades[S.EVENT_TS] > T0 + pd.Timedelta(seconds=10))
                                                  & (trades[S.EVENT_TS] <= t)])
    a = F.compute_features(trades, book, eval_ts, WINDOW)
    b = F.compute_features(_erase_future(trades, t), _erase_future(book, t), eval_ts, WINDOW)
    assert _feature_bytes(a) == _feature_bytes(b)


# --- the loader-level guard against recorder-side leaks ---------------------

def test_loader_refuses_planted_leak_frames():
    """known_ts < event_ts rows (synth --planted-leak) never reach features."""
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES,
                 M.generate_trades(periods=200, seed=7, planted_leak=True, leak_frac=0.05))
    loader = PITLoader(store)
    with pytest.raises(PITViolation, match="two-timestamp"):
        loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL, T0, T0 + SPAN)
