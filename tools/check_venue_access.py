#!/usr/bin/env python3
"""Preflight: which configured venues can this machine actually reach?

Run this BEFORE committing a machine to a 72h recording run (SPEC §18 Phase 0
acceptance). It asks each venue in ``config/d1_universe.yaml`` for its symbol
metadata — the same call the recorder makes on startup — and reports reachable
vs. blocked, without opening any websocket or writing any data.

The case this exists for: several major venues answer HTTP 451 (Unavailable For
Legal Reasons) to US-resident IPs. That is an access problem, not a recorder
bug, and it decides *where* the recorder has to live (see DECISIONS D-032).

Usage:
    python tools/check_venue_access.py

Exit code 0 if at least one venue is reachable, 1 if none are.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.recorder.config import RecorderConfig  # noqa: E402
from cornucopia.recorder.feed import venue_failure_hint  # noqa: E402


def main() -> int:
    from cryptofeed.exchanges import BinanceFutures, Bybit

    exchange_classes = {"binance_futures": BinanceFutures, "bybit": Bybit}

    config = RecorderConfig()
    universe = config.load_universe()

    print(f"Checking venue reachability from this machine ({config.node_id})\n")

    reachable, blocked = [], []
    for venue_name in universe["venues"]:
        cls = exchange_classes.get(venue_name)
        if cls is None:
            print(f"  ?  {venue_name:<18} unsupported venue name in universe file")
            continue
        try:
            symbols = cls.symbols()
            print(f"  OK {venue_name:<18} reachable ({len(symbols)} symbols advertised)")
            reachable.append(venue_name)
        except Exception as exc:  # noqa: BLE001 - report, never raise
            print(f"  XX {venue_name:<18} {venue_failure_hint(exc)}")
            blocked.append(venue_name)

    print()
    if not reachable:
        print("No venue is reachable from this machine — recording here would capture nothing.")
        print("Options: run the recorder on a VPS in a permitted jurisdiction, or record only")
        print("venues that answer from your location (edit config/d1_universe.yaml).")
        return 1

    print(f"Reachable: {', '.join(reachable)}")
    if blocked:
        print(f"Blocked:   {', '.join(blocked)} — the recorder will start DEGRADED and record the rest.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
