"""Parameter-plateau check against surfaces with known shapes (RULES §2, SPEC §8.6).

The pre-registered rule: over the ±50% parameter neighborhood, the maximum
Sharpe must sit within 30% of the neighborhood median, and the median must
be positive. A flat-with-noise surface passes; a needle fails; a surface
whose typical neighbor loses money fails even if one cell spikes.
"""
from __future__ import annotations

import numpy as np
import pytest

from gamemaker.plateau import PlateauResult, perturbation_grid, plateau_check


# -- the verdict --------------------------------------------------------------

def test_flat_surface_passes():
    surface = [1.0, 1.02, 0.98, 1.05, 0.97, 1.01, 1.0, 0.99, 1.03]
    result = plateau_check(surface)
    assert result.passed
    assert result.median_sharpe == pytest.approx(1.0)
    assert result.max_sharpe == pytest.approx(1.05)


def test_sharp_peak_fails():
    surface = [0.5] * 8 + [2.0]  # the swept optimum towers over its neighbors
    result = plateau_check(surface)
    assert not result.passed
    assert result.max_sharpe == pytest.approx(2.0)
    assert result.median_sharpe == pytest.approx(0.5)


def test_exact_30_percent_boundary_passes_and_just_over_fails():
    assert plateau_check([1.0, 1.0, 1.0, 1.0, 1.3]).passed  # max == 1.3·median
    assert not plateau_check([1.0, 1.0, 1.0, 1.0, 1.31]).passed


def test_negative_median_fails_even_with_a_positive_spike():
    result = plateau_check([-0.1, -0.2, -0.15, -0.1, 1.0])
    assert not result.passed


def test_zero_median_fails():
    assert not plateau_check([0.0, 0.0, 0.0, 0.0, 0.5]).passed


def test_uniformly_negative_neighborhood_fails():
    assert not plateau_check([-0.5, -0.4, -0.45]).passed


def test_result_records_inputs():
    result = plateau_check([1.0, 1.1, 0.9], tolerance=0.25)
    assert isinstance(result, PlateauResult)
    assert result.n_cells == 3
    assert result.tolerance == 0.25


def test_validation():
    with pytest.raises(ValueError, match="3 neighborhood cells"):
        plateau_check([1.0, 1.1])
    with pytest.raises(ValueError, match="NaN"):
        plateau_check([1.0, np.nan, 1.1])
    with pytest.raises(ValueError, match="tolerance"):
        plateau_check([1.0, 1.0, 1.0], tolerance=0.0)
    with pytest.raises(ValueError, match="tolerance"):
        plateau_check([1.0, 1.0, 1.0], tolerance=1.5)


# -- the ±50% grid ------------------------------------------------------------

def test_grid_covers_the_pm50_box_and_includes_the_center():
    grid = perturbation_grid({"lookback": 10.0, "threshold": 2.0}, n_steps=3)
    assert len(grid) == 9
    lookbacks = sorted({cell["lookback"] for cell in grid})
    thresholds = sorted({cell["threshold"] for cell in grid})
    assert lookbacks == pytest.approx([5.0, 10.0, 15.0])
    assert thresholds == pytest.approx([1.0, 2.0, 3.0])
    assert {"lookback": 10.0, "threshold": 2.0} in grid


def test_grid_handles_negative_parameters():
    grid = perturbation_grid({"beta": -10.0}, n_steps=3)
    assert sorted(cell["beta"] for cell in grid) == pytest.approx([-15.0, -10.0, -5.0])


def test_grid_rejects_zero_and_nonfinite_parameters():
    with pytest.raises(ValueError, match="perturbed multiplicatively"):
        perturbation_grid({"offset": 0.0})
    with pytest.raises(ValueError, match="perturbed multiplicatively"):
        perturbation_grid({"offset": float("nan")})


def test_grid_rejects_even_or_tiny_step_counts():
    with pytest.raises(ValueError, match="odd"):
        perturbation_grid({"a": 1.0}, n_steps=4)
    with pytest.raises(ValueError, match="odd"):
        perturbation_grid({"a": 1.0}, n_steps=1)


def test_grid_rejects_combinatorial_explosion():
    params = {f"p{i}": 1.0 for i in range(3)}
    with pytest.raises(ValueError, match="max_cells"):
        perturbation_grid(params, n_steps=25)
    assert len(perturbation_grid(params, n_steps=25, max_cells=20_000)) == 25**3


def test_grid_rejects_empty_params():
    with pytest.raises(ValueError, match="empty"):
        perturbation_grid({})
