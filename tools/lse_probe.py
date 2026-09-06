#!/usr/bin/env python3
"""London Strategic Edge diligence probe — turning-point C11 (D-128).

Runs on the HOME NODE (londonstrategicedge.com is proxy-blocked from build
sessions). Read-only: it prints a report and stores NOTHING — the LSE data
licence forbids redistribution, so no row may land in the repo or fixtures.

Checks, each reported PASS / FAIL / UNKNOWN with the evidence line:
  1. DELISTED  — are dead tickers (LEH, WCOM, ENRNQ, GMGMQ, BBBYQ, SIVBQ) in the
                 stock catalog with real history? (D-007's one hard requirement)
  2. VENUE     — is crypto venue-attributed? The documented tick schema has no
                 exchange field; we look for one in catalog/datasets anyway.
  3. CALENDAR  — does economic_calendar() carry release DATETIMES + names?
                 (H12 blackout windows; RULES Amendment 6)
  4. PIT       — do financial_reports() rows carry a filing/accepted date?
                 (if not, EDGAR stays the fundamentals source — D-055)
  5. MACRO     — do economics() rows carry a release date, or only the period?
                 (SPEC §13 v1.6: known_ts = publication time)
  6. ALLOWANCE — what the client exposes about the shared allowance.

Usage (home node):  python tools/lse_probe.py            # key from .env / env
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DELISTED = ["LEH", "WCOM", "ENRNQ", "GMGMQ", "BBBYQ", "SIVBQ"]
VERDICTS: dict[str, tuple[str, str]] = {}


def _load_key() -> str | None:
    if os.environ.get("LSE_API_KEY"):
        return os.environ["LSE_API_KEY"]
    env = REPO / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("LSE_API_KEY=") and not line.startswith("#"):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                if val and "PASTE" not in val:
                    return val
    return None


def verdict(name: str, status: str, evidence: str) -> None:
    VERDICTS[name] = (status, evidence)
    print(f"  -> {name}: {status} — {evidence}")


def keys_of(rows) -> list[str]:
    try:
        first = rows[0]
        return sorted(first.keys()) if isinstance(first, dict) else [type(first).__name__]
    except Exception:  # noqa: BLE001
        return []


def head(rows, n=3):
    try:
        return json.dumps(list(rows)[:n], default=str)[:600]
    except Exception:  # noqa: BLE001
        return repr(rows)[:600]


def main() -> int:
    key = _load_key()
    if not key:
        print("FAIL: no LSE_API_KEY in environment or .env (see PROGRESS blocked table)")
        return 2
    try:
        from lse import LSE, LSEError  # type: ignore
    except ImportError:
        print("FAIL: lse-data not installed. Run:  python3 -m pip install lse-data")
        return 2

    client = LSE(api_key=key)
    print(f"LSE probe — {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}  (read-only; nothing stored)\n")

    # 1. DELISTED --------------------------------------------------------
    print("[1] DELISTED coverage")
    try:
        stocks = client.catalog("stocks")
        by_sym = {}
        for row in stocks:
            if isinstance(row, dict) and row.get("symbol"):
                by_sym[str(row["symbol"]).upper()] = row
        print(f"  stock catalog rows: {len(stocks)}; row keys: {keys_of(stocks)}")
        found = []
        for sym in DELISTED:
            row = by_sym.get(sym)
            if row is None:
                print(f"  {sym}: ABSENT from catalog")
                continue
            span = {k: row.get(k) for k in row if any(t in k.lower() for t in ("start", "end", "first", "last", "span", "count", "tick"))}
            print(f"  {sym}: present — {span}")
            try:
                bars = client.candles(sym, "1d", limit=5, order="desc")
                print(f"     candles(1d, last 5): {head(bars, 2)}")
                if bars:
                    found.append(sym)
            except LSEError as e:  # type: ignore[misc]
                print(f"     candles error: {e.status} {e.message}")
        n = len(found)
        if n >= 4:
            verdict("DELISTED", "PASS", f"{n}/{len(DELISTED)} dead tickers have price history: {found}")
        elif n >= 1:
            verdict("DELISTED", "PARTIAL", f"only {n}/{len(DELISTED)} dead tickers have history: {found} — coverage is not survivorship-free by default; D-007 EODHD path stands unless LSE support confirms a delisted flag")
        else:
            verdict("DELISTED", "FAIL", "no dead ticker has history — NOT survivorship-free; D2 stays on the D-007 path")
    except Exception as e:  # noqa: BLE001
        verdict("DELISTED", "UNKNOWN", f"catalog/candles failed: {e!r}")

    # 2. VENUE -----------------------------------------------------------
    print("\n[2] Crypto venue attribution")
    try:
        crypto = client.catalog("crypto")
        ks = keys_of(crypto)
        print(f"  crypto catalog rows: {len(crypto)}; row keys: {ks}; sample: {head(crypto, 2)}")
        try:
            ds = client.datasets("crypto")
            print(f"  datasets('crypto'): {head(ds, 3)}")
        except Exception as e:  # noqa: BLE001
            print(f"  datasets('crypto') error: {e!r}")
        venue_keys = [k for k in ks if any(t in k.lower() for t in ("exchange", "venue", "source", "market"))]
        if venue_keys:
            verdict("VENUE", "PASS", f"venue-like fields present: {venue_keys} (confirm values name an exchange)")
        else:
            verdict("VENUE", "FAIL", "no exchange/venue field in the catalog and none in the documented tick schema — crypto is venue-unattributed; D1 use limited to regime backfill (Kraken's own CSVs dominate)")
    except Exception as e:  # noqa: BLE001
        verdict("VENUE", "UNKNOWN", f"catalog('crypto') failed: {e!r}")

    # 3. CALENDAR --------------------------------------------------------
    print("\n[3] Economic calendar (H12 blackout windows)")
    try:
        start = (dt.date.today() - dt.timedelta(days=30)).isoformat()
        cal = client.economic_calendar(region="US", start=start)
        ks = keys_of(cal)
        print(f"  rows: {len(cal)}; keys: {ks}; sample: {head(cal, 3)}")
        has_time = any(any(t in k.lower() for t in ("time", "datetime", "timestamp")) for k in ks)
        has_name = any(any(t in k.lower() for t in ("event", "name", "title", "indicator")) for k in ks)
        if has_time and has_name:
            verdict("CALENDAR", "PASS", "release datetime + event name present — usable for H12 blackout windows (verify timezone)")
        else:
            verdict("CALENDAR", "PARTIAL", f"time={has_time} name={has_name}; official BLS/FOMC/BEA schedules remain the primary source")
    except Exception as e:  # noqa: BLE001
        verdict("CALENDAR", "UNKNOWN", f"economic_calendar failed: {e!r}")

    # 4. PIT -------------------------------------------------------------
    print("\n[4] Financial reports — point-in-time keyability")
    try:
        rep = client.financial_reports("AAPL", report_type="income", period="FY")
        ks = keys_of(rep)
        print(f"  rows: {len(rep)}; keys: {ks}; sample: {head(rep, 1)}")
        pit = [k for k in ks if any(t in k.lower() for t in ("filed", "filing", "accepted", "published", "release"))]
        if pit:
            verdict("PIT", "PASS", f"filing-date-like fields: {pit} — could be PIT-keyed; EDGAR still authoritative until cross-checked")
        else:
            verdict("PIT", "FAIL", "no filing/accepted date field — period-end keyed only; EDGAR stays the fundamentals source (D-055)")
    except Exception as e:  # noqa: BLE001
        verdict("PIT", "UNKNOWN", f"financial_reports failed: {e!r}")

    # 5. MACRO -----------------------------------------------------------
    print("\n[5] Macro series — release date vs reference period")
    try:
        cpi = client.economics("cpi_yoy")
        ks = keys_of(cpi)
        print(f"  cpi_yoy rows: {len(cpi)}; keys: {ks}; last: {head(list(cpi)[-3:], 3)}")
        rel = [k for k in ks if any(t in k.lower() for t in ("release", "published", "known", "vintage"))]
        if rel:
            verdict("MACRO", "PASS", f"release-date fields: {rel}")
        else:
            verdict("MACRO", "FAIL", "only (date, value) — reference-period keyed; Observatory must attach release timestamps from the calendar or official schedules before use")
    except Exception as e:  # noqa: BLE001
        verdict("MACRO", "UNKNOWN", f"economics('cpi_yoy') failed: {e!r}")

    # 6. ALLOWANCE -------------------------------------------------------
    print("\n[6] Allowance")
    hit = None
    for attr in ("usage", "vault_usage", "allowance"):
        fn = getattr(client, attr, None)
        if callable(fn):
            try:
                hit = (attr, fn())
                break
            except Exception as e:  # noqa: BLE001
                print(f"  client.{attr}() error: {e!r}")
    if hit:
        verdict("ALLOWANCE", "PASS", f"client.{hit[0]}() -> {json.dumps(hit[1], default=str)[:400]}")
    else:
        verdict("ALLOWANCE", "UNKNOWN", "client 0.14 exposes no usage method; check GET /vault/usage with the key in a browser and paste the JSON")

    print("\n===== C11 SUMMARY (paste this block back) =====")
    for name, (status, evidence) in VERDICTS.items():
        print(f"C11 {name}: {status} — {evidence}")
    print("================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
