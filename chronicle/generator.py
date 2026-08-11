"""Turn a set of :class:`chronicle.records.ChronicleEntry` into Markdown files.

This is the one place a status filter is allowed to exist (see the module
docstring in :mod:`chronicle.render`): :func:`select_kill_list` decides which
entries are "dead or frozen" for the kill-list page. It is a pure selection
— add entries in, never drop the ones that qualify — and it is exercised by
``tests/chronicle/test_honesty.py`` against a mixed victor/cryo/graveyard set.

Every other page (:func:`chronicle.render.render_index`,
:func:`chronicle.render.render_roster`, per-tribute pages) is built from the
*entire* entries sequence, unfiltered.

**And it is checked afterwards (C7).** "No code path can drop an entry" is a
claim about code; :func:`_reconcile` turns it into a claim about *this run*, by
counting what came in against what was rendered and reading the rendered text
back for every id it should contain. A discrepancy raises
:class:`~chronicle.errors.ChronicleReconciliationError` — the Chronicle refuses
to be published incomplete rather than being published quietly wrong.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Sequence

from chronicle.errors import ChronicleReconciliationError
from chronicle.records import DEAD_STATUSES, ChronicleEntry
from chronicle.render import (
    render_index,
    render_kill_list,
    render_sharpe_comparison,
    render_tribute_page,
    tribute_page_path,
)

#: Kept as the package's public name for the kill-list status set; the set
#: itself now lives with the records that are classified against it.
KILL_LIST_STATUSES = DEAD_STATUSES


def select_kill_list(entries: Sequence[ChronicleEntry]) -> "list[ChronicleEntry]":
    """Every entry currently dead (graveyard) or frozen (cryo). Additive only.

    Selection reads :attr:`chronicle.records.ChronicleEntry.classification`,
    which is the union of the tribute's normalized status and its verdict's own
    disposition. Before C7 this was ``tribute.status in {"graveyard","cryo"}``:
    an exact-match test that a miscased status, a whitespace-padded status, or a
    stale ``"judged"`` over a graveyard verdict would each defeat.

    It still does not second-guess a death *downward* — a graveyard tribute with
    an empty ``death`` block belongs here, since a missing cause is exactly the
    gap RULES §7 exists to surface rather than hide by exclusion.
    """
    return [e for e in entries if e.classification is not None]


def generate(entries: Sequence[ChronicleEntry], n_trials_global: int) -> Dict[str, str]:
    """Render every Chronicle page as an in-memory ``{relative path: text}`` map.

    Pure: no filesystem I/O. Every one of ``entries`` produces exactly one
    per-tribute page, with no status-based exclusion — see the package
    docstring in ``chronicle/__init__.py`` for why that is the deliverable —
    and :func:`_reconcile` proves it happened before the map is returned.
    """
    files: Dict[str, str] = {}
    files["index.md"] = render_index(entries, n_trials_global)
    files["kill_list.md"] = render_kill_list(select_kill_list(entries))
    files["sharpe_comparison.md"] = render_sharpe_comparison(entries)
    for entry in entries:
        files[tribute_page_path(entry.tribute.id)] = render_tribute_page(entry)
    _reconcile(entries, files)
    return files


def _reconcile(entries: Sequence[ChronicleEntry], files: Dict[str, str]) -> None:
    """Source entries vs. rendered output. Raises on any discrepancy.

    Four things are checked, and each corresponds to a way a tribute has
    actually been able to go missing rather than a hypothetical one:

    1. **Page count.** ``files`` is a dict keyed by page path, so two entries
       sharing an id would silently collapse into one page.
    2. **Page presence**, per entry, by the exact key a reader will look up.
    3. **Roster membership**: the id appears in the rendered ``index.md`` text.
       This reads the *output*, so it survives a future refactor of the roster
       renderer in a way that inspecting entries again would not.
    4. **Kill-list membership** for every entry classified as a death.

    Checking rendered text by substring is crude, and deliberately so: the
    failure it guards against is an entry never reaching the page at all, and a
    crude check that runs on every build beats a precise one nobody trusts.
    """
    pages = {path for path in files if path.startswith("tributes/")}
    if len(pages) != len(entries):
        raise ChronicleReconciliationError(
            f"{len(entries)} entries rendered {len(pages)} tribute pages: "
            f"{len(entries) - len(pages)} entry/entries were overwritten by a page-path "
            "collision (duplicate tribute id) and would not appear in the Chronicle"
        )

    index = files["index.md"]
    kill_list = files["kill_list.md"]
    missing_pages: "list[str]" = []
    missing_from_index: "list[str]" = []
    missing_from_kill_list: "list[str]" = []
    for entry in entries:
        tribute_id = entry.tribute.id
        if tribute_page_path(tribute_id) not in files:
            missing_pages.append(tribute_id)
        if tribute_id not in index:
            missing_from_index.append(tribute_id)
        if entry.classification in DEAD_STATUSES and tribute_id not in kill_list:
            missing_from_kill_list.append(tribute_id)

    problems = [
        (missing_pages, "have no per-tribute page"),
        (missing_from_index, "are missing from the rendered roster (index.md)"),
        (missing_from_kill_list, "are classified as deaths but missing from kill_list.md"),
    ]
    reported = [f"{ids} {what}" for ids, what in problems if ids]
    if reported:
        raise ChronicleReconciliationError(
            "the rendered Chronicle does not account for every entry it was given: "
            + "; ".join(reported)
            + ". RULES §7 requires every judged tribute to be reported, so this build stops "
            "rather than publishing an incomplete log"
        )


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
