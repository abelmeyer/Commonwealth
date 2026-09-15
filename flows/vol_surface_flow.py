"""Daily Deribit vol-surface refit (SPEC §13/§14 Phase 8).

Fits BTC and ETH independently each run via ``options_lab.vol_surface`` and
``options_lab.arbitrage`` (never reimplemented here — this module is
orchestration only) and writes two kinds of record per currency:

- ``data/vol_surface/<CCY>/<YYYY-MM-DD>.json`` — the day's fit: per-slice SVI
  parameters, RMSE, quote counts, and the arbitrage-check verdict.
- one append-only line per currency in ``data/vol_surface/journal.jsonl``, the
  running log a human or another flow can tail without opening every dated
  file.

**Honest-empty doctrine (CLAUDE.md):** a currency whose Deribit calls fail
outright, or whose fetch succeeds but leaves no expiry with enough usable
quotes to fit, is recorded as a FAILED day with the reason. It is never
written as an empty or partial surface, and it is never skipped — the dated
JSON file and the journal line land either way, so a bad day is as visible in
the record as a good one.

This module is intentionally a standalone script (``python -m
flows.vol_surface_flow``) rather than a ``flows.skeleton.WiredLoop`` like the
five standing loops in this package: it owns its own file layout (dated JSON +
append-only journal, not the ``flows.artifacts`` envelope) per the Phase 8
brief, and nothing here reads or writes anything else in this package.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from options_lab.config import VolSurfaceConfig
from options_lab.deribit import DeribitClient, Fetch, http_fetch
from options_lab.quotes import build_slice_quotes
from options_lab.vol_surface import fit_svi_surface

log = logging.getLogger("flows.vol_surface")


def _as_utc(now: Optional[datetime]) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)


def _fit_currency(
    client: DeribitClient, currency: str, now_ms: float, min_quotes: int
) -> "dict[str, Any]":
    """One currency's day: OK with a full fit, or FAILED with why. Never partial."""
    try:
        instruments = client.get_instruments(currency)
        book_summary = client.get_book_summary_by_currency(currency)
    except Exception as exc:  # noqa: BLE001 - the whole point is to record this, not swallow it
        log.warning("vol-surface refit for %s: fetch failed: %s", currency, exc)
        return {"currency": currency, "status": "FAILED", "reason": f"{type(exc).__name__}: {exc}"}

    quotes, reports = build_slice_quotes(
        instruments, book_summary, now_ms=now_ms, min_quotes=min_quotes,
    )
    slice_reports = [asdict(r) for r in reports]

    if not quotes:
        return {
            "currency": currency,
            "status": "FAILED",
            "reason": "no expiry produced enough usable quotes to fit",
            "slice_reports": slice_reports,
        }

    fit = fit_svi_surface(quotes)
    return {
        "currency": currency,
        "status": "OK",
        "slice_reports": slice_reports,
        "slices": [
            {
                "maturity": sf.slice.maturity,
                "forward": sf.slice.forward,
                "params": {
                    "a": sf.slice.params.a,
                    "b": sf.slice.params.b,
                    "rho": sf.slice.params.rho,
                    "m": sf.slice.params.m,
                    "sigma": sf.slice.params.sigma,
                },
                "vol_rmse": sf.vol_rmse,
                "converged": sf.converged,
                "iterations": sf.iterations,
            }
            for sf in fit.slice_fits
        ],
        "vol_rmse": fit.vol_rmse,
        "arbitrage": {
            "is_arbitrage_free": fit.is_arbitrage_free,
            "n_violations": len(fit.arbitrage.violations),
            "summary": fit.arbitrage.summary(),
        },
    }


def run_once(
    fetch: Fetch,
    now: Optional[datetime] = None,
    out_dir: Optional[Path] = None,
) -> "dict[str, Any]":
    """Fit BTC and ETH once, write the dated records, append the journal.

    ``fetch`` and ``now`` are the injection seams: ``fetch`` swaps in a canned
    transport for tests (and is what makes this module network-free in CI),
    ``now`` fixes the as-of instant so a refit is reproducible. ``out_dir``
    defaults to ``VolSurfaceConfig().out_dir`` (``data/vol_surface``); every
    other setting (API base, pacing, retries, currencies, the per-slice quote
    floor) comes from ``VolSurfaceConfig`` alone, read fresh on every call so
    an ``.env`` change takes effect without touching this module.
    """
    config = VolSurfaceConfig()
    now = _as_utc(now)
    out_dir = Path(out_dir) if out_dir is not None else config.out_dir
    now_ms = now.timestamp() * 1000.0
    date_str = now.strftime("%Y-%m-%d")

    client = DeribitClient(
        config.api_base,
        config.request_timeout,
        fetch,
        min_request_interval=config.min_request_interval,
        max_retries=config.max_retries,
        retry_backoff_seconds=config.retry_backoff_seconds,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    journal_path = out_dir / "journal.jsonl"

    results: "list[dict[str, Any]]" = []
    journal_lines: "list[str]" = []
    for currency in config.currencies:
        result = _fit_currency(client, currency, now_ms, config.min_quotes_per_slice)
        results.append(result)

        currency_dir = out_dir / currency
        currency_dir.mkdir(parents=True, exist_ok=True)
        record = {"date": date_str, "as_of": now.isoformat(), **result}
        (currency_dir / f"{date_str}.json").write_text(json.dumps(record, indent=2, sort_keys=True))

        journal_entry = {"date": date_str, "as_of": now.isoformat(), "currency": currency, "status": result["status"]}
        if result["status"] == "FAILED":
            journal_entry["reason"] = result.get("reason")
        journal_lines.append(json.dumps(journal_entry, sort_keys=True))

    # Appended once, after every currency's record has already landed on disk:
    # a crash mid-loop leaves the journal short of an entry rather than long of
    # a lie about a file that was never actually written.
    with open(journal_path, "a") as fh:
        for line in journal_lines:
            fh.write(line + "\n")

    ok = all(result["status"] == "OK" for result in results)
    return {"date": date_str, "as_of": now.isoformat(), "ok": ok, "results": results}


def _main() -> int:  # pragma: no cover - exercised only as a systemd ExecStart
    """Entry point for ``deploy/commonwealth-volsurface.service``: one refit,
    real Deribit transport, exit code mirrors whether every currency's day
    came back OK (0) or at least one was FAILED (1) — so a bad Deribit day
    shows up as a failed systemd unit, not a silent green run.
    """
    logging.basicConfig(level=logging.INFO)
    report = run_once(http_fetch)
    print(json.dumps({
        "date": report["date"],
        "ok": report["ok"],
        "currencies": [(r["currency"], r["status"]) for r in report["results"]],
    }))
    return 0 if report["ok"] else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
