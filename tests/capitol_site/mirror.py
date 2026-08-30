"""A deliberately small Python MIRROR of the site's mapping rules.

WHY THIS EXISTS, STATED PLAINLY: the site's logic is JavaScript, and the test
suite is Python that must run in CI with no browser. Rather than leave the
mapping rules untested, this module re-implements the *semantic* rules — the
ones the honesty invariants depend on — in Python, so a large part of the
suite is pure Python and can never skip.

Three things keep the mirror from drifting away from the site:

1. **The lookup tables are not mirrored at all.** ``load_rules()`` extracts and
   parses the SAME strict-JSON block the browser loads from
   ``capitol/site/js/rules.js``. Labels, tones, glyphs, thresholds, glossary
   text and the page list therefore have exactly one copy in the repo.
2. Only the small algorithmic rules are re-written here (envelope resolution,
   the freshness bands, missing-value formatting, the never-fabricate-N rule,
   href safety). That is roughly a hundred lines, not a second application.
3. ``test_js_parity.py`` runs the REAL shipped JavaScript under node over the
   same fixtures and asserts it agrees with this mirror value for value. If
   the mirror and the site ever disagree, that test fails.

Nothing here is imported by the site. It is test-only.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SITE = REPO_ROOT / "capitol" / "site"
RULES_JS = SITE / "js" / "rules.js"

_BEGIN = "/* CAPITOL-RULES-JSON-BEGIN */"
_END = "/* CAPITOL-RULES-JSON-END */"


def load_rules() -> dict:
    """Parse the site's own rules table — the single copy, not a duplicate."""
    source = RULES_JS.read_text(encoding="utf-8")
    start = source.index(_BEGIN) + len(_BEGIN)
    end = source.index(_END)
    block = source[start:end].strip()
    block = re.sub(r"^var\s+CAPITOL_RULES\s*=\s*", "", block).rstrip()
    assert block.endswith(";"), "the rules block must be a single assignment ending in ';'"
    return json.loads(block[:-1])


RULES = load_rules()
MISSING = RULES["missing"]

KNOWN_STATUSES = ("live", "empty", "unavailable")


# --------------------------------------------------------------- formatting

def to_fixed(value: float, decimals: int) -> str:
    """JavaScript ``Number.prototype.toFixed`` semantics, so the mirror and the
    site format the same number identically.

    ``Decimal(value)`` — the EXACT binary value of the double, not
    ``Decimal(repr(value))`` — is the load-bearing detail. toFixed rounds the
    stored double, so ``(4.7085).toFixed(3)`` is "4.708": the double is a hair
    below the decimal literal. Rounding the pretty-printed literal instead
    gives "4.709" and the mirror silently disagrees with the site about a
    number that is on the fill-simulator page."""
    quant = Decimal(1).scaleb(-decimals)
    return str(Decimal(value).quantize(quant, rounding=ROUND_HALF_UP))


