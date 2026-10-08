"""The judged returns series, kept so the RULES §2 re-check can recompute (D-198).

Plain English: when the gauntlet judges a tribute, its Deflated Sharpe Ratio
is computed from one per-period returns series. RULES §2 makes "DSR >= 0.80"
a STANDING condition — every later trial in the same family+district raises
N and can push an old pass below the bar — so the nightly re-check
(``flows/dsr_recheck_flow.py``, D-185) has to recompute DSR at today's N.
``gamemaker.deflation`` needs the full series for that (skew and kurtosis
enter the formula), and until D-198 the series was thrown away after
judgment. This module is the one encoder/decoder for it.

The payload rides in ``public.verdicts.stats`` under ``"dsr_returns"`` (a
free-form JSON column — no schema change), next to D-177's attribution. It
holds strategy returns only — the tribute's own per-period P&L as a
fraction — never a price, a bar or any vendor row (D-142).

**Fail-closed on read.** :func:`decode` returns the series only when the
payload is well-formed, its sha256 matches, AND recomputing DSR from it at
the judgment-time N and V[SR] reproduces the DSR the verdict recorded. A
series that cannot reproduce its own verdict is not the series that was
judged, and re-scoring it would be re-scoring something else.

**District 2 keeps its series at home (D-207).** A tribute whose district's
data is licensed for the account holder's machine only (:data:`LICENSED_DISTRICTS`
— District 2, CRSP under the WRDS academic licence, D-142) never sends the
values anywhere. :func:`keep_at_home` writes the full payload to a gitignored
file under the home node's ``data/dsr-returns/<tribute>/<sha256>.json`` and
hands back a :func:`is_home_stub` stub — schema, ``n_obs``, sha256, the
judgment-time N/V[SR]/DSR (summary statistics, already on the verdict row),
the storage label :data:`STORAGE_HOME_NODE` and a source note, and NO values.
That stub is what the artifact, the local record and ``verdicts.stats`` carry.
:func:`read_home` reads the file back on the home node and refuses it unless
its sha256 and judgment numbers match the stub, then applies :func:`decode`.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Tuple

SCHEMA = "dsr_returns/v1"
STATS_KEY = "dsr_returns"
ARTIFACT_KEY = "gamemaker.dsr_returns"

#: D-207: districts whose data is licensed for the account holder's machine
#: only. Their returns series never leaves the home node. District 2 reads CRSP
#: under the WRDS academic licence (D-142). This is the one list; a district
#: joins it by being added here, and ``tests/funnel/test_dsr_returns_home.py``
#: pins District 2 in it.
LICENSED_DISTRICTS = frozenset({"D2"})

#: The storage label a stub carries instead of values.
STORAGE_HOME_NODE = "home-node-local"

#: Where the home node keeps the series: gitignored ``data/``, like the CRSP
#: tables themselves (D-152).
DEFAULT_HOME_ROOT = Path(__file__).resolve().parents[1] / "data" / "dsr-returns"

HOME_NOTE = (
    "returns series held on the home node only (D-207): District 2 is CRSP-derived "
    "and the WRDS academic licence keeps its data on the account holder's machine (D-142)"
)

#: Stub fields that must equal the local file's, besides the sha256.
_JUDGMENT_FIELDS = ("n_obs", "n_trials_at_judgment", "sr_variance", "dsr_at_judgment")

_TRIBUTE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

#: Recomputing from JSON-round-tripped floats is bit-exact in practice; the
#: tolerance only absorbs a platform's last-ulp libm differences.
REPRODUCE_TOL = 1e-9


def _digest(values: Sequence[float]) -> str:
    blob = json.dumps([float(v) for v in values], separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _dsr_detail(verdict: Any) -> Mapping[str, Any]:
    for gate in getattr(verdict, "gates", ()):
        if gate.gate == "dsr":
            return gate.detail or {}
    return {}


def encode(verdict: Any) -> Optional[dict]:
    """The payload for one verdict, or ``None`` when there is nothing honest
    to keep (no series, a non-finite value, or a DSR gate that never produced
    a number — a guarded gate that raised). Never raises for those cases."""
    values = getattr(verdict, "dsr_returns", None)
    if values is None:
        return None
    values = [float(v) for v in values]
    if not values or not all(math.isfinite(v) for v in values):
        return None
    detail = _dsr_detail(verdict)
    dsr = detail.get("dsr")
    sr_variance = detail.get("sr_variance")
    n_trials = detail.get("n_trials")
    if not all(isinstance(x, (int, float)) for x in (dsr, sr_variance, n_trials)):
        return None
    return {
        "schema": SCHEMA,
        "source": (getattr(verdict, "metadata", {}) or {}).get("dsr_returns_source"),
        "n_obs": len(values),
        "n_trials_at_judgment": int(n_trials),
        "sr_variance": float(sr_variance),
        "dsr_at_judgment": float(dsr),
        "sha256": _digest(values),
        "values": values,
    }


def decode(payload: Any) -> Tuple[Optional[list], str]:
    """``(values, "")`` when the payload is readable AND reproduces its own
    verdict; ``(None, reason)`` otherwise. Never raises. A home-node stub
    (D-207) carries no values; read it with :func:`read_home`."""
    if payload is None:
        return None, "no dsr_returns payload on the stored verdict (judged before D-198)"
    if is_home_stub(payload):
        return None, "returns held on the home node (D-207) — read with read_home()"
    if not isinstance(payload, Mapping) or payload.get("schema") != SCHEMA:
        return None, f"dsr_returns payload is not {SCHEMA}"
    values = payload.get("values")
    if not isinstance(values, list) or not values:
        return None, "dsr_returns payload has no values"
    try:
        values = [float(v) for v in values]
    except (TypeError, ValueError):
        return None, "dsr_returns payload has a non-numeric value"
    if not all(math.isfinite(v) for v in values):
        return None, "dsr_returns payload has a non-finite value"
    if len(values) != payload.get("n_obs"):
        return None, "dsr_returns payload's n_obs does not match its values"
    if _digest(values) != payload.get("sha256"):
        return None, "dsr_returns payload's sha256 does not match its values"
    try:
        from gamemaker.deflation import deflated_sharpe_ratio

        again = deflated_sharpe_ratio(
            values,
            n_trials=int(payload["n_trials_at_judgment"]),
            sr_variance=float(payload["sr_variance"]),
        ).dsr
    except Exception as exc:  # noqa: BLE001 - fail closed, say why
        return None, f"dsr_returns payload could not be re-scored: {exc!r}"
    if not abs(float(again) - float(payload["dsr_at_judgment"])) <= REPRODUCE_TOL:
        return None, (
            f"stored series re-scores to DSR {float(again):.6f} at the judgment-time N, "
            f"not the {float(payload['dsr_at_judgment']):.6f} the verdict recorded — "
            "not the series that was judged"
        )
    return values, ""


# -- D-207: licensed districts keep the series on the home node ---------------


def data_stays_home(district: Any) -> bool:
    """True when ``district``'s returns series must never leave the home node."""
    return str(district or "").strip().upper() in LICENSED_DISTRICTS


