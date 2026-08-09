"""Build Dataview-valid YAML frontmatter blocks (SPEC §16, CLAUDE.md item 6).

Obsidian reads this repo as a vault, and Dataview queries the Graveyard and
Cryochamber pages by frontmatter key (SPEC §16: "Dataview queries over
manifest frontmatter power human views of Graveyard/Cryochamber"). This
module's only job is producing a ``---\\n...\\n---`` block that Dataview can
parse: scalars as ``key: value``, sequences as YAML block lists, and no
Python-specific ``repr`` leaking through (``None`` becomes an empty value,
never the string ``"None"``, which Dataview would treat as literal text).

No YAML library dependency: the value set this package emits (strings,
numbers, bools, lists of strings, ``None``) is small and fixed, and a
hand-rolled emitter keeps this package importable with only the standard
library, matching the rest of the repo's "lazy heavy import" convention.
"""
from __future__ import annotations

from typing import Any, Mapping


def _scalar(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    needs_quote = any(ch in text for ch in (":", "#", "\n")) or text.strip() != text
    if needs_quote:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
        return f'"{escaped}"'
    return text


def _emit(key: str, value: Any, lines: "list[str]") -> None:
    if isinstance(value, (list, tuple)):
        if not value:
            lines.append(f"{key}: []")
            return
        lines.append(f"{key}:")
        for item in value:
            lines.append(f"  - {_scalar(item)}")
        return
    lines.append(f"{key}: {_scalar(value)}")


def build_frontmatter(fields: Mapping[str, Any]) -> str:
    """Render ``fields`` (in insertion order) as a ``---``-delimited YAML block.

    Keys mapped to ``None`` are still emitted (empty value, not omitted) so a
    Dataview query for the field never silently sees "field does not exist"
    where the honest answer is "field is empty" — e.g. a graveyard tribute
    with no ``prosecutor_memo`` filed yet.
    """
    lines = ["---"]
    for key, value in fields.items():
        _emit(key, value, lines)
    lines.append("---")
    return "\n".join(lines) + "\n"
