"""observatory.metrics: the append-only metric-name / regime-id contract."""
from __future__ import annotations

import pytest

from observatory import metrics as M


def test_regime_labels_are_unique():
    assert len(M.REGIME_LABELS) == len(set(M.REGIME_LABELS))


def test_label_to_id_round_trips_every_label():
    for expected_id, label in enumerate(M.REGIME_LABELS):
        assert M.label_to_id(label) == expected_id
        assert M.id_to_label(expected_id) == label


def test_label_to_id_unknown_label_raises():
    with pytest.raises(KeyError):
        M.label_to_id("not_a_real_regime")


def test_calm_is_id_zero():
    # Pinned deliberately: REGIME_ID is a float encoding read by
    # lifecycle.predicates / manifests, so its zero value being the "no
    # regime tripped" case is worth locking down explicitly.
    assert M.label_to_id(M.REGIME_CALM) == 0


def test_metric_name_constants_are_distinct_strings():
    names = [M.REALIZED_VOL, M.FUNDING_STRESS, M.LIQUIDITY_PROXY, M.GROWTH_PROXY,
             M.REGIME_CONFIDENCE, M.REGIME_ID]
    assert len(names) == len(set(names))
    assert all(isinstance(n, str) and n for n in names)