def is_home_stub(payload: Any) -> bool:
    return isinstance(payload, Mapping) and payload.get("storage") == STORAGE_HOME_NODE


def home_path(root: "Path | str", tribute_id: str, sha256: str) -> Path:
    """``<root>/<tribute_id>/<sha256>.json``. Refuses a name that could
    traverse out of ``root``: both parts come from a stored row."""
    if not _TRIBUTE_ID.match(str(tribute_id)) or ".." in str(tribute_id):
        raise ValueError(f"tribute id {tribute_id!r} is not a safe path component")
    if not _SHA256.match(str(sha256)):
        raise ValueError(f"sha256 {sha256!r} is not 64 lowercase hex digits")
    return Path(root) / str(tribute_id) / f"{sha256}.json"


def keep_at_home(payload: Mapping[str, Any], *, tribute_id: str, root: "Path | str") -> dict:
    """Write the full payload under ``root`` and return the values-free stub.

    Content-addressed by the series' sha256, so the stub alone locates the
    file and a re-filed identical series rewrites identical bytes. ``root``
    inside the checkout must be under ``data/`` (gitignored) — the same guard
    the CRSP loaders use (D-152). Raises on a write it cannot make; the caller
    decides what to file instead, and never files the values.
    """
    from districts.d2.universe_loader import _guard_path

    target = _guard_path(home_path(root, tribute_id, payload["sha256"]))
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(dict(payload), separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, target)
    return home_stub(payload)


def home_stub(payload: Mapping[str, Any], *, write_error: Optional[str] = None) -> dict:
    """What leaves the home node for a licensed district: no values."""
    stub = {
        "schema": SCHEMA,
        "storage": STORAGE_HOME_NODE,
        "source": payload.get("source"),
        "n_obs": payload.get("n_obs"),
        "n_trials_at_judgment": payload.get("n_trials_at_judgment"),
        "sr_variance": payload.get("sr_variance"),
        "dsr_at_judgment": payload.get("dsr_at_judgment"),
        "sha256": payload.get("sha256"),
        "note": HOME_NOTE,
    }
    if write_error:
        stub["write_error"] = write_error
    return stub


def read_home(
    stub: Any, *, tribute_id: str, root: "Path | str"
) -> Tuple[Optional[list], str, bool]:
    """``(values, reason, missing)`` for a home-node stub. Never raises.

    ``missing`` is True only when the file is simply not on this machine (the
    droplet): the caller reports it, it is not a failure. Everything else —
    a stub without a sha, an unreadable file, a sha or judgment-number
    mismatch, a payload that fails :func:`decode` — is ``(None, reason,
    False)``: fail closed.
    """
    if not is_home_stub(stub):
        return None, "not a home-node-local dsr_returns stub", False
    if stub.get("write_error"):
        return None, f"the home node never wrote this series: {stub['write_error']}", False
    try:
        path = home_path(root, tribute_id, str(stub.get("sha256")))
    except ValueError as exc:
        return None, f"home-node-local stub is malformed: {exc}", False
    if not path.is_file():
        return None, "returns held on the home node — re-check runs there", True
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"home-node returns file {path.name} is unreadable: {exc!r}", False
    if not isinstance(payload, Mapping):
        return None, f"home-node returns file {path.name} is not a JSON object", False
    if payload.get("sha256") != stub.get("sha256"):
        return None, (
            "home-node returns file's sha256 does not match the stub filed with the "
            "verdict — refused"
        ), False
    for key in _JUDGMENT_FIELDS:
        if payload.get(key) != stub.get(key):
            return None, (
                f"home-node returns file's {key} ({payload.get(key)!r}) does not match "
                f"the stub filed with the verdict ({stub.get(key)!r}) — refused"
            ), False
    values, why_not = decode(payload)
    return values, (f"home-node returns file refused: {why_not}" if why_not else ""), False
