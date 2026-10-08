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
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping, Optional, Sequence, Tuple

SCHEMA = "dsr_returns/v1"
STATS_KEY = "dsr_returns"
ARTIFACT_KEY = "gamemaker.dsr_returns"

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
    verdict; ``(None, reason)`` otherwise. Never raises."""
    if payload is None:
        return None, "no dsr_returns payload on the stored verdict (judged before D-198)"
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
