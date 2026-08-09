"""Turn a set of :class:`chronicle.records.ChronicleEntry` into Markdown files.

This is the one place a status filter is allowed to exist (see the module
docstring in :mod:`chronicle.render`): :func:`select_kill_list` decides which
entries are "dead or frozen" for the kill-list page. It is a pure selection
— add entries in, never drop the ones that qualify — and it is exercised by
``tests/chronicle/test_honesty.py`` against a mixed victor/cryo/graveyard set.

Every other page (:func:`chronicle.render.render_index`,
:func:`chronicle.render.render_roster`, per-tribute pages) is built from the
*entire* entries sequence, unfiltered.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Sequence

from chronicle.records import ChronicleEntry
from chronicle.render import (
    render_index,
    render_kill_list,
    render_sharpe_comparison,
    render_tribute_page,
    tribute_page_path,
)

KILL_LIST_STATUSES = frozenset({"graveyard", "cryo"})


def select_kill_list(entries: Sequence[ChronicleEntry]) -> "list[ChronicleEntry]":
    """Every entry currently dead (graveyard) or frozen (cryo). Additive only.

    A tribute's status is the single source of truth for whether it belongs
    here — this function does not second-guess a graveyard tribute's status
    by, say, requiring a non-empty ``death`` block first, because an entry
    with a missing cause is exactly the kind of gap RULES §7 exists to
    surface, not hide by exclusion.
    """
    return [e for e in entries if e.tribute.status in KILL_LIST_STATUSES]


def generate(entries: Sequence[ChronicleEntry], n_trials_global: int) -> Dict[str, str]:
    """Render every Chronicle page as an in-memory ``{relative path: text}`` map.

    Pure: no filesystem I/O. Every one of ``entries`` produces exactly one
    per-tribute page, with no status-based exclusion — see the package
    docstring in ``chronicle/__init__.py`` for why that is the deliverable.
    """
    files: Dict[str, str] = {}
    files["index.md"] = render_index(entries, n_trials_global)
    files["kill_list.md"] = render_kill_list(select_kill_list(entries))
    files["sharpe_comparison.md"] = render_sharpe_comparison(entries)
    for entry in entries:
        files[tribute_page_path(entry.tribute.id)] = render_tribute_page(entry)
    return files


def write(output_dir: "str | Path", entries: Sequence[ChronicleEntry], n_trials_global: int) -> "list[Path]":
    """Render and write every Chronicle page under ``output_dir``.

    Thin I/O wrapper around :func:`generate` — all the logic worth testing
    lives there, this function only creates directories and writes text.
    Returns the list of paths written, for callers that want to log or verify.
    """
    output_dir = Path(output_dir)
    files = generate(entries, n_trials_global)
    written = []
    for relative_path, content in files.items():
        target = output_dir / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append(target)
    return written
