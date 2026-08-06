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

from typing import Any, Optional

from tools import lint_manifests as linter

from intake.config import CredentialsNotConfigured, IntakeConfig
from intake.errors import IntakeRejected
from intake.manifest import ValidatedManifest, load_and_validate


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


def _row_from_validated(validated: "ValidatedManifest") -> "dict[str, Any]":
    """Build the ``public.tributes`` row payload from a validated manifest.

    Re-runs the full ``tools.lint_manifests`` check here too, even though
    ``ValidatedManifest`` can only be constructed by a successful
    :func:`intake.manifest.load_and_validate` call — a hand-built
    ``ValidatedManifest`` (bypassing the loader) must still be caught before
    it reaches a write. "No mechanism, no entry" gets two independent checks
    against the one source of truth, not one.
    """
    data = validated.frontmatter
    errors = linter.validate_manifest(data)
    if errors:
        raise IntakeRejected(validated.manifest_path, errors)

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

    def register(self, validated: ValidatedManifest) -> "dict[str, Any]":
        """Write ``validated`` to ``public.tributes``. Idempotent on ``id``.

        Only accepts a :class:`ValidatedManifest` — the type produced
        exclusively by :func:`intake.manifest.load_and_validate` — so there
        is no call shape that reaches a write without having gone through the
        full SPEC §7 linter first.
        """
        if not isinstance(validated, ValidatedManifest):
            raise TypeError(
                "TributeRegistrar.register() only accepts a ValidatedManifest "
                "produced by intake.manifest.load_and_validate(); "
                f"got {type(validated).__name__}"
            )
        row = _row_from_validated(validated)
        response = self._client.table("tributes").upsert(row, on_conflict="id").execute()
        data = getattr(response, "data", None)
        if isinstance(data, list) and data:
            return data[0]
        return row


def register_manifest(path: "str | Any", client: Any) -> "dict[str, Any]":
    """Convenience wrapper: parse+validate ``path``, then register it.

    The single intended entry point for turning a manifest file on disk into
    a system-of-record row — parse, lint, and write in one call, all of it
    passing through :func:`intake.manifest.load_and_validate`.
    """
    validated = load_and_validate(path)
    return TributeRegistrar(client).register(validated)
