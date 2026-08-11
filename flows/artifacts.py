"""Durable, append-only records of what the standing loops computed.

A loop that computes a report, alerts it into a one-way chat channel and then
drops it has produced nothing an auditor, the quarterly memo, the paper, or
the Capitol site can ever read. Slack is a notification, not a record: it is
not queryable, not diffable, and not present in the repo's own data
directory. This module is the missing half — every loop that produces a
document writes it here as well as alerting it, never instead of alerting it.

**Envelope.** Files use the ``capitol/CONTRACT.md`` v1 envelope
(``schema_version`` / ``name`` / ``provenance`` / ``data``), so the Capitol
exporter can pick these up without a second format to learn, and the
``status`` honesty rule travels with the data: ``live`` (real records
present), ``empty`` (the source works and truthfully holds nothing yet),
``unavailable`` (we could not look). ``empty`` and ``unavailable`` are never
collapsed, and a ``note`` is REQUIRED for both. The two git provenance fields
in that contract (``git_sha``/``git_dirty``) are deliberately NOT written
here: they need a subprocess, and no module in this package may shell out
(``tests/flows/test_invariants.py``). The exporter, which already runs with
git access, adds them.

**Append-only, by construction.** One file per run, named for the instant it
was written, created with ``open(..., "x")`` — the store has no code path
that opens an existing artifact for writing, so a later run can never edit or
erase an earlier one. A collision inside the same second is written to a
suffixed sibling rather than dropped: never clobber, never lose.

**This module writes documents, and only documents.** It has no order path,
no exchange client, no allocation table, no risk config. ``name`` is
validated against ``[a-z][a-z0-9_]*``, so a caller cannot traverse out of the
artifact root into ``config/`` or anywhere else, whatever it passes.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional

log = logging.getLogger("flows.artifacts")

SCHEMA_VERSION = 1

#: ``capitol/CONTRACT.md`` §3. ``empty`` and ``unavailable`` are different
#: facts and are never collapsed.
STATUSES = ("live", "empty", "unavailable")

#: Artifacts live under the repo's gitignored ``data/`` tree, beside
#: ``data/qc/`` (the nightly QC reports) and ``data/capitol/`` (the exporter's
#: snapshots). They are records of runs, not source, so they are not committed.
DEFAULT_ROOT = Path("data/flows")

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")

_MAX_COLLISION_SUFFIX = 99


class ArtifactError(RuntimeError):
    """Something about an artifact write was refused or failed."""


@dataclass(frozen=True)
class ArtifactRecord:
    """One written artifact: where it landed, and exactly what landed."""

    name: str
    path: Path
    envelope: "dict[str, Any]"

    @property
    def status(self) -> str:
        return str(self.envelope["provenance"]["status"])


def iso_utc(moment: Any) -> str:
    """``2026-08-11T00:20:00Z`` from a ``pd.Timestamp``, a ``datetime``, or an
    already-formatted string. Kept here rather than importing pandas, so this
    module stays dependency-free.
    """
    if isinstance(moment, str):
        text = moment
    else:
        isoformat = getattr(moment, "isoformat", None)
        if isoformat is None:
            raise ArtifactError(
                f"ran_at must be a timestamp or an ISO-8601 string, got {type(moment).__name__}"
            )
        text = isoformat()
    if text.endswith("+00:00"):
        text = text[: -len("+00:00")] + "Z"
    return text


def _date_and_time(ran_at: Any) -> "tuple[str, str]":
    stamp = iso_utc(ran_at)
    if len(stamp) < 19 or stamp[10] != "T":
        raise ArtifactError(f"ran_at {stamp!r} is not an ISO-8601 date-time")
    return stamp[:10], stamp[11:19].replace(":", "")


class ArtifactStore:
    """Writes one JSON file per loop run under ``<root>/<name>/``.

    Nothing is created on construction — not the root, not a subdirectory.
    That is D-112 applied to this package's newest dependency: a deployment
    DEFINITION must be constructible with no live infrastructure and no side
    effects, so the directory tree appears on the first real write and not
    when ``build_deployments()`` merely describes the loops.
    """

    def __init__(self, root: "str | Path | None" = None) -> None:
        self._root = Path(root) if root is not None else DEFAULT_ROOT

    @property
    def root(self) -> Path:
        return self._root

    def directory(self, name: str) -> Path:
        return self._root / _valid_name(name)

    def record(
        self,
        name: str,
        data: "Mapping[str, Any]",
        *,
        ran_at: Any,
        status: str,
        source: str,
        note: Optional[str] = None,
    ) -> ArtifactRecord:
        """Write one dated artifact and return where it went.

        Raises :class:`ArtifactError` on anything it will not write — an
        unusable name, an unknown ``status``, a missing ``note`` on a
        non-``live`` status, non-JSON-serialisable data, or an unwritable
        directory. It never writes a partial or a placeholder file in those
        cases: a caller that cannot persist must find out, because a
        silently-skipped record is the exact failure this module exists to
        end.
        """
        name = _valid_name(name)
        if status not in STATUSES:
            raise ArtifactError(
                f"status must be one of {STATUSES} (capitol/CONTRACT.md §3), got {status!r}"
            )
        if status != "live" and not (note or "").strip():
            raise ArtifactError(
                f"status {status!r} requires a note saying what is missing and why — "
                "'nothing happened yet' and 'we could not look' are different facts and "
                "the artifact has to say which (capitol/CONTRACT.md §3)"
            )
        if not isinstance(data, Mapping):
            raise ArtifactError(f"data must be a mapping, got {type(data).__name__}")

        day, clock_time = _date_and_time(ran_at)
        provenance: "dict[str, Any]" = {
            "generated_at_utc": iso_utc(ran_at),
            "source": source,
            "status": status,
        }
        if note:
            provenance["note"] = note
        envelope = {
            "schema_version": SCHEMA_VERSION,
            "name": name,
            "provenance": provenance,
            "data": dict(data),
        }

        try:
            body = json.dumps(envelope, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        except (TypeError, ValueError) as exc:
            raise ArtifactError(f"artifact {name!r} is not JSON-serialisable: {exc}") from exc

        directory = self.directory(name)
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ArtifactError(f"artifact directory {directory} could not be created: {exc}") from exc

        path = _write_new(directory, f"{day}T{clock_time}Z", body)
        log.info("flows: wrote %s artifact to %s (status=%s)", name, path, status)
        return ArtifactRecord(name=name, path=path, envelope=envelope)

    # ------------------------------------------------------------------ reads

    def paths(self, name: str) -> "tuple[Path, ...]":
        """Every artifact written under ``name``, oldest first. The filenames
        sort chronologically, so this is a chronology without reading a byte.
        """
        directory = self.directory(name)
        if not directory.is_dir():
            return ()
        return tuple(sorted(directory.glob("*.json")))

    def latest(self, name: str) -> "Optional[ArtifactRecord]":
        """The most recent artifact under ``name``, or None if there is none."""
        found = self.paths(name)
        if not found:
            return None
        path = found[-1]
        try:
            envelope = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ArtifactError(f"artifact {path} could not be read: {exc}") from exc
        return ArtifactRecord(name=name, path=path, envelope=envelope)


def _valid_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ArtifactError(
            f"artifact name must match {_NAME_RE.pattern!r} (no separators, no traversal), "
            f"got {name!r}"
        )
    return name


def _write_new(directory: Path, stem: str, body: str) -> Path:
    """Create a NEW file. Never opens an existing one for writing — the
    append-only property of this store is this function and nothing else.
    """
    for suffix in range(_MAX_COLLISION_SUFFIX + 1):
        candidate = directory / (f"{stem}.json" if suffix == 0 else f"{stem}-{suffix}.json")
        try:
            with open(candidate, "x", encoding="utf-8") as handle:
                handle.write(body)
        except FileExistsError:
            continue
        except OSError as exc:
            raise ArtifactError(f"artifact {candidate} could not be written: {exc}") from exc
        return candidate
    raise ArtifactError(
        f"{_MAX_COLLISION_SUFFIX + 1} artifacts already exist for {directory / stem}; "
        "refusing to overwrite any of them"
    )


def persist_or_alert(
    store: Any,
    alerter: Any,
    name: str,
    data: "Mapping[str, Any]",
    *,
    ran_at: Any,
    status: str,
    source: str,
    what: str,
    note: Optional[str] = None,
) -> "tuple[Optional[str], Optional[str]]":
    """Write an artifact; on failure alert loudly and return the error.

    Returns ``(path, None)`` or ``(None, error)`` and never raises. Every loop
    in this package uses it for the same reason: the document has already been
    computed and is already going out as an alert, so a store failure must not
    abort the run — but it must be impossible for the run to *look* fine while
    leaving no record behind. The error travels back to the caller's result
    object as well as into the alert channel.

    ``alerter`` is used one-way (``send`` only), like everywhere else here.
    """
    try:
        written = store.record(
            name, data, ran_at=ran_at, status=status, source=source, note=note
        )
    except Exception as exc:  # noqa: BLE001 - a failed record must not abort a computed run
        log.exception("flows: %s could not be persisted as artifact %r", what, name)
        try:
            alerter.send(
                title=f"{what} NOT recorded",
                message=(
                    f"{what} ran and was alerted, but could NOT be written to the artifact "
                    f"store as {name!r}: {exc!r}. This run has no durable record — fix the "
                    "store before the next one, or this run is missing from the audit trail."
                ),
                severity="error",
            )
        except Exception:  # noqa: BLE001 - alerting is best-effort by contract
            log.exception("flows: alerting the failed artifact write also failed")
        return None, repr(exc)
    return str(getattr(written, "path", written)), None


def omit_none(mapping: "Mapping[str, Any]") -> "dict[str, Any]":
    """Drop keys whose value is None.

    ``capitol/CONTRACT.md`` §5: no ``null`` where a number is expected — omit
    the key instead and let the reader render an em dash. Never invent a zero.
    """
    return {key: value for key, value in mapping.items() if value is not None}
