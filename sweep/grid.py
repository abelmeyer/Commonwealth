"""The declared parameter grid — pre-registration applied to sweeps.

A sweep's multiple-testing burden is set by how many cells were TRIED, so the
grid is declared once, up front, and is immutable from then on: there is no
method that adds, removes or edits a cell, and the cell list handed out is
always a copy. "I'll just try a few more values" mid-run is exactly the
silent N-inflation the DSR exists to punish — a new idea is a new grid, a
new ``SweepHarness``, and more registered trials.

Cell parameter names starting with ``sweep_`` are reserved for the harness's
own registration bookkeeping (``sweep_id``, ``sweep_cell_index``,
``sweep_planned_cells``) and refused here, so a cell parameter can never
shadow the audit trail.
"""
from __future__ import annotations

import itertools
from typing import Any, Dict, Iterator, List, Mapping, Sequence

RESERVED_PREFIX = "sweep_"


def _canonical(params: Mapping[str, Any]) -> tuple:
    """Order-independent identity of one cell, for duplicate detection."""
    return tuple(sorted((str(k), repr(v)) for k, v in params.items()))


class ParameterGrid:
    """An immutable, duplicate-free sequence of parameter cells.

    Build from an explicit cell list, or from axes via :meth:`from_axes`.
    Iteration order is the declaration order and is stable — it is the order
    cells are registered and run in, and the ``sweep_cell_index`` each trial
    carries forever.
    """

    def __init__(self, cells: Sequence[Mapping[str, Any]]) -> None:
        if not cells:
            raise ValueError("a grid needs at least one cell — nothing to sweep")
        frozen: List[Dict[str, Any]] = []
        seen: set = set()
        for i, cell in enumerate(cells):
            if not isinstance(cell, Mapping) or not cell:
                raise ValueError(f"cell {i} must be a non-empty mapping, got {cell!r}")
            for name in cell:
                if str(name).startswith(RESERVED_PREFIX):
                    raise ValueError(
                        f"cell {i} uses reserved parameter name {name!r} — names "
                        f"starting with {RESERVED_PREFIX!r} belong to the harness's "
                        "registration bookkeeping"
                    )
            key = _canonical(cell)
            if key in seen:
                raise ValueError(
                    f"cell {i} duplicates an earlier cell ({dict(cell)!r}) — a "
                    "declared grid is a set of distinct hypotheses; re-running a "
                    "cell is a new sweep, not a bigger grid"
                )
            seen.add(key)
            frozen.append(dict(cell))
        self._cells: tuple = tuple(frozen)

    @classmethod
    def from_axes(cls, axes: Mapping[str, Sequence[Any]]) -> "ParameterGrid":
        """Cartesian product of ``axes`` in their declared key order."""
        if not axes:
            raise ValueError("axes must be a non-empty mapping of name -> values")
        names = list(axes)
        for name in names:
            if not isinstance(axes[name], Sequence) or isinstance(axes[name], (str, bytes)):
                raise ValueError(f"axis {name!r} must be a sequence of values, got {axes[name]!r}")
            if len(axes[name]) == 0:
                raise ValueError(f"axis {name!r} is empty")
        cells = [dict(zip(names, combo)) for combo in itertools.product(*(axes[n] for n in names))]
        return cls(cells)

    def __len__(self) -> int:
        return len(self._cells)

    def __iter__(self) -> Iterator[Dict[str, Any]]:
        return (dict(cell) for cell in self._cells)

    def __getitem__(self, index: int) -> Dict[str, Any]:
        return dict(self._cells[index])

    def __repr__(self) -> str:
        return f"ParameterGrid(n_cells={len(self._cells)})"
