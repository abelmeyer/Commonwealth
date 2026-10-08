#!/usr/bin/env python3
"""Preflight: can this machine reach the research data venues? (D-196, D-195)

W17's District 1 cache pulls from Kraken (spot bars/trades) and Bybit (perpetual
funding history); W16's Options Lab pulls Deribit trade/DVOL history. None of
them could be tried from the sandbox that built them, and Binance was already
measured geo-blocked from the home node (D-032). This sends ONE small public GET
per endpoint -- the same hosts and paths the loaders use, no key, no cache
write -- and prints one line each: reachable or not, HTTP status, latency.

Usage:
    python tools/check_venues.py

Exit 0 if every endpoint answered with usable JSON, 1 otherwise.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from typing import Callable, List, NamedTuple, Optional, Tuple

USER_AGENT = "commonwealth-research/1.0"


class Probe(NamedTuple):
    venue: str
    what: str
    url: str


#: The exact hosts the loaders call; the paths are their cheapest public reads.
PROBES: "List[Probe]" = [
    Probe("kraken", "time", "https://api.kraken.com/0/public/Time"),
    Probe("kraken", "ohlc", "https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=1440"),
    Probe("bybit", "time", "https://api.bybit.com/v5/market/time"),
    Probe(
        "bybit",
        "funding",
        "https://api.bybit.com/v5/market/funding/history?category=linear&symbol=BTCUSDT&limit=1",
    ),
    Probe("deribit", "time", "https://www.deribit.com/api/v2/public/get_time"),
]

#: (status, body) for a URL; raises on a transport failure.
Fetch = Callable[[str, float], Tuple[int, bytes]]


def _fetch(url: str, timeout: float) -> "Tuple[int, bytes]":
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(65536)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(512) if exc.fp is not None else b""


def _venue_error(venue: str, payload: object) -> "Optional[str]":
    """The venue's own in-band error, if its JSON envelope carries one."""
    if not isinstance(payload, dict):
        return "not a JSON object"
    if venue == "kraken" and payload.get("error"):
        return "; ".join(map(str, payload["error"]))
    if venue == "bybit" and payload.get("retCode") not in (0, None):
        return f"retCode {payload.get('retCode')}: {payload.get('retMsg')}"
    if venue == "deribit" and "error" in payload:
        return str(payload["error"])
    return None


def check(probe: Probe, fetch: Fetch = _fetch, timeout: float = 15.0) -> "Tuple[bool, str]":
    t0 = time.monotonic()
    try:
        status, body = fetch(probe.url, timeout)
    except Exception as exc:  # noqa: BLE001 - every transport failure is the answer
        return False, f"UNREACHABLE {type(exc).__name__}: {str(exc)[:160]}"
    ms = (time.monotonic() - t0) * 1000
    if status != 200:
        snippet = body[:160].decode("utf-8", "replace").replace("\n", " ")
        return False, f"FAIL HTTP {status} {ms:.0f}ms {snippet}"
    try:
        payload = json.loads(body)
    except ValueError:
        return False, f"FAIL HTTP 200 {ms:.0f}ms but the body is not JSON"
    err = _venue_error(probe.venue, payload)
    if err:
        return False, f"FAIL HTTP 200 {ms:.0f}ms venue error: {err[:160]}"
    return True, f"OK HTTP 200 {ms:.0f}ms"


def main(fetch: Fetch = _fetch) -> int:
    all_ok = True
    for probe in PROBES:
        ok, line = check(probe, fetch)
        all_ok &= ok
        print(f"{probe.venue:<8} {probe.what:<8} {line}")
    print("venues: ALL REACHABLE" if all_ok else "venues: NOT ALL REACHABLE")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
