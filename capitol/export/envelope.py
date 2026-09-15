"""The snapshot envelope of ``capitol/CONTRACT.md`` v1, and its honesty rules.

CONTRACT.md is BINDING and is the shape both halves of the Capitol are written
against; this module is the exporter's half, expressed as code rather than
prose so a builder cannot drift from it by accident.

The envelope (CONTRACT §"Rules that hold for every file", rule 2)::

    {"schema_version": 1,
     "name": "tributes",
     "provenance": {"generated_at_utc", "git_sha", "git_dirty",
                    "source", "as_of"?, "status", "note"?},
     "data": {...}}

Three rules are load-bearing and are enforced in :class:`Snapshot`'s
constructor, not merely documented:

* **rule 3 — ``empty`` and ``unavailable`` are never collapsed.** "nothing has
  happened" and "we could not look" are different facts. A non-live snapshot
  without a ``note`` saying which one it is would collapse them in practice
  even while keeping them apart in the schema, so the note is mandatory.
* **rule 4 — a missing source is never a missing file.** ``data`` is always
  present, so the site never guesses whether a fetch failed.
* **rule 5 — never invent a zero.** Omit the key instead and let the site
  render an em dash. Enforced at its strongest where it matters most: an
  ``unavailable`` snapshot may carry no measurement AT ALL — no number, no
  boolean, no populated collection. There is nowhere to put a fabricated zero
  because the constructor refuses the whole object.

Serialization is byte-stable (rule 1: sorted keys, ``indent=2``, newline
terminated) so two exports over identical inputs differ only in
``generated_at_utc`` — which is what makes the determinism guard a real test.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

STATUS_LIVE = "live"
STATUS_EMPTY = "empty"
STATUS_UNAVAILABLE = "unavailable"

#: CONTRACT §rule 3. Anything outside this tuple is a bug, not a new state.
STATUSES: "Tuple[str, ...]" = (STATUS_LIVE, STATUS_EMPTY, STATUS_UNAVAILABLE)

SCHEMA_VERSION = 1
JSON_INDENT = 2


class SnapshotContractError(ValueError):
    """A snapshot was built in a way ``capitol/CONTRACT.md`` forbids."""



def declared_collection(data: "Mapping[str, Any]", rows_key: str) -> "Any":
    """The collection a snapshot's ``rows_key`` names.

    A dotted key walks nested dicts — ``"tilt_table.rows"`` is the Observatory's
    tilt rows, which live under the block that carries their provenance. The
    drift guard (``tests/capitol/test_drift_guard.py``) resolves the key the
    same way, so ``meta.json``'s count is always of the collection declared.
    """
    node: "Any" = data
    for part in rows_key.split("."):
        if not isinstance(node, Mapping):
            return None
        node = node.get(part)
    return node

@dataclass(frozen=True)
class Snapshot:
    """One ``data/capitol/<name>.json`` file, before serialization.

    ``source`` is the human sentence CONTRACT's envelope asks for ("git
    manifests: tributes/**/*.md"), not a module path: it is read by a person
    checking where a number came from. It must never contain an absolute path —
    these files are published, and ``/Users/<name>/`` names the operator's
    machine.
    """

    name: str
    status: str
    source: str
    data: "Mapping[str, Any]"
    note: "Optional[str]" = None
    as_of: "Optional[str]" = None
    #: Which collection in ``data`` ``meta.json`` counts as this file's rows.
    #: Named explicitly rather than inferred from "the first list in data",
    #: which would depend on dict insertion order and would silently start
    #: counting a different collection the day a builder added a key.
    rows_key: "Optional[str]" = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise SnapshotContractError(
                f"{self.name}: status {self.status!r} is not one of {STATUSES}"
            )
        if self.data is None:
            raise SnapshotContractError(
                f"{self.name}: CONTRACT rule 4 — every file carries a data block, so the site "
                "never has to guess whether a fetch failed"
            )
        if self.status != STATUS_LIVE and not (self.note or "").strip():
            raise SnapshotContractError(
                f"{self.name}: status {self.status!r} requires a note saying why — without it "
                "'nothing happened' and 'we could not look' read identically"
            )
        if self.status == STATUS_UNAVAILABLE:
            measurements = _measurements(self.data)
            if measurements:
                raise SnapshotContractError(
                    f"{self.name}: an unavailable snapshot reports measurements it did not "
                    f"make ({', '.join(measurements)}). CONTRACT rule 5: omit the key; never "
                    "invent a zero."
                )
        for fragment in ("/Users/", "/home/", "\\Users\\"):
            if fragment in self.source:
                raise SnapshotContractError(
                    f"{self.name}: source {self.source!r} names an absolute home directory"
                )

    @property
    def filename(self) -> str:
        return f"{self.name}.json"

    @property
    def row_count(self) -> "Optional[int]":
        """How many records this file carries, for ``meta.json``'s index.

        ``None`` — meaning the key is omitted upstream — whenever we could not
        look. A zero here would be indistinguishable from a source that was
        read and found genuinely empty.
        """
        if self.status == STATUS_UNAVAILABLE or self.rows_key is None:
            return None
        rows = declared_collection(self.data, self.rows_key)
        return len(rows) if isinstance(rows, list) else None

    def to_object(self, provenance: "Mapping[str, Any]") -> "dict":
        """The exact dict that gets serialized, build provenance merged in."""
        block = dict(provenance)
        block["source"] = self.source
        block["status"] = self.status
        if self.as_of:
            block["as_of"] = self.as_of
        if self.note:
            block["note"] = self.note
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "provenance": block,
            "data": dict(self.data),
        }


def _measurements(value: Any, path: str = "data") -> "list[str]":
    """Every claim-bearing leaf in ``value``: numbers, booleans, filled lists.

    Strings are not measurements — ``"counter_of_record": "MLflow"`` is a
    constant naming where the truth lives, and stating it while unable to read
    the mirror is honest. A number or a boolean is a claim about the world, and
    a snapshot that could not look at the world has no standing to make one.
    """
    found: "list[str]" = []
    if isinstance(value, bool) or isinstance(value, (int, float)):
        found.append(path)
    elif isinstance(value, dict):
        for key, sub in value.items():
            found.extend(_measurements(sub, f"{path}.{key}"))
    elif isinstance(value, (list, tuple)):
        if value:
            found.append(f"{path}[{len(value)} entries]")
    return found


def dumps(obj: Any) -> str:
    """Byte-stable JSON (CONTRACT rule 1): sorted keys, indent 2, trailing newline.

    ``ensure_ascii=False`` keeps the mechanism paragraphs and report prose
    readable (they contain →, §, ×) rather than exploded into escapes; files are
    written UTF-8 and the site declares UTF-8.
    """
    return json.dumps(obj, sort_keys=True, indent=JSON_INDENT, ensure_ascii=False) + "\n"


def write_snapshot(out_dir: "Path", snapshot: Snapshot, provenance: "Mapping[str, Any]") -> Path:
    """Serialize one snapshot into ``out_dir``; returns the path written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / snapshot.filename
    path.write_text(dumps(snapshot.to_object(provenance)), encoding="utf-8")
    return path
