"""Write a validated tribute manifest to the Supabase system-of-record.

Schema: ``supabase/migrations/20260803120000_system_of_record_v1.sql`` +
``20260805120000_mechanism_floor_and_sign.sql`` (D-041/D-057) — imported for
reference only, never modified here, and never touched via ad-hoc DDL.

The real ``supabase-py`` client is imported lazily inside :func:`build_client`,
never at module load (same D-031 pattern as ``mission_control/data.py`` and
``cornucopia.edgar.client``), so this package and its tests import cleanly
with only requirements-core installed.

Idempotency: registration is an ``upsert`` keyed on the manifest's ``id``
(the tributes table primary key), so re-running intake on the same manifest
overwrites the same row instead of creating a duplicate.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

import pandas as pd

from tools import lint_manifests as linter

from holdout import MANIFEST_KEY, crystallize
from intake.config import CredentialsNotConfigured, IntakeConfig
from intake.errors import IntakeRejected
from intake.manifest import ValidatedManifest, load_and_validate


def _historical_window(data: "Mapping[str, Any]") -> "Optional[tuple[Any, Any]]":
    """The optional pre-recording window whose most recent 20% RULES §1 locks.

    Absent on every tribute that trades only our own recorded tape (all of D1
    today), which is why this is optional rather than required — but when an
    author declares one, its tail is locked at registration and there is no
    path that skips it.
    """
    window = data.get("historical_window")
    if not window:
        return None
    if isinstance(window, Mapping):
        start, end = window.get("start"), window.get("end")
    else:
        try:
            start, end = window
        except (TypeError, ValueError):
            raise IntakeRejected(
                str(data.get("id", "<unknown>")),
                [
                    "historical_window must be {start, end} or a two-item sequence; "
                    f"got {window!r}"
                ],
            ) from None
    if not start or not end:
        raise IntakeRejected(
            str(data.get("id", "<unknown>")),
            ["historical_window needs both a start and an end to lock its most recent 20%"],
        )
    return (start, end)


def build_client(config: Optional[IntakeConfig] = None) -> Any:
    """Construct a ``supabase-py`` client from env credentials.

    Raises :class:`intake.config.CredentialsNotConfigured` before ever
    importing the ``supabase`` package if the env vars are missing.
    """
    config = config or IntakeConfig()
    if not config.supabase_url or not config.supabase_service_key:
        raise CredentialsNotConfigured(
            "SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in the environment "
            "(.env, never committed) to register a tribute."
        )
    from supabase import create_client  # lazy: heavy dep, see module docstring

    return create_client(config.supabase_url, config.supabase_service_key)


def _row_from_validated(
    validated: "ValidatedManifest",
    *,
    registered_at: Optional[Any] = None,
) -> "dict[str, Any]":
    """Build the ``public.tributes`` row payload from a validated manifest.

    Re-runs the full ``tools.lint_manifests`` check here too, even though
    ``ValidatedManifest`` can only be constructed by a successful
    :func:`intake.manifest.load_and_validate` call — a hand-built
    ``ValidatedManifest`` (bypassing the loader) must still be caught before
    it reaches a write. "No mechanism, no entry" gets two independent checks
    against the one source of truth, not one.

    This is also where RULES §1's "each tribute's manifest snapshots its exact
    holdout dates at entry" finally happens: the boundary is crystallized from
    the registration instant and written into both the row and the stored
    frontmatter. Registration is the only moment this may be computed — the
    boundary is a function of *when the tribute entered*, so recomputing it
    later would move it, which is the whole failure mode RULES §1 exists to
    prevent (red-team finding H2, D-120).
    """
    data = validated.frontmatter
    errors = linter.validate_manifest(data)
    if errors:
        raise IntakeRejected(validated.manifest_path, errors)

    registered_at = pd.Timestamp(registered_at) if registered_at is not None else pd.Timestamp.now(tz="UTC")
    boundary = crystallize(
        data["district"],
        registered_at,
        historical_window=_historical_window(data),
    )
    data = dict(data)
    data[MANIFEST_KEY] = boundary.to_snapshot()

    mechanism = data["mechanism"].strip()
    return {
        "id": validated.tribute_id,
        "name": data["name"],
        "district": data["district"],
        "family": data["family"],
        "author": data["author"],
        "status": data["status"],
        "mechanism": mechanism,
        "predicted_sign": data.get("predicted_sign"),
        "horizon": data.get("horizon"),
        "universe": data.get("universe"),
        "sizing": data.get("sizing"),
        "kill_criteria": data.get("kill_criteria"),
        "trials_at_entry": data.get("trials_at_entry"),
        "capacity_estimate_usd": data.get("capacity_estimate_usd"),
        "manifest_path": str(validated.manifest_path),
        "frontmatter": data,
    }


class TributeRegistrar:
    """Writes tribute rows via any ``supabase-py``-shaped client.

    Takes a ``supabase-py`` client (or any object exposing the same
    ``.table(name).upsert(row, on_conflict=...).execute()`` chain — see
    ``tests/intake/fakes.py``) so tests never touch a live database.
    """

    def __init__(self, client: Any) -> None:
        self._client = client

    def register(
        self,
        validated: ValidatedManifest,
        *,
        registered_at: Optional[Any] = None,
    ) -> "dict[str, Any]":
        """Write ``validated`` to ``public.tributes``. Idempotent on ``id``.

        Only accepts a :class:`ValidatedManifest` — the type produced
        exclusively by :func:`intake.manifest.load_and_validate` — so there
        is no call shape that reaches a write without having gone through the
        full SPEC §7 linter first.

        ``registered_at`` exists so tests (and a deliberate re-registration
        against a recorded instant) can pin the holdout crystallization;
        production leaves it None and gets "now", which is the honest reading
        of "at entry".
        """
        if not isinstance(validated, ValidatedManifest):
            raise TypeError(
                "TributeRegistrar.register() only accepts a ValidatedManifest "
                "produced by intake.manifest.load_and_validate(); "
                f"got {type(validated).__name__}"
            )
        row = _row_from_validated(validated, registered_at=registered_at)
        response = self._client.table("tributes").upsert(row, on_conflict="id").execute()
        data = getattr(response, "data", None)
        if isinstance(data, list) and data:
            return data[0]
        return row


def snapshot_into_manifest_text(text: str, snapshot: "Mapping[str, Any]") -> str:
    """Return ``text`` with the crystallized holdout snapshot in its frontmatter.

    Inserted textually at the end of the existing frontmatter block rather
    than round-tripping the YAML, because a manifest is a hand-authored
    document: re-dumping it would silently reorder keys and drop the author's
    comments, and a pre-registration document that quietly rewrites itself is
    the opposite of what RULES §1 is for.

    Idempotent: re-registering replaces the previous block rather than
    appending a second one.
    """
    import yaml

    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError("manifest has no YAML frontmatter block to snapshot into")
    close = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if close is None:
        raise ValueError("manifest frontmatter block is not closed")

    body = lines[1:close]
    kept: "list[str]" = []
    skipping = False
    for line in body:
        if line.startswith(f"{MANIFEST_KEY}:"):
            skipping = True
            continue
        if skipping:
            # The previous block's continuation lines are indented; the first
            # unindented line ends it.
            if line.strip() and not line[:1].isspace():
                skipping = False
            else:
                continue
        if line.strip() == _SNAPSHOT_COMMENT.strip():
            continue
        kept.append(line)

    block = yaml.safe_dump(
        {MANIFEST_KEY: dict(snapshot)}, sort_keys=True, default_flow_style=False, allow_unicode=True
    )
    return "".join(lines[:1] + kept + [_SNAPSHOT_COMMENT, block] + lines[close:])


_SNAPSHOT_COMMENT = (
    "# Written by intake at registration — never by hand (RULES §1: "
    "\"each tribute's manifest snapshots its exact holdout dates at entry\").\n"
)


def register_manifest(
    path: "str | Any",
    client: Any,
    *,
    registered_at: Optional[Any] = None,
    write_back: bool = True,
) -> "dict[str, Any]":
    """Convenience wrapper: parse+validate ``path``, then register it.

    The single intended entry point for turning a manifest file on disk into
    a system-of-record row — parse, lint, and write in one call, all of it
    passing through :func:`intake.manifest.load_and_validate`.

    With ``write_back`` (the default), the crystallized holdout snapshot is
    also written back into the manifest file, which is what makes RULES §1's
    "each tribute's manifest snapshots its exact holdout dates at entry"
    literally true of the git-tracked document and not merely of the database
    row. The file is written only AFTER the row lands: a manifest carrying a
    boundary for a registration that failed would be a boundary nothing
    enforces, whereas a row whose file write failed is caught by the next
    lint and costs nothing but a re-run.
    """
    from pathlib import Path

    validated = load_and_validate(path)
    row = TributeRegistrar(client).register(validated, registered_at=registered_at)
    if write_back:
        snapshot = (row.get("frontmatter") or {}).get(MANIFEST_KEY)
        if snapshot:
            p = Path(str(validated.manifest_path))
            p.write_text(snapshot_into_manifest_text(p.read_text(encoding="utf-8"), snapshot), encoding="utf-8")
    return row
