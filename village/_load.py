"""Shared strict-YAML loading for the mandate and the risk-limits file.

Both files are operator-committed limit declarations, so both get the same
treatment, and it is written once rather than twice:

* ``yaml.safe_load`` only — a limits file must never be able to construct a
  Python object. ``tests/village/test_mandate.py`` fires a
  ``!!python/object/apply`` payload at the loader and asserts it is rejected.
* A size cap before parsing. Aliases expand during parse, so a "billion
  laughs" file is a memory bomb the parser cannot protect us from; refusing to
  read more than :data:`MAX_LIMITS_FILE_BYTES` costs nothing on a real file
  (both examples are well under 1 KiB) and removes the whole class.
* Every field required, every field typed, unknown keys rejected. A default
  value in a limits file is a default-open: the one time the operator forgets
  ``max_gross_notional`` is the one time we must not invent one.
* Booleans are rejected where numbers are expected. ``isinstance(True, int)``
  is ``True`` in Python, so ``max_order_size: yes`` would otherwise silently
  become a limit of 1.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple, Union

import yaml

MAX_LIMITS_FILE_BYTES = 64 * 1024


def read_mapping(path: Union[str, Path]) -> "Tuple[Dict[str, Any], List[str]]":
    """Read *path* as a YAML mapping.

    Returns ``(mapping, errors)``. When ``errors`` is non-empty the mapping is
    empty and the caller must reject — there is no partial-success path.
    """
    p = Path(path)
    try:
        raw_bytes = p.read_bytes()
    except FileNotFoundError:
        return {}, [f"file does not exist: {p}"]
    except IsADirectoryError:
        return {}, [f"path is a directory, not a file: {p}"]
    except OSError as exc:
        return {}, [f"file could not be read: {exc}"]

    if len(raw_bytes) > MAX_LIMITS_FILE_BYTES:
        return {}, [
            f"file is {len(raw_bytes)} bytes, over the {MAX_LIMITS_FILE_BYTES}-byte cap"
        ]

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return {}, [f"file is not valid UTF-8: {exc}"]

    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return {}, [f"file is not valid YAML: {str(exc).splitlines()[0] if str(exc) else exc}"]

    if loaded is None:
        return {}, ["file is empty"]
    if not isinstance(loaded, dict):
        return {}, [f"top level must be a mapping, found {type(loaded).__name__}"]
    non_string_keys = [k for k in loaded if not isinstance(k, str)]
    if non_string_keys:
        return {}, [f"keys must be strings, found {non_string_keys!r}"]
    return dict(loaded), []


def check_keys(
    mapping: "Dict[str, Any]", required: "Sequence[str]"
) -> "List[str]":
    """Missing-key and unknown-key errors, both fatal."""
    errors = []
    missing = [k for k in required if k not in mapping]
    if missing:
        errors.append(f"missing required field(s): {', '.join(sorted(missing))}")
    unknown = [k for k in mapping if k not in required]
    if unknown:
        errors.append(f"unknown field(s): {', '.join(sorted(unknown))}")
    return errors


def positive_number(mapping: "Dict[str, Any]", key: str, errors: "List[str]") -> float:
    """A finite, strictly positive number. Anything else appends an error.

    Strictly positive on purpose: a limit of ``0`` is indistinguishable from a
    typo'd or half-written field, and "this pod may trade nothing" is expressed
    by not giving it a mandate, not by zeroing one.
    """
    if key not in mapping:
        return float("nan")
    value = mapping[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{key}: must be a number, found {type(value).__name__}")
        return float("nan")
    value = float(value)
    if not math.isfinite(value):
        errors.append(f"{key}: must be finite, found {value}")
        return float("nan")
    if value <= 0:
        errors.append(f"{key}: must be greater than zero, found {value}")
        return float("nan")
    return value


def non_empty_string(mapping: "Dict[str, Any]", key: str, errors: "List[str]") -> str:
    if key not in mapping:
        return ""
    value = mapping[key]
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{key}: must be a non-empty string, found {value!r}")
        return ""
    return value


def string_tuple(
    mapping: "Dict[str, Any]", key: str, errors: "List[str]"
) -> "Tuple[str, ...]":
    """A non-empty list of unique, non-blank strings."""
    if key not in mapping:
        return ()
    value = mapping[key]
    if not isinstance(value, list) or not value:
        errors.append(f"{key}: must be a non-empty list, found {value!r}")
        return ()
    bad = [v for v in value if not isinstance(v, str) or not v.strip()]
    if bad:
        errors.append(f"{key}: every entry must be a non-empty string, found {bad!r}")
        return ()
    seen = set()
    duplicates = set()
    for entry in value:
        if entry in seen:
            duplicates.add(entry)
        seen.add(entry)
    if duplicates:
        duplicates = sorted(duplicates)
        errors.append(f"{key}: duplicate entries: {', '.join(duplicates)}")
        return ()
    return tuple(value)
