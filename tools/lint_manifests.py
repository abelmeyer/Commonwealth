#!/usr/bin/env python3
"""Validate tribute manifests (markdown + YAML frontmatter) against SPEC §7.

Tribute manifests are the intake gate for Phase 3 (SPEC §7): one markdown file
per tribute in ``tributes/``, YAML frontmatter followed by free-form research
notes. This linter checks the frontmatter against the required fields, enum
membership, and the two hard CLAUDE.md invariants — a mechanism paragraph is
present and non-trivial (no mechanism = rejected at intake), and
``kill_criteria`` is pre-committed at entry.

Exit-code contract and OK/XX output style copied from
``tools/check_venue_access.py``.

Usage:
    python tools/lint_manifests.py [path ...]

With no paths, lints every ``*.md`` file under ``tributes/`` (repo root). Exit
code 0 if every manifest checked is valid (including "no manifests found" —
there is nothing to reject), 1 if any manifest fails validation.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GLOB_ROOT = REPO_ROOT / "tributes"

# --- SPEC §7 enums -----------------------------------------------------
DISTRICTS = {"D1", "D2", "D3"}
FAMILIES = {"carry", "momentum", "reversal", "microstructure", "event", "vol", "calibration"}
STATUSES = {"draft", "in_arena", "judged", "victor", "bench", "cryo", "graveyard"}
PREDICTED_SIGNS = {"positive", "negative"}
DEATH_CAUSES = {"lookahead", "no_mechanism", "failed_holdout", "pbo", "leakage", "other"}
HOLDOUT_PERIOD_REQUIRED_VALUE = "LOCKED"

# Fields every manifest must carry regardless of status.
REQUIRED_FIELDS = [
    "id", "name", "district", "family", "author", "status", "created",
    "mechanism", "predicted_sign", "horizon", "universe", "entry_rules",
    "exit_rules", "sizing", "kill_criteria", "holdout_period",
    "trials_at_entry", "capacity_estimate_usd",
]

# A mechanism paragraph copy-pasted straight from the SPEC §7 template without
# being filled in — reject it the same as a missing one.
_TEMPLATE_MECHANISM_MARKER = "REQUIRED. No mechanism, no entry."
# SPEC §7 asks for "one-paragraph economic mechanism: who pays us and why they
# keep doing it" — TWO claims, not one. 40 characters (the first pass) admits
# "Momentum works because investors underreact" (43 chars), which states a
# belief and answers neither question, so the "no mechanism, no entry"
# invariant would have been theatre. 200 chars is ~2-3 sentences: still a
# purely mechanical floor, but one a genuine two-part answer clears and a
# one-liner does not. Ratified 2026-08-05 under D-057.
_MECHANISM_MIN_LENGTH = 200


class ManifestError(Exception):
    """One or more validation failures for a single manifest."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def parse_frontmatter(text: str) -> dict[str, Any]:
    """Extract and parse the YAML frontmatter block from manifest text.

    Raises ``ManifestError`` if the file has no ``---``-delimited frontmatter
    block or the block is not valid YAML.
    """
    stripped = text.lstrip("﻿")
    if not stripped.startswith("---"):
        raise ManifestError(["no YAML frontmatter block (file must start with '---')"])
    rest = stripped[3:]
    end = rest.find("\n---")
    if end == -1:
        raise ManifestError(["frontmatter block is not closed with a second '---'"])
    block = rest[:end]
    try:
        data = yaml.safe_load(block)
    except yaml.YAMLError as exc:
        raise ManifestError([f"frontmatter is not valid YAML: {exc}"]) from None
    if not isinstance(data, dict):
        raise ManifestError(["frontmatter did not parse to a mapping"])
    return data


def _check_enum(errors: list[str], data: dict, field: str, allowed: set[str]) -> None:
    value = data.get(field)
    if value not in allowed:
        errors.append(f"{field}={value!r} not one of {sorted(allowed)}")


