"""The regime chain, against closed-form answers.

The transition matrix is computed by uniformization rather than by a small-``dt``
approximation, so it is checkable *exactly*: for a two-state chain
``expm(Q·t)`` has a closed form, and this file compares against it rather than
against another numerical method. If uniformization were wrong, or truncated
too early, or the clip-and-renormalize step were papering over a real error,
these would fail.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from stress import markov, rng


def _two_state_closed_form(a: float, b: float, t: float) -> np.ndarray:
    """expm(Q·t) for Q = [[-a, a], [b, -b]], by hand."""
    total = a + b
    decay = math.exp(-total * t)
    return np.array(
        [
            [(b + a * decay) / total, (a - a * decay) / total],
            [(b - b * decay) / total, (a + b * decay) / total],
        ]
    )


def test_generator_from_mean_durations_is_the_reciprocal_rate():
    generator = markov.generator_matrix([0.5, 0.25])
    np.testing.assert_allclose(generator, [[-2.0, 2.0], [4.0, -4.0]])


def test_single_regime_generator_and_transition_are_degenerate():
    generator = markov.generator_matrix([1.0])
    np.testing.assert_array_equal(generator, [[0.0]])
    np.testing.assert_array_equal(markov.transition_matrix(generator, 0.01), [[1.0]])
    np.testing.assert_array_equal(markov.stationary_distribution(np.array([[1.0]])), [1.0])


@pytest.mark.parametrize("dt", [1.0 / 8760, 1.0 / 365, 1.0 / 12, 0.5])
def test_uniformization_matches_the_two_state_closed_form(dt):
    a, b = 1.0 / (120.0 / 365.0), 1.0 / (15.0 / 365.0)
    generator = markov.generator_matrix([120.0 / 365.0, 15.0 / 365.0])
    np.testing.assert_allclose(
        markov.transition_matrix(generator, dt), _two_state_closed_form(a, b, dt), atol=1e-14
    )


def test_transition_rows_are_probabilities():
    generator = markov.generator_matrix([0.4, 0.1, 0.05])
    transition = markov.transition_matrix(generator, 1.0 / 365)
    assert np.all(transition >= 0.0)
    np.testing.assert_allclose(transition.sum(axis=1), 1.0, atol=1e-15)


def test_stationary_distribution_matches_the_two_state_formula():
    # π = (b, a)/(a+b): the share of time in a regime is its duration over the
    # total cycle length — 120/(120+15) = 8/9 calm.
    generator = markov.generator_matrix([120.0 / 365.0, 15.0 / 365.0])
    transition = markov.transition_matrix(generator, 1.0 / 365)
    np.testing.assert_allclose(
        markov.stationary_distribution(transition), [120.0 / 135.0, 15.0 / 135.0], atol=1e-12
    )


def test_stationary_distribution_is_a_fixed_point():
    generator = markov.generator_matrix([0.4, 0.1, 0.05])
    transition = markov.transition_matrix(generator, 1.0 / 52)
    pi = markov.stationary_distribution(transition)
    np.testing.assert_allclose(pi @ transition, pi, atol=1e-14)
    assert pytest.approx(1.0, abs=1e-15) == pi.sum()


def test_stationary_distribution_is_independent_of_the_step_size():
    generator = markov.generator_matrix([0.4, 0.1, 0.05])
    coarse = markov.stationary_distribution(markov.transition_matrix(generator, 1.0 / 12))
    fine = markov.stationary_distribution(markov.transition_matrix(generator, 1.0 / 8760))
    np.testing.assert_allclose(coarse, fine, atol=1e-12)


def test_simulated_chain_reproduces_its_stationary_shares():
    generator = markov.generator_matrix([120.0 / 365.0, 15.0 / 365.0])
    transition = markov.transition_matrix(generator, 1.0 / 365)
    pi = markov.stationary_distribution(transition)
    states = markov.simulate_chain(
        transition, pi, 400, 900, rng.substream(5, rng.REGIME)
    )
    shares = np.bincount(states.ravel(), minlength=2) / states.size
    # 360k cells, but a persistent chain has far fewer independent visits than
    # cells; 0.01 absolute is loose enough for that and tight enough to catch a
    # transposed transition matrix (which would give 0.5/0.5 here).
    np.testing.assert_allclose(shares, pi, atol=0.01)


def test_simulated_chain_reproduces_its_mean_holding_times():
    # The property a transposed or mis-exponentiated matrix would break while
    # still getting the marginal shares right.
    durations = np.array([120.0 / 365.0, 15.0 / 365.0])
    dt = 1.0 / 365
    transition = markov.transition_matrix(markov.generator_matrix(durations), dt)
    states = markov.simulate_chain(
        transition, markov.stationary_distribution(transition), 200, 2000,
        rng.substream(6, rng.REGIME),
    )
    for k, expected_days in enumerate(durations * 365.0):
        in_regime = states == k
        # Expected holding time = (steps in regime) / (number of entries).
        entries = int((in_regime[:, 1:] & ~in_regime[:, :-1]).sum())
        observed_days = in_regime[:, 1:].sum() / entries
        assert observed_days == pytest.approx(expected_days, rel=0.10)


def test_simulate_chain_is_deterministic_for_a_seed():
    transition = markov.transition_matrix(markov.generator_matrix([0.3, 0.05]), 1.0 / 365)
    pi = markov.stationary_distribution(transition)
    first = markov.simulate_chain(transition, pi, 20, 50, rng.substream(9, rng.REGIME))
    second = markov.simulate_chain(transition, pi, 20, 50, rng.substream(9, rng.REGIME))
    assert first.tobytes() == second.tobytes()


def test_pinned_initial_state_is_honoured():
    transition = markov.transition_matrix(markov.generator_matrix([0.3, 0.05]), 1.0 / 365)
    states = markov.simulate_chain(
        transition, np.array([0.0, 1.0]), 50, 10, rng.substream(9, rng.REGIME)
    )
    assert np.all(states[:, 0] == 1)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(mean_duration_years=[]), "non-empty"),
        (dict(mean_duration_years=[0.5, 0.0]), "must be > 0"),
        (dict(mean_duration_years=[0.5, 0.5], routing=np.eye(2)), "diagonal must be zero"),
        (
            dict(mean_duration_years=[0.5, 0.5], routing=np.array([[0.0, 0.5], [1.0, 0.0]])),
            "must sum to 1",
        ),
        (dict(mean_duration_years=[0.5, 0.5], routing=np.zeros((3, 3))), "2x2"),
    ],
)
def test_generator_matrix_rejects_malformed_input(kwargs, message):
    with pytest.raises(ValueError, match=message):
        markov.generator_matrix(**kwargs)


def test_transition_matrix_rejects_a_non_positive_step():
    with pytest.raises(ValueError, match="dt must be > 0"):
        markov.transition_matrix(markov.generator_matrix([0.5, 0.5]), 0.0)
