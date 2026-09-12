"""Fetch the recorder node's own snapshots so another machine's Capitol tells the truth.

``recorder.json`` and ``cornucopia.json`` are only truthful where the store
and the nightly reports are — the droplet. On the home node the same two
builders can only say "no store here" and "here are August's reports". With
``--recorder-url`` the exporter fetches the droplet's *own* export of those
two files over the tailnet and writes them in place of the local view, so the
operator's laptop shows what the recorder is doing rather than what the laptop
cannot see (D-149).

Rules that hold here:

* **Default off.** Without the flag the exporter contacts no network, as its
  docstring promises.
* **A failed fetch is not silent and not fatal.** The local snapshots stand,
  each with a note saying the recorder node could not be reached and why (by
  exception type — never the URL: CONTRACT rule 6 forbids a hostname in any
  snapshot).
* **The remote file must already be a snapshot.** Its envelope is checked
  (name, status, data) before it is adopted, and it is re-stamped with *this*
  export's provenance so every file in the directory shares one
  ``generated_at_utc``; the droplet's own ``as_of`` is kept.
"""
from __future__ import annotations

import json
import urllib.request
from dataclasses import replace
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

from capitol.export.envelope import STATUSES, Snapshot

#: The two files whose truth lives on the recorder node, and the collection
#: ``meta.json`` counts as each one's rows (the local builder's ``rows_key``;
#: an unavailable local snapshot carries none, so it is named here too).
REMOTE_NAMES: "Tuple[str, ...]" = ("recorder", "cornucopia")
ROWS_KEYS = {"recorder": "feeds", "cornucopia": "recent_reports"}
DEFAULT_TIMEOUT_SECONDS = 10.0

Fetcher = Callable[[str, float], bytes]


class RemoteUnavailable(Exception):
    """The recorder node's export could not be fetched or was not a snapshot.

    The message names the file and the failure *type*, never the URL.
    """


def default_fetcher(url: str, timeout: float) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - tailnet URL the operator passed
        return response.read()


def fetch_snapshots(
    base_url: str,
    names: "Sequence[str]" = REMOTE_NAMES,
    fetcher: "Optional[Fetcher]" = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> "Dict[str, dict]":
    """``{name: document}`` for every name, or raise :class:`RemoteUnavailable`.

    All-or-nothing on purpose: adopting the droplet's ``recorder.json`` while
    keeping the laptop's ``cornucopia.json`` would put two machines' views of
    the same tape on one page.
    """
    fetch = fetcher or default_fetcher
    base = base_url.rstrip("/")
    documents: "Dict[str, dict]" = {}
    for name in names:
        try:
            raw = fetch(f"{base}/{name}.json", timeout)
            document = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
        except Exception as exc:  # noqa: BLE001 - any failure is "could not fetch"
            raise RemoteUnavailable(f"{name}.json could not be fetched ({type(exc).__name__})")
        problem = _envelope_problem(document, name)
        if problem:
            raise RemoteUnavailable(f"{name}.json from the recorder node is not a snapshot ({problem})")
        documents[name] = document
    return documents


def _envelope_problem(document: Any, name: str) -> "Optional[str]":
    if not isinstance(document, dict):
        return "not an object"
    if document.get("name") != name:
        return f"name is {document.get('name')!r}"
    provenance = document.get("provenance")
    if not isinstance(provenance, dict) or provenance.get("status") not in STATUSES:
        return "no provenance.status"
    if not isinstance(document.get("data"), dict):
        return "no data block"
    if provenance["status"] != "live" and not str(provenance.get("note") or "").strip():
        return "non-live status without a note"
    return None


def adopt(local: Snapshot, document: "Mapping[str, Any]") -> Snapshot:
    """The remote document as this export's snapshot for ``local.name``.

    Status, data, note and ``as_of`` are the recorder node's; the source says
    so in words; ``rows_key`` stays the local builder's so ``meta.json`` counts
    the same collection either way.
    """
    provenance = document["provenance"]
    origin = str(provenance.get("source") or "").strip()
    source = "the recorder node's own export, fetched over the tailnet"
    if origin:
        source += f" · {origin}"
    note = provenance.get("note")
    return Snapshot(
        name=local.name,
        status=str(provenance["status"]),
        source=source,
        data=dict(document["data"]),
        note=str(note) if isinstance(note, str) and note.strip() else None,
        as_of=provenance.get("as_of") or provenance.get("generated_at_utc"),
        rows_key=local.rows_key or ROWS_KEYS.get(local.name),
    )


def fall_back(local: Snapshot, reason: str) -> Snapshot:
    """The local snapshot, saying that the recorder node was asked and did not answer."""
    suffix = f"the recorder node's export could not be fetched ({reason}); this is this machine's own view"
    note = f"{local.note.rstrip('.')}. {suffix}" if local.note else suffix
    return replace(local, note=note)
