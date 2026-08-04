"""Purged K-fold cross-validation with embargo (AFML ch.7; SPEC §8 Gamemaker 2).

Financial labels span time: an observation made at t0 is labeled by what
happens up to t1 (the label horizon). Ordinary K-fold leaks: a training
sample whose label window overlaps the test fold has seen part of the test
answer. Two defenses, per López de Prado:

* **Purging** — drop from the training set every sample whose label interval
  [t0, t1] overlaps the test fold's interval [min test t0, max test t1].
* **Embargo** — additionally drop training samples that *begin* within an
  embargo period after the test fold ends, so serial correlation that
  outlives the label cannot leak backwards. SPEC §8 requires the embargo to
  be at least the label horizon; this module enforces that (an embargo
  shorter than the longest label raises).

Folds are contiguous in time and never shuffled. Overlap is judged
inclusively (a label ending exactly when the test fold starts is purged) —
when in doubt, drop the sample.

Implemented from the book, not imported (D-010).
"""
from __future__ import annotations

from typing import Any, Iterator, Optional, Tuple

import numpy as np
import pandas as pd


def label_horizon(label_times: pd.Series) -> Any:
    """The longest label span, max(t1 - t0) — the SPEC §8 embargo floor."""
    _validate_label_times(label_times)
    t0 = label_times.index.to_numpy()
    t1 = label_times.to_numpy()
    return (t1 - t0).max()


def _validate_label_times(label_times: pd.Series) -> None:
    if not isinstance(label_times, pd.Series):
        raise TypeError("label_times must be a pandas Series (index=t0, values=t1)")
    if len(label_times) == 0:
        raise ValueError("label_times is empty")
    if label_times.isna().any():
        raise ValueError("label_times contains NaN/NaT — every sample needs a label end")
    if not label_times.index.is_monotonic_increasing:
        raise ValueError("label_times index (t0) must be sorted ascending — folds are temporal")
    t0 = label_times.index.to_numpy()
    t1 = label_times.to_numpy()
    if (t1 < t0).any():
        raise ValueError("found t1 < t0 — a label cannot end before its observation starts")


class PurgedKFold:
    """K-fold splitter over label intervals, with purging and embargo.

    Parameters
    ----------
    n_splits:
        Number of contiguous test folds (>= 2).
    embargo:
        Time (same dtype as ``t1 - t0``: a number for numeric axes, a
        ``pd.Timedelta`` for datetime axes) appended after each test fold
        during which training samples may not *start*. ``None`` (default)
        uses ``label_horizon(label_times)``, the SPEC §8 minimum. An explicit
        embargo below that floor raises at split time.
    """

    def __init__(self, n_splits: int = 5, embargo: Optional[Any] = None) -> None:
        if int(n_splits) != n_splits or n_splits < 2:
            raise ValueError(f"n_splits must be an integer >= 2, got {n_splits!r}")
        self.n_splits = int(n_splits)
        self.embargo = embargo

    def split(self, label_times: pd.Series) -> Iterator[Tuple[np.ndarray, np.ndarray]]:
        """Yield (train_indices, test_indices) positional-index pairs.

        ``label_times``: index = t0 (observation time), values = t1 (label
        end). Test folds partition the samples in time order; each fold's
        training set is everything that neither overlaps the test interval
        nor starts inside the embargo window after it.
        """
        _validate_label_times(label_times)
        n = len(label_times)
        if n < self.n_splits:
            raise ValueError(f"cannot split {n} samples into {self.n_splits} folds")

        t0 = label_times.index.to_numpy()
        t1 = label_times.to_numpy()
        horizon = (t1 - t0).max()
        embargo = self.embargo if self.embargo is not None else horizon
        if embargo < horizon:
            raise ValueError(
                f"embargo {embargo!r} is shorter than the label horizon {horizon!r}; "
                "SPEC §8 requires embargo >= label horizon"
            )

        for test_idx in np.array_split(np.arange(n), self.n_splits):
            test_start = t0[test_idx[0]]
            test_end = t1[test_idx].max()
            # Keep a training sample only if its label ends strictly before the
            # test interval opens, or it starts strictly after the embargoed end.
            keep = (t1 < test_start) | (t0 > test_end + embargo)
            yield np.flatnonzero(keep), test_idx
