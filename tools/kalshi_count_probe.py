#!/usr/bin/env python3
"""Diagnose what Kalshi's ``count_fp`` field actually MEANS (D-072).

The D-066 diagnostic answered its question on the first live run: the ~1,600
trades dropped per cycle carry counts like ``'0.21'``, ``'0.01'``, ``'0.33'``
— fractional values that ``int(round(...))`` maps to zero. What it did NOT
settle is which of two very different things that means, and the two imply
opposite fixes:

  (A) ``count_fp`` is a plain float contract count, most trades are whole
      contracts, and sub-1 values are genuine dust. Fix: keep dropping them
      (or store a fractional size), and the 4% loss is real but correct.

  (B) ``count_fp`` is scaled by 100 — the same "dollar-style" formatting that
      D-059 found on prices, where ``'0.8800'`` meant 88 cents. Then ``0.21``
      is 21 contracts, ``0.01`` is 1 contract, and we are silently discarding
      4% of D3 trades AND storing every surviving trade's size 100x too small.
      (B) is much worse and is invisible in the current data.

The distribution decides it. Under (A) the counts we successfully parse are
overwhelmingly whole numbers (1.0, 5.0, 250.0). Under (B) they are arbitrary
two-decimal values (1.37, 0.86) and essentially none are integral.

Read-only: this only GETs public market data. Run it on any node with network
access to Kalshi.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

# Scripts in tools/ run with tools/ as sys.path[0], not the repo root — the
# same line every other tool here carries, and the one this script shipped
# without (operator hit ModuleNotFoundError on first run, 2026-08-06).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornucopia.kalshi.client import KalshiClient
from cornucopia.kalshi.config import KalshiPollerConfig
from cornucopia.kalshi.normalize import _COUNT_KEYS, _first

MAX_MARKETS = 40


def main() -> int:
    config = KalshiPollerConfig()
    client = KalshiClient(config.api_base, timeout=config.request_timeout)
    universe = config.load_universe()

    values: list[float] = []
    raw_samples: list[str] = []
    key_hits: Counter = Counter()
    markets_seen = 0

    for series in universe["series"]:
        try:
            markets = client.open_markets(series)
        except Exception as exc:  # noqa: BLE001 - a dead series must not stop the probe
            print(f"  (series {series} failed: {type(exc).__name__}: {exc})")
            continue
        for market in markets:
            ticker = market.get("ticker") if isinstance(market, dict) else market
            if not ticker:
                continue
            markets_seen += 1
            if markets_seen > MAX_MARKETS:
                break
            try:
                trades = client.trades(str(ticker))
            except Exception:  # noqa: BLE001
                continue
            for t in trades:
                for key in _COUNT_KEYS:
                    if t.get(key) is not None:
                        key_hits[key] += 1
                        break
                raw = _first(t, _COUNT_KEYS)
                if raw is None:
                    continue
                if len(raw_samples) < 15:
                    raw_samples.append(f"{raw!r}")
                try:
                    values.append(float(raw))
                except (TypeError, ValueError):
                    pass
        if markets_seen > MAX_MARKETS:
            break

    if not values:
        print("No trades observed — cannot conclude. Try again during market hours.")
        return 2

    integral = sum(1 for v in values if abs(v - round(v)) < 1e-9)
    sub_one = sum(1 for v in values if v < 1.0)
    hundredths = sum(1 for v in values if abs(v * 100 - round(v * 100)) < 1e-9)

    print(f"\nmarkets sampled : {min(markets_seen, MAX_MARKETS)}")
    print(f"trades observed : {len(values)}")
    print(f"count field used: {dict(key_hits)}")
    print(f"raw samples     : {', '.join(raw_samples)}")
    print(f"min / max       : {min(values)} / {max(values)}")
    print(f"whole numbers   : {integral}/{len(values)} ({100*integral/len(values):.1f}%)")
    print(f"below 1.0       : {sub_one}/{len(values)} ({100*sub_one/len(values):.1f}%)")
    print(f"exact hundredths: {hundredths}/{len(values)} ({100*hundredths/len(values):.1f}%)")

    print("\nREADING:")
    if integral / len(values) > 0.95:
        print("  (A) counts are whole contracts. Sub-1 values are genuine dust;")
        print("      dropping them loses real trades but stores nothing wrong.")
        print("      -> widen the stored size to a float, or accept the drop knowingly.")
    elif hundredths / len(values) > 0.95 and integral / len(values) < 0.5:
        print("  (B) counts look SCALED BY 100 (two-decimal values, few whole")
        print("      numbers) — the D-059 dollar-formatting pattern again.")
        print("      -> every stored size is 100x too small. Multiply by 100")
        print("         and re-record; this is a data-correctness bug.")
    else:
        print("  INCONCLUSIVE — the distribution matches neither cleanly.")
        print("  Paste this output; do not change the parser on a guess.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