def _check_mechanism(errors: list[str], data: dict) -> None:
    mechanism = data.get("mechanism")
    if not isinstance(mechanism, str) or not mechanism.strip():
        errors.append("mechanism is missing or empty (CLAUDE.md: no mechanism, no entry)")
        return
    text = mechanism.strip()
    if _TEMPLATE_MECHANISM_MARKER in text:
        errors.append("mechanism is the unfilled SPEC §7 template placeholder")
    elif len(text) < _MECHANISM_MIN_LENGTH:
        errors.append(
            f"mechanism is only {len(text)} chars (< {_MECHANISM_MIN_LENGTH}); "
            "looks like a placeholder, not an economic argument"
        )


def _check_author(errors: list[str], data: dict) -> None:
    author = data.get("author")
    if author == "human":
        return
    if isinstance(author, str) and author.startswith("mentor:") and len(author) > len("mentor:"):
        return
    errors.append(f"author={author!r} must be 'human' or 'mentor:<model>'")


def _check_kill_criteria(errors: list[str], data: dict) -> None:
    kill_criteria = data.get("kill_criteria")
    if not isinstance(kill_criteria, list) or not kill_criteria:
        errors.append("kill_criteria must be a non-empty list, pre-committed at entry")


def _check_holdout_period(errors: list[str], data: dict) -> None:
    if data.get("holdout_period") != HOLDOUT_PERIOD_REQUIRED_VALUE:
        errors.append(
            f"holdout_period must be {HOLDOUT_PERIOD_REQUIRED_VALUE!r} "
            "(the locked holdout is never referenced before final judgment)"
        )


def _check_holdout_snapshot(errors: list[str], data: dict) -> None:
    """A crystallized holdout block must at least be a readable boundary.

    Deliberately NOT an authorship check. A linter reads a file; it cannot
    tell whether a YAML key was typed by an author or written by intake, and
    a check that pretends otherwise is theatre. What actually prevents a
    self-chosen holdout is that **registration recomputes the boundary from
    the registration instant and overwrites whatever the file said** — see
    ``intake.registrar._row_from_validated`` and the test that plants a forged
    snapshot and watches it get replaced.

    So this check does the one thing a linter honestly can: refuse a block
    that will not parse into an enforceable boundary, because an unreadable
    snapshot is a holdout nobody can enforce (RULES §1, red-team H2, D-120).
    """
    snapshot = data.get("holdout_snapshot")
    if snapshot is None:
        return
    try:
        from holdout import HoldoutBoundary

        HoldoutBoundary.from_snapshot(snapshot)
    except Exception as exc:  # noqa: BLE001 - any failure to parse is the finding
        errors.append(
            f"holdout_snapshot does not parse into an enforceable boundary ({exc}); "
            "it is written by intake at registration and must not be hand-edited "
            "(RULES §1)"
        )


def _check_trials_at_entry(errors: list[str], data: dict) -> None:
    value = data.get("trials_at_entry")
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        errors.append(f"trials_at_entry={value!r} must be a non-negative integer (MLflow trial counter snapshot)")


def _check_capacity_estimate(errors: list[str], data: dict) -> None:
    # Always present as a key, but null until the Arena fills it in.
    if "capacity_estimate_usd" not in data:
        errors.append("capacity_estimate_usd key missing (must be present, null until filled by Arena)")
        return
    value = data["capacity_estimate_usd"]
    if isinstance(value, bool) or (value is not None and not isinstance(value, (int, float))):
        errors.append(f"capacity_estimate_usd={value!r} must be null or a number")


def _check_id(errors: list[str], data: dict) -> None:
    value = data.get("id")
    if not isinstance(value, str) or not value.startswith("T-") or not value[2:].isdigit():
        errors.append(f"id={value!r} must match the T-<digits> pattern (e.g. T-0042)")


def _check_nonempty_str(errors: list[str], data: dict, field: str) -> None:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field} must be a non-empty string")


