"""Grid hygiene (Track J): declared up front, immutable, duplicate-free."""
from __future__ import annotations

import pytest

from sweep.grid import ParameterGrid


def test_from_axes_builds_full_cartesian_product_in_declared_order():
    grid = ParameterGrid.from_axes({"lookback": [5, 10, 20], "size": [0.5, 1.0]})
    assert len(grid) == 6
    cells = list(grid)
    assert cells[0] == {"lookback": 5, "size": 0.5}
    assert cells[1] == {"lookback": 5, "size": 1.0}
    assert cells[-1] == {"lookback": 20, "size": 1.0}
    # every combination exactly once
    assert len({(c["lookback"], c["size"]) for c in cells}) == 6


def test_explicit_cells_keep_declaration_order():
    cells = [{"a": 1}, {"a": 2}, {"a": 3}]
    grid = ParameterGrid(cells)
    assert list(grid) == cells
    assert grid[1] == {"a": 2}


@pytest.mark.parametrize(
    "bad",
    [
        [],  # empty grid
        [{}],  # empty cell
        [{"a": 1}, {"a": 1}],  # duplicate cell
        [{"a": 1}, {"a": 2}, {"a": 1}],  # duplicate later on
        [{"sweep_id": "x"}],  # reserved harness key
        [{"sweep_cell_index": 0}],
        [{"a": 1, "sweep_planned_cells": 4}],
        ["not-a-mapping"],
    ],
)
def test_refuses_malformed_grids(bad):
    with pytest.raises((ValueError, TypeError)):
        ParameterGrid(bad)


def test_duplicate_detection_is_key_order_independent():
    with pytest.raises(ValueError):
        ParameterGrid([{"a": 1, "b": 2}, {"b": 2, "a": 1}])


@pytest.mark.parametrize("axes", [{}, {"a": []}, {"a": "abc"}])
def test_from_axes_refuses_malformed_axes(axes):
    with pytest.raises(ValueError):
        ParameterGrid.from_axes(axes)


def test_grid_exposes_no_mutating_api():
    """Cells are declared once; there must not even be a method to add more."""
    mutators = ("add", "append", "extend", "insert", "update", "remove",
                "pop", "clear", "setitem", "delitem")
    offenders = [
        name for name in dir(ParameterGrid)
        if any(m in name.lower() for m in mutators)
    ]
    assert offenders == []


def test_handed_out_cells_are_copies():
    grid = ParameterGrid([{"a": 1}])
    grid[0]["a"] = 999
    assert grid[0] == {"a": 1}
    cell = next(iter(grid))
    cell["a"] = 999
    assert list(grid) == [{"a": 1}]
