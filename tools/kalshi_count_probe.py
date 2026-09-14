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

**The 2026-09-12 run made the distribution test inconclusive and that is
itself informative**: 893 trades across 40 markets came back 87.1% whole
numbers, 100% exact hundredths, 3% below 1.0, max 2500 — too integral for
(B), too fractional for (A)'s 95% threshold. Raw samples read '4.00',
'5.00', '10.00', which under (B) would mean 400 and 1,000 contracts on a
single trade of a market whose whole volume is often smaller than that.

So the probe now asks a question that does not depend on a threshold:
**conservation against the venue's own aggregate.** Kalshi publishes each
market's total ``volume`` in contracts, and ``trades()`` pages through that
market's entire history, so summing ``count_fp`` over every trade must
reproduce ``volume`` if — and only if — ``count_fp`` is denominated in
contracts. Under (A) the ratio is 1. Under (B) it is 0.01, because each
stored count would be a hundredth of the true size. Nothing about the shape
of the distribution can talk its way past that.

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
#: Markets to run the conservation check on. Each one pages that market's
#: whole trade history, so this is the expensive half of the probe.
MAX_CONSERVATION = 12
#: Skip the extremes: a market with no trades proves nothing, and a very busy
#: one costs many pages for the same single data point.
CONSERVATION_VOLUME_RANGE = (1.0, 50_000.0)
_VOLUME_KEYS = ("volume", "total_volume", "volume_contracts")


def _market_volume(market: "dict") -> "float | None":
    for key in _VOLUME_KEYS:
        raw = market.get(key)
        if raw is None:
            continue
        try:
            return float(raw)
        except (TypeError, ValueError):
            continue
    return None


def main() -> int:
    config = KalshiPollerConfig()
    client = KalshiClient(
        config.api_base,
        timeout=config.request_timeout,
        min_request_interval=config.min_request_interval,
        max_retries=config.max_retries,
        retry_backoff_seconds=config.retry_backoff_seconds,
    )
    universe = config.load_universe()

    values: list[float] = []
    raw_samples: list[str] = []
    key_hits: Counter = Counter()
    markets_seen = 0
    conservation: list[tuple[str, float, float]] = []  # (ticker, venue volume, summed counts)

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
            volume = _market_volume(market) if isinstance(market, dict) else None
            summed = 0.0
            counted = 0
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
                    parsed = float(raw)
                except (TypeError, ValueError):
                    continue
                values.append(parsed)
                summed += parsed
                counted += 1
            if (
                volume is not None
                and counted
                and len(conservation) < MAX_CONSERVATION
                and CONSERVATION_VOLUME_RANGE[0] <= volume <= CONSERVATION_VOLUME_RANGE[1]
            ):
                conservation.append((str(ticker), volume, summed))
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

    ratios = [s / v for _, v, s in conservation if v > 0]
    if conservation:
        print("\nconservation — summed trade counts vs the venue's own volume, in contracts:")
        for ticker, volume, summed in conservation:
            print(f"  {ticker:<28} volume {volume:>10.2f}   summed {summed:>10.2f}   ratio {summed / volume:>7.3f}")
    else:
        print("\nconservation: no market carried both a volume and parseable trades — see READING.")

    print("\nREADING:")
    if ratios:
        ratios.sort()
        median = ratios[len(ratios) // 2]
        print(f"  median ratio (summed counts / venue volume): {median:.4f}")
        if 0.9 <= median <= 1.1:
            print("  (A) CONFIRMED — count_fp is denominated in CONTRACTS. The summed")
            print("      trade counts reproduce the venue's own volume, so no scaling")
            print("      is being lost. The fractional minority is genuine sub-contract")
            print("      size, and rounding it to an integer is what discards it.")
            print("      -> store size as a float and stop dropping sub-1 trades;")
            print("         nothing already recorded is wrong in magnitude.")
            return 0
        if 0.005 <= median <= 0.02:
            print("  (B) CONFIRMED — count_fp is SCALED BY 100. The summed counts come")
            print("      to a hundredth of the venue's own volume.")
            print("      -> every stored size is 100x too small: multiply by 100 and")
            print("         re-record. This is a data-correctness bug (D-059 again).")
            return 0
        print("  NEITHER — the ratio matches no clean denomination. Paste this output;")
        print("  do not change the parser on a guess.")
        return 0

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