def _check_cryo_block(errors: list[str], data: dict) -> None:
    status = data.get("status")
    cryo = data.get("cryo")
    if status == "cryo":
        if not isinstance(cryo, dict):
            errors.append("status=cryo requires a 'cryo' block")
            return
        if not cryo.get("frozen"):
            errors.append("cryo.frozen is required")
        reasons = cryo.get("reasons")
        if not isinstance(reasons, list) or not reasons:
            errors.append("cryo.reasons must be a non-empty list")
        predicates = cryo.get("revival_predicates")
        if not isinstance(predicates, list) or not predicates:
            errors.append("cryo.revival_predicates must be a non-empty list (machine-checkable by the Warden)")
        else:
            for i, predicate in enumerate(predicates):
                if not isinstance(predicate, dict) or not {"metric", "op", "value"} <= predicate.keys():
                    errors.append(f"cryo.revival_predicates[{i}] must have metric, op, value")
    elif cryo is not None:
        errors.append("cryo block present but status != cryo (present only if status==cryo)")


def _check_death_block(errors: list[str], data: dict) -> None:
    status = data.get("status")
    death = data.get("death")
    if status == "graveyard":
        if not isinstance(death, dict):
            errors.append("status=graveyard requires a 'death' block")
            return
        if death.get("cause") not in DEATH_CAUSES:
            errors.append(f"death.cause={death.get('cause')!r} not one of {sorted(DEATH_CAUSES)}")
        if not death.get("prosecutor_memo"):
            errors.append("death.prosecutor_memo is required (link to the Prosecutor's memo)")
    elif death is not None:
        errors.append("death block present but status != graveyard (present only if status==graveyard)")


def validate_manifest(data: dict[str, Any]) -> list[str]:
    """Return a list of validation error strings (empty = valid)."""
    errors: list[str] = []

    for field in REQUIRED_FIELDS:
        if field not in data:
            errors.append(f"missing required field: {field}")

    if "id" in data:
        _check_id(errors, data)
    if "district" in data:
        _check_enum(errors, data, "district", DISTRICTS)
    if "family" in data:
        _check_enum(errors, data, "family", FAMILIES)
    if "author" in data:
        _check_author(errors, data)
    if "status" in data:
        _check_enum(errors, data, "status", STATUSES)
    if "predicted_sign" in data:
        _check_enum(errors, data, "predicted_sign", PREDICTED_SIGNS)
    if "mechanism" in data:
        _check_mechanism(errors, data)
    for field in ("horizon", "universe", "entry_rules", "exit_rules", "sizing", "name"):
        if field in data:
            _check_nonempty_str(errors, data, field)
    if "kill_criteria" in data:
        _check_kill_criteria(errors, data)
    if "holdout_period" in data:
        _check_holdout_period(errors, data)
    _check_holdout_snapshot(errors, data)
    if "trials_at_entry" in data:
        _check_trials_at_entry(errors, data)
    _check_capacity_estimate(errors, data)
    _check_cryo_block(errors, data)
    _check_death_block(errors, data)

    return errors


def lint_file(path: Path) -> list[str]:
    """Lint a single manifest file, returning its list of error strings."""
    text = path.read_text(encoding="utf-8")
    try:
        data = parse_frontmatter(text)
    except ManifestError as exc:
        return list(exc.errors)
    return validate_manifest(data)


def discover_manifests(paths: list[str]) -> list[Path]:
    if paths:
        return [Path(p) for p in paths]
    if not DEFAULT_GLOB_ROOT.is_dir():
        return []
    return sorted(DEFAULT_GLOB_ROOT.rglob("*.md"))


def main(argv: list[str]) -> int:
    manifests = discover_manifests(argv)

    if not manifests:
        print(f"No manifest files found under {DEFAULT_GLOB_ROOT} (nothing to lint).")
        return 0

    ok_count = 0
    fail_count = 0
    for path in manifests:
        if not path.is_file():
            print(f"  XX {str(path):<50} file not found")
            fail_count += 1
            continue
        errors = lint_file(path)
        if errors:
            print(f"  XX {str(path):<50} {len(errors)} issue(s)")
            for err in errors:
                print(f"       - {err}")
            fail_count += 1
        else:
            print(f"  OK {str(path):<50} valid")
            ok_count += 1

    print()
    print(f"Checked {len(manifests)} manifest(s): {ok_count} OK, {fail_count} failed.")
    return 1 if fail_count else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
