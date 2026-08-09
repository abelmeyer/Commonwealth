"""Substream derivation: the reproducibility contract, tested at its source.

Everything else in this package inherits determinism from here, so this file
pins the three properties the rest depend on: same inputs give the same
generator, different names give unrelated streams, and creating a stream has
no side effect on any other stream or on global NumPy state.
"""
from __future__ import annotations

import numpy as np
import pytest

from stress import rng


def test_same_seed_and_name_gives_identical_draws():
    first = rng.substream(11, rng.DIFFUSION).standard_normal(1000)
    second = rng.substream(11, rng.DIFFUSION).standard_normal(1000)
    assert first.tobytes() == second.tobytes()


def test_different_names_give_different_streams():
    draws = {
        name: rng.substream(11, name).standard_normal(500).tobytes()
        for name in rng.STREAM_NAMES
    }
    assert len(set(draws.values())) == len(rng.STREAM_NAMES)


def test_different_seeds_give_different_streams():
    a = rng.substream(11, rng.DIFFUSION).standard_normal(500)
    b = rng.substream(12, rng.DIFFUSION).standard_normal(500)
    assert a.tobytes() != b.tobytes()


def test_creation_order_does_not_matter():
    # The whole point of derivation-by-name: a caller that creates the funding
    # stream first must still get the same diffusion draws.
    rng.substream(7, rng.FUNDING).standard_normal(10)
    late = rng.substream(7, rng.DIFFUSION).standard_normal(100)
    early = rng.substream(7, rng.DIFFUSION).standard_normal(100)
    assert late.tobytes() == early.tobytes()


def test_substreams_do_not_touch_global_numpy_state():
    np.random.seed(0)
    before = np.random.random(5)
    np.random.seed(0)
    rng.substream(3, rng.REGIME).random(1000)
    after = np.random.random(5)
    np.testing.assert_array_equal(before, after)


def test_unknown_stream_name_is_an_error():
    with pytest.raises(KeyError, match="unknown stress substream"):
        rng.substream(1, "diffsion")


def test_negative_seed_is_an_error():
    with pytest.raises(ValueError, match="non-negative"):
        rng.substream(-1, rng.DIFFUSION)


def test_stream_ids_are_a_stable_wire_format():
    # Renumbering silently changes every path ever generated under a seed.
    # If this list must change, that is a DECISIONS entry, not a refactor.
    assert rng.STREAM_NAMES == (
        "diffusion",
        "regime",
        "idio_jump_counts",
        "idio_jump_sizes",
        "systemic_jump_counts",
        "systemic_jump_sizes",
        "funding",
    )
