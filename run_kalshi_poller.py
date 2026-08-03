#!/usr/bin/env python3
"""Run the D3 Kalshi poller (books + trades for tracked economic series).

Usage:
    python run_kalshi_poller.py          # poll forever at the configured cadence
    python run_kalshi_poller.py --once   # one cycle, print what happened, exit

--once is the live self-test (same role as tools/check_venue_access.py for D1):
run it first on a new node to verify API reachability and that every series in
config/d3_universe.yaml resolves to real open markets. Exit code 0 iff the
cycle polled at least one market with zero failures.
"""
from __future__ import annotations

import logging
import sys

from cornucopia.kalshi.config import KalshiPollerConfig
from cornucopia.kalshi.poller import KalshiPoller


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = KalshiPollerConfig()
    poller = KalshiPoller(config)
    logging.getLogger("kalshi").info(
        "starting poller node=%s arctic=%s universe=%s cadence=%ss",
        config.node_id, config.arctic_uri, config.universe_path, config.poll_seconds,
    )

    if "--once" in sys.argv[1:]:
        from cornucopia.recorder.storage import ArcticWriter

        poller.writer = ArcticWriter(config.arctic_uri)
        stats = poller.run_cycle()
        print(f"\n--once result: {stats.summary()}")
        for name, exc in stats.failures:
            print(f"  FAILED {name}: {exc}")
        return 0 if stats.ok else 1

    poller.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