def num(value, decimals=None, suffix="") -> str:
    """A number, or the em dash. Never a zero standing in for 'unknown'."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return MISSING
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return MISSING
    s = to_fixed(float(value), decimals) if decimals is not None else _js_number(value)
    return s + suffix if suffix else s


def _js_number(value) -> str:
    """``String(x)`` for a JS number. Python and JavaScript agree on the digits
    but not on the exponent's padding — Python writes ``1e-07`` where JS writes
    ``1e-7`` — so the exponent is normalised here."""
    f = float(value)
    if f == int(f) and abs(f) < 1e21:
        return str(int(f))
    s = repr(f)
    if "e" in s:
        mantissa, exponent = s.split("e")
        sign, digits = exponent[0], exponent[1:].lstrip("0") or "0"
        s = f"{mantissa}e{sign}{digits}"
    return s


def count(value) -> str:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return MISSING
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return MISSING
    # JS Math.round breaks ties toward +infinity; Python's round() is
    # banker's rounding. floor(x + 0.5) is Math.round.
    return f"{math.floor(float(value) + 0.5):,}"


def text(value) -> str:
    if not isinstance(value, str):
        return MISSING
    stripped = value.strip()
    return MISSING if stripped == "" else stripped


# ----------------------------------------------------------------- envelope

def envelope(raw, name="") -> dict:
    """Unwrap the v1 envelope. A file that is missing, not an object, or
    carries an unrecognised status becomes ``unknown`` — which presents as
    could-not-read. It is never silently downgraded to ``empty``."""
    if not isinstance(raw, dict):
        return {"name": name or MISSING, "state": "unknown", "note": "", "data": {},
                "provenance": {}, "malformed": True}
    prov = raw.get("provenance") if isinstance(raw.get("provenance"), dict) else {}
    status = prov.get("status")
    known = status in KNOWN_STATUSES
    return {
        "name": raw.get("name") if isinstance(raw.get("name"), str) else (name or MISSING),
        "state": status if known else "unknown",
        "note": prov.get("note") if isinstance(prov.get("note"), str) else "",
        "data": raw.get("data") if isinstance(raw.get("data"), dict) else {},
        "provenance": prov,
        "malformed": not known,
    }


def status_presentation(state: str) -> dict:
    return RULES["status"].get(state, RULES["status"]["unknown"])


# ---------------------------------------------------------------- freshness

def _parse_utc(value):
    if not isinstance(value, str) or value.strip() == "":
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def human_age(hours) -> str:
    if hours is None or hours < 0:
        return MISSING
    total = int(hours * 60)
    days, rem = divmod(total, 1440)
    hrs, mins = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hrs}h ago"
    if hrs > 0:
        return f"{hrs}h {mins}m ago"
    return f"{mins}m ago"


def freshness(meta_raw, now_iso: str) -> dict:
    """Amber past 24h, red past 72h — and RED, never silence, when the age
    cannot be determined at all. A stale green is worse than no green."""
    env = envelope(meta_raw, "meta")
    generated = _parse_utc(env["provenance"].get("generated_at_utc"))
    now = _parse_utc(now_iso)
    fresh_rules = RULES["freshness"]
    if generated is None or now is None:
        unknown = fresh_rules["unknown"]
        return {"tone": unknown["tone"], "label": unknown["label"], "age_hours": None,
                "age_text": MISSING, "detail": unknown["detail"]}
    hours = (now - generated).total_seconds() / 3600.0
    if hours >= fresh_rules["red_after_hours"]:
        band = fresh_rules["bands"]["red"]
    elif hours >= fresh_rules["amber_after_hours"]:
        band = fresh_rules["bands"]["amber"]
    else:
        band = fresh_rules["bands"]["ok"]
    return {"tone": band["tone"], "label": band["label"], "age_hours": hours,
            "age_text": human_age(hours),
            "detail": (f"Snapshot written {human_age(hours)}. Amber past "
                       f"{fresh_rules['amber_after_hours']}h, red past "
                       f"{fresh_rules['red_after_hours']}h.")}


# --------------------------------------------------------------------- href

def safe_href(href):
    """Only a bare local page this site actually ships. No host, no scheme, no
    traversal, and no link into a view a later round will add."""
    if not isinstance(href, str):
        return None
    if not re.match(RULES["href_pattern"], href):
        return None
    base = href.split("#")[0]
    if base == "":  # same-page fragment: local by definition
        return href
    return href if base in RULES["pages"] else None


# ------------------------------------------------------------------ the N

def trials_headline(trials_raw) -> str:
    """The rule that matters most on this page: 'we could not look' must never
    render as 'no experiments have run'."""
    env = envelope(trials_raw, "trials")
    if env["state"] in ("unavailable", "unknown"):
        return MISSING
    return count(env["data"].get("global_n"))


# ------------------------------------------------------------------- hashes

def hash32(s: str) -> int:
    h = 0x811C9DC5
    for ch in s:
        h ^= ord(ch)
        h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) & 0xFFFFFFFF
    return h


def unit(seed: str) -> float:
    return hash32(seed) / 4294967296.0
