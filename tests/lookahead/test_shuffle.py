"""Lookahead audit #2 — shuffle test (SPEC §5). LIVE as of Track F.

Rebuild the price path from label-shuffled (permuted) returns, re-run the
signal pipeline on the shuffled data, and require ~0 information coefficient
against forward returns. Shuffled returns are serially independent, so any
honestly-causal signal carries no information about what comes next; a
pipeline that peeks keeps predicting its own future and its IC survives the
shuffle — that survival is the leak detector.

The shuffle is applied to the *data*, and the signal is *recomputed* on it
(cornucopia.loaders.features.label_shuffled_ic), so leakage anywhere in the
pipeline — not just a cached signal array — is what gets measured. Data is
synthetic (tools/synth_market_data.py) through the real MemoryStore/PITLoader
path; no live data (D-031).

Verdict rule, over ``N_SHUFFLES`` deterministic shuffles:
mean |IC| < 0.12 and every |IC| < 0.30. With ~113 non-overlapping evaluation
points the null sd of a Spearman IC is ~0.094; the mean bound catches weaker,
systematic leaks and the per-shuffle bound catches a single blatant one.

**Why 20 shuffles, and why BOTH bounds moved with it** (D-086, D-092). The
audit's sensitivity was measured, not assumed: at 5 shuffles its own noise
floor left it blind to any leak conferring less than roughly a 70% directional
hit rate — and 60% directional accuracy is an extraordinary real trading edge,
so the blind spot was both profitable and invisible. More shuffles shrink that
floor as 1/√N.

But the two clauses move in OPPOSITE directions as N rises, which is the trap:

* the **mean** bound gets safer — the null sd of mean|IC| falls from 0.025 at
  N=5 to 0.013 at N=20, so the bound can tighten and still be further from the
  null than before;
* the **per-shuffle max** bound gets *riskier* — a maximum over more draws is
  more likely to cross a fixed line by chance. Left at 0.25, raising N to 20
  would have taken the family-wise false-positive rate from 3.9% to **14.5%**,
  failing roughly one honest tribute in seven.

So both moved together, holding the false-positive rate at or below its old
level while improving detection:

  N=5,  mean<0.15, max<0.25 -> mean bound 2.96σ from null, family-wise FP 3.9%
  N=20, mean<0.12, max<0.30 -> mean bound 3.54σ from null, family-wise FP 2.8%

Strictly better on both axes. (0.112 would match the old FP rate exactly with
more detection still; 0.12 is the conservative choice.) Neither threshold is
pre-registered in RULES.md, so this is a tuning decision, not an amendment.

**Proof the audit can fail**: two planted leaky pipelines below — a full peek
(signal = the label) and a subtle 1-second peek into a 5-second horizon — are
asserted to FAIL this verdict. The honest pipeline passes it.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.loaders import MemoryStore, PITLoader  # noqa: E402
from cornucopia.loaders import features as F  # noqa: E402
from cornucopia.recorder import schemas as S  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

T0 = pd.Timestamp("2026-01-01T00:00:00Z")
WINDOW = pd.Timedelta(seconds=5)
HORIZON = pd.Timedelta(seconds=5)
N_SHUFFLES = 20
MEAN_ABS_IC_BOUND = 0.12
MAX_ABS_IC_BOUND = 0.30


@pytest.fixture(scope="module")
def trades():
    store = MemoryStore()
    store.ingest(S.CHANNEL_TRADES, M.generate_trades(periods=2400, freq="250ms", seed=42))
    loader = PITLoader(store)
    df = loader.load_trades(M.DEFAULT_VENUE, M.DEFAULT_SYMBOL,
                            T0, T0 + pd.Timedelta(seconds=600))
    assert len(df) == 2400
    return df


@pytest.fixture(scope="module")
def eval_grid():
    # 5s spacing == the label horizon: labels do not overlap, so the null
    # distribution of the IC is the clean 1/sqrt(n) one the bounds assume.
    return pd.date_range(T0 + pd.Timedelta(seconds=20), T0 + pd.Timedelta(seconds=580),
                         freq="5s", tz="UTC")


def _shuffled_ics(trades: pd.DataFrame, eval_grid: pd.DatetimeIndex, signal_fn) -> list:
    return [
        F.label_shuffled_ic(trades, eval_grid, signal_fn, horizon=HORIZON, seed=seed)
        for seed in range(N_SHUFFLES)
    ]


def _verdict(ics) -> bool:
    """The audit's pass rule; shared by the honest test and the tripwires."""
    abs_ics = np.abs(ics)
    return bool(abs_ics.mean() < MEAN_ABS_IC_BOUND and abs_ics.max() < MAX_ABS_IC_BOUND)


def _honest_signal(df: pd.DataFrame, ts: pd.DatetimeIndex) -> np.ndarray:
    """The pipeline under audit: trailing return, computed on known_ts only."""
    return F.trailing_return(df, ts, WINDOW)


def test_honest_pipeline_has_no_ic_on_shuffled_labels(trades, eval_grid):
    ics = _shuffled_ics(trades, eval_grid, _honest_signal)
    assert _verdict(ics), (
        f"shuffle audit FAILED: ICs {np.round(ics, 4).tolist()} — the pipeline "
        "retains predictive power on serially-independent shuffled returns, "
        "which is only possible if it leaks the future"
    )


def test_shuffle_ics_are_deterministic(trades, eval_grid):
    """The audit is reproducible — a flaky leak detector protects nothing."""
    a = _shuffled_ics(trades, eval_grid, _honest_signal)
    b = _shuffled_ics(trades, eval_grid, _honest_signal)
    assert a == b


# --- proof the audit can fail: planted leaky pipelines ----------------------

def _leaky_full_peek(df: pd.DataFrame, ts: pd.DatetimeIndex) -> np.ndarray:
    """PLANTED VIOLATION: the signal is the forward return itself."""
    return F.forward_return(df, ts, HORIZON)


def _leaky_subtle_peek(df: pd.DataFrame, ts: pd.DatetimeIndex) -> np.ndarray:
    """PLANTED VIOLATION: honest signal plus a 1s peek into a 5s horizon —
    the small-alignment-bug class of leak, much weaker than a full peek."""
    return F.forward_return(df, ts, pd.Timedelta(seconds=1))


@pytest.mark.parametrize("leaky_fn", [_leaky_full_peek, _leaky_subtle_peek],
                         ids=["full_peek", "subtle_1s_peek"])
def test_audit_catches_planted_leaky_pipeline(trades, eval_grid, leaky_fn):
    ics = _shuffled_ics(trades, eval_grid, leaky_fn)
    assert not _verdict(ics), (
        f"the shuffle audit passed a deliberately leaky pipeline (ICs "
        f"{np.round(ics, 4).tolist()}) — it would also pass a real leak"
    )


def test_full_peek_ic_is_essentially_one(trades, eval_grid):
    """Sanity on the detector's dynamic range: a total leak scores ~1.0."""
    ics = _shuffled_ics(trades, eval_grid, _leaky_full_peek)
    assert min(ics) > 0.9
