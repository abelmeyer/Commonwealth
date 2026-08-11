"""A minimal fake replicating the ``supabase-py`` query-builder chain.

Same shape as ``tests/mission_control/fakes.py`` — reproduced here rather
than imported, since a chronicle worker session owns only ``chronicle/`` and
``tests/chronicle/`` and must not create a dependency on another track's
test helpers.

The fake models the one server behaviour the Chronicle's completeness depends
on: **PostgREST caps every response at ``max_rows`` and says nothing about it**
(``docs/redteam-report.md`` §6). A fake that returned every row regardless of
``.range()`` would make a pagination test unable to fail, which is worse than
having no test — so the cap is enforced here, and ``FakeSupabaseClient`` can
also be built in a deliberately broken mode that ignores ``.range()``
altogether.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional

#: The default PostgREST ``max-rows`` cap. Rows past it are dropped from the
#: response with no error and no marker of any kind.
DEFAULT_MAX_ROWS = 1000


class FakeQuery:
    def __init__(
        self,
        rows: "list[dict]",
        *,
        max_rows: int = DEFAULT_MAX_ROWS,
        honour_range: bool = True,
    ) -> None:
        self._rows = list(rows)
        self._max_rows = max_rows
        self._honour_range = honour_range
        self._start: Optional[int] = None
        self._end: Optional[int] = None

    def select(self, *_args: Any, **_kwargs: Any) -> "FakeQuery":
        return self

    def range(self, start: int, end: int) -> "FakeQuery":
        """PostgREST's inclusive-both-ends row range."""
        self._start, self._end = start, end
        return self

    def execute(self) -> SimpleNamespace:
        if self._honour_range and self._start is not None:
            window = self._rows[self._start : self._end + 1]
        else:
            window = list(self._rows)
        return SimpleNamespace(data=window[: self._max_rows])


class FakeSupabaseClient:
    """Holds canned rows per table name; ``.table(name)`` starts a FakeQuery."""

    def __init__(
        self,
        tables: "dict[str, list[dict]]",
        *,
        max_rows: int = DEFAULT_MAX_ROWS,
        honour_range: bool = True,
    ) -> None:
        self._tables = tables
        self._max_rows = max_rows
        self._honour_range = honour_range

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(
            self._tables.get(name, []),
            max_rows=self._max_rows,
            honour_range=self._honour_range,
        )
