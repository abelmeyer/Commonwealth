"""The per-day ``_manifest.json`` of the tape/v1 layout (D-191 §2, D-193).

    {"schema": "tape/v1", "channel": ..., "feed": ..., "date": ...,
     "files": [{"name", "rows", "min_known_ts", "max_known_ts", "sha256", "bytes"}]}

Pure Python on purpose: the GitHub-hosted ship runner imports this module to
merge and verify manifests in R2 and installs neither pandas nor pyarrow.

``min_known_ts`` / ``max_known_ts`` are written as integer UTC nanoseconds (the
contract's time unit). :func:`ts_ns` reads either that or an ISO-8601 string, so
a manifest written by the historical export (W12) reads whichever it chose.

A manifest is metadata, not tape: it is replaced atomically (write a temp file,
fsync, ``os.replace``). The files it lists are the ones that are never rewritten.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

SCHEMA = "tape/v1"
MANIFEST_NAME = "_manifest.json"
FILE_KEYS = ("name", "rows", "min_known_ts", "max_known_ts", "sha256", "bytes")


class ManifestError(ValueError):
    """A manifest that is malformed, or a merge that would lose or change a file."""


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ts_ns(value: Any) -> int:
    """UTC nanoseconds from an int, or from an ISO-8601 string with a zone."""
    if isinstance(value, bool):
        raise ManifestError(f"not a timestamp: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        frac = ""
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        # datetime.fromisoformat keeps microseconds only; carry the ns digits by hand.
        if "." in text:
            head, rest = text.split(".", 1)
            digits = rest[:len(rest) - len(rest.lstrip("0123456789"))]
            zone = rest[len(digits):]
            frac, text = digits, head + zone
        stamp = _dt.datetime.fromisoformat(text)
        if stamp.tzinfo is None:
            raise ManifestError(f"timestamp without a zone: {value!r}")
        epoch = _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)
        whole = (stamp - epoch) // _dt.timedelta(seconds=1)
        return int(whole) * 1_000_000_000 + int((frac + "000000000")[:9] or 0)
    raise ManifestError(f"not a timestamp: {value!r}")


def file_entry(name: str, rows: int, min_ns: int, max_ns: int, sha256: str, nbytes: int) -> Dict[str, Any]:
    return {
        "name": name,
        "rows": int(rows),
        "min_known_ts": int(min_ns),
        "max_known_ts": int(max_ns),
        "sha256": sha256,
        "bytes": int(nbytes),
    }


def new_manifest(channel: str, feed: str, date: str, files: Iterable[Mapping[str, Any]] = ()) -> Dict[str, Any]:
    return {
        "schema": SCHEMA,
        "channel": channel,
        "feed": feed,
        "date": date,
        "files": sorted((dict(f) for f in files), key=lambda f: f["name"]),
    }


def validate(manifest: Mapping[str, Any], channel: Optional[str] = None,
             feed: Optional[str] = None, date: Optional[str] = None) -> Dict[str, Any]:
    """Check shape and identity; returns a normalized copy (files sorted by name)."""
    if not isinstance(manifest, Mapping) or manifest.get("schema") != SCHEMA:
        raise ManifestError(f"not a {SCHEMA} manifest")
    for key, want in (("channel", channel), ("feed", feed), ("date", date)):
        if not isinstance(manifest.get(key), str):
            raise ManifestError(f"manifest lacks {key!r}")
        if want is not None and manifest[key] != want:
            raise ManifestError(f"manifest {key}={manifest[key]!r}, expected {want!r}")
    files = manifest.get("files")
    if not isinstance(files, list):
        raise ManifestError("manifest 'files' is not a list")
    names = set()
    out: List[Dict[str, Any]] = []
    for f in files:
        if not isinstance(f, Mapping) or any(k not in f for k in FILE_KEYS):
            raise ManifestError(f"manifest file entry lacks one of {FILE_KEYS}: {f!r}")
        if f["name"] in names:
            raise ManifestError(f"manifest lists {f['name']!r} twice")
        names.add(f["name"])
        entry = dict(f)
        entry["min_known_ts"] = ts_ns(f["min_known_ts"])
        entry["max_known_ts"] = ts_ns(f["max_known_ts"])
        out.append(entry)
    result = dict(manifest)
    result["files"] = sorted(out, key=lambda f: f["name"])
    return result


def merge(existing: Optional[Mapping[str, Any]], incoming: Mapping[str, Any]) -> Dict[str, Any]:
    """Union by file name. The same name with a different sha256 is refused, never overwritten."""
    inc = validate(incoming)
    if existing is None:
        return inc
    ex = validate(existing, inc["channel"], inc["feed"], inc["date"])
    by_name = {f["name"]: f for f in ex["files"]}
    for f in inc["files"]:
        prior = by_name.get(f["name"])
        if prior is not None and (prior["sha256"] != f["sha256"] or int(prior["rows"]) != int(f["rows"])):
            raise ManifestError(
                f"{inc['channel']}/{inc['feed']}/{inc['date']}: {f['name']} is already recorded "
                f"with sha256 {prior['sha256'][:12]}…, refusing to replace it with {f['sha256'][:12]}…"
            )
        by_name[f["name"]] = prior or f
    return new_manifest(inc["channel"], inc["feed"], inc["date"], by_name.values())


def day_digest(files: Iterable[Mapping[str, Any]]) -> str:
    """One hash for a feed-day: sha256 over the sorted ``name sha256`` lines.

    ``tape-prune`` takes this as its single argument, so "every file's sha256
    matches" is one comparison the gate can make against the bytes on disk.
    """
    lines = sorted(f"{f['name']} {f['sha256']}" for f in files)
    return sha256_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def dumps(manifest: Mapping[str, Any]) -> bytes:
    return (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode("utf-8")


def loads(data: bytes) -> Dict[str, Any]:
    try:
        return validate(json.loads(data.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"manifest is not JSON: {exc}") from exc


def read(path: Path) -> Optional[Dict[str, Any]]:
    path = Path(path)
    if not path.exists():
        return None
    return loads(path.read_bytes())


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write-temp, fsync, rename, fsync the directory: a reader sees old or new, never half."""
    path = Path(path)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    fsync_dir(path.parent)


def write(path: Path, manifest: Mapping[str, Any]) -> None:
    atomic_write_bytes(path, dumps(validate(manifest)))


def fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:  # pragma: no cover - platform without directory fds
        return
    try:
        os.fsync(fd)
    except OSError:  # pragma: no cover
        pass
    finally:
        os.close(fd)
