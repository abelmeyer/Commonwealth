"""Purged K-fold with embargo: leakage is provably removed (SPEC §8.2, AFML ch.7).

Protects three properties:
(1) no training sample's label interval ever overlaps a test fold's interval,
    and no training sample starts inside the embargo window after it —
    checked exhaustively, both directions (nothing leaks in, nothing safe is
    over-purged);
(2) against a naive K-fold, exactly the leaked neighbours are removed — the
    planted-leak case from the track charter;
(3) the SPEC §8 floor "embargo >= label horizon" is enforced, not advisory.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gamemaker.purged_cv import PurgedKFold, label_horizon


def make_label_times(n: int = 100, horizon: int = 5) -> pd.Series:
    """n samples on an integer clock; each label spans [t, t + horizon]."""
    t0 = np.arange(n)
    return pd.Series(t0 + horizon, index=t0)


def fold_interval(label_times: pd.Series, test_idx: np.ndarray) -> tuple:
    t0 = label_times.index.to_numpy()
    t1 = label_times.to_numpy()
    return t0[test_idx].min(), t1[test_idx].max()


# -- (1) the exhaustive no-leak / no-over-purge property ----------------------

@pytest.mark.parametrize("n_splits", [3, 4, 5])
def test_no_train_interval_overlaps_test_and_embargo_holds(n_splits):
    horizon = 5
    lt = make_label_times(100, horizon)
    t0 = lt.index.to_numpy()
    t1 = lt.to_numpy()
    embargo = horizon  # the default; spelled out so the assertions are explicit
    for train_idx, test_idx in PurgedKFold(n_splits=n_splits).split(lt):
        test_start, test_end = fold_interval(lt, test_idx)
        assert len(train_idx) > 0
        for i in train_idx:
            overlaps = t0[i] <= test_end and t1[i] >= test_start
            assert not overlaps, f"train sample {i} overlaps test [{test_start}, {test_end}]"
            if t0[i] > test_start:
                assert t0[i] > test_end + embargo, f"train sample {i} inside embargo"
        # The other direction: every non-test sample NOT in train really does
        # overlap or sit in the embargo — purging is surgical, not sloppy.
        dropped = set(range(len(lt))) - set(train_idx) - set(test_idx)
        for i in dropped:
            assert (t0[i] <= test_end + embargo) and (t1[i] >= test_start), (
                f"sample {i} was purged but neither overlaps nor is embargoed"
            )


def test_test_folds_partition_all_samples():
    lt = make_label_times(100)
    seen = []
    for _, test_idx in PurgedKFold(n_splits=5).split(lt):
        seen.extend(test_idx.tolist())
    assert sorted(seen) == list(range(100))
    assert len(seen) == len(set(seen))


def test_exact_train_sets_on_integer_clock():
    # 100 samples, horizon 5, K=5, default embargo=5. Middle fold tests 20..39:
    # its interval is [20, 44]; left neighbours 15..19 have labels reaching in,
    # 40..44 overlap outright, 45..49 start inside the embargo. So the train
    # set is exactly 0..14 and 50..99.
    lt = make_label_times(100, horizon=5)
    splits = list(PurgedKFold(n_splits=5).split(lt))
    train1 = splits[1][0].tolist()
    assert train1 == list(range(0, 15)) + list(range(50, 100))
    # First fold: nothing before it; embargo pushes train start to 30.
    assert splits[0][0].tolist() == list(range(30, 100))
    # Last fold: everything ending before t0=80 survives — 0..74.
    assert splits[4][0].tolist() == list(range(0, 75))


# -- (2) planted leak vs. naive K-fold ---------------------------------------

def test_naive_kfold_would_leak_and_purge_removes_exactly_those():
    lt = make_label_times(100, horizon=5)
    t0 = lt.index.to_numpy()
    t1 = lt.to_numpy()
    splits = list(PurgedKFold(n_splits=5).split(lt))
    train_idx, test_idx = splits[1]
    naive_train = np.setdiff1d(np.arange(100), test_idx)
    leaked = np.setdiff1d(naive_train, train_idx)
    assert leaked.tolist() == list(range(15, 20)) + list(range(40, 50))
    test_start, test_end = fold_interval(lt, test_idx)
    for i in leaked:
        overlaps = t0[i] <= test_end and t1[i] >= test_start
        embargoed = test_start < t0[i] <= test_end + 5
        assert overlaps or embargoed


# -- embargo semantics --------------------------------------------------------

def test_explicit_embargo_widens_the_exclusion():
    lt = make_label_times(100, horizon=5)
    splits = list(PurgedKFold(n_splits=5, embargo=10).split(lt))
    train_idx, test_idx = splits[1]  # test interval [20, 44], embargoed end 54
    assert 54 not in train_idx
    assert 55 in train_idx
    assert train_idx.tolist() == list(range(0, 15)) + list(range(55, 100))


def test_embargo_below_label_horizon_raises():
    lt = make_label_times(100, horizon=5)
    with pytest.raises(ValueError, match="SPEC §8"):
        list(PurgedKFold(n_splits=5, embargo=3).split(lt))


def test_default_embargo_is_the_label_horizon():
    lt = make_label_times(60, horizon=7)
    assert label_horizon(lt) == 7
    default = list(PurgedKFold(n_splits=3).split(lt))
    explicit = list(PurgedKFold(n_splits=3, embargo=7).split(lt))
    for (d_train, d_test), (e_train, e_test) in zip(default, explicit):
        assert d_train.tolist() == e_train.tolist()
        assert d_test.tolist() == e_test.tolist()


# -- datetime axis ------------------------------------------------------------

def test_datetime_axis_purges_and_embargoes():
    t0 = pd.date_range("2026-01-01", periods=60, freq="D")
    lt = pd.Series(t0 + pd.Timedelta(days=3), index=t0)
    assert label_horizon(lt) == pd.Timedelta(days=3)
    embargo = pd.Timedelta(days=3)
    for train_idx, test_idx in PurgedKFold(n_splits=4, embargo=embargo).split(lt):
        test_start = lt.index[test_idx].min()
        test_end = lt.iloc[test_idx].max()
        for i in train_idx:
            assert not (lt.index[i] <= test_end and lt.iloc[i] >= test_start)
            if lt.index[i] > test_start:
                assert lt.index[i] > test_end + embargo


# -- input validation ---------------------------------------------------------

def test_unsorted_index_rejected():
    lt = pd.Series([8, 6, 7], index=[3, 1, 2])
    with pytest.raises(ValueError, match="sorted"):
        list(PurgedKFold(n_splits=2).split(lt))


def test_label_ending_before_start_rejected():
    lt = pd.Series([0, 1, 1], index=[1, 2, 3])
    with pytest.raises(ValueError, match="t1 < t0"):
        list(PurgedKFold(n_splits=2).split(lt))


def test_nan_labels_rejected():
    lt = pd.Series([5.0, np.nan, 7.0], index=[0, 1, 2])
    with pytest.raises(ValueError, match="NaN"):
        list(PurgedKFold(n_splits=2).split(lt))


def test_bad_n_splits_rejected():
    with pytest.raises(ValueError):
        PurgedKFold(n_splits=1)
    with pytest.raises(ValueError):
        PurgedKFold(n_splits=2.5)


def test_more_splits_than_samples_rejected():
    lt = make_label_times(4)
    with pytest.raises(ValueError, match="cannot split"):
        list(PurgedKFold(n_splits=5).split(lt))


def test_non_series_rejected():
    with pytest.raises(TypeError):
        list(PurgedKFold().split([1, 2, 3]))
