"""Orchestration: tickers -> validated D2 fundamentals dataframe.

Fetch + normalize + schema-validate for a list of tickers, one company at a
time, fault-isolated (a delisted ticker or a company with no XBRL facts must
not cost the rest of the batch — the D-032/D-038 per-symbol isolation lesson
applied here). This module stops at "here is a validated dataframe"; it does
not write to ArcticDB or touch ``cornucopia.recorder`` — that wiring is for
later integration (docs/parallel-tracks.md Track B charter), most likely
alongside a D2 universe file the way ``config/d1_universe.yaml`` /
``config/d3_universe.yaml`` drive the recorder and Kalshi poller today.
"""
from __future__ import annotations

import logging
from typing import Any, NamedTuple, Optional

import pandas as pd

from . import normalize as N
from . import schemas as S
from .client import EdgarClient

log = logging.getLogger("edgar.loader")


class TickerStats(NamedTuple):
    cik: int
    fetched: int
    kept: int
    dropped: int


class LoadResult:
    """What one ``load_fundamentals`` call did — dataframe plus per-ticker accounting."""

    def __init__(self) -> None:
        self.dataframe: pd.DataFrame = pd.DataFrame()
        self.per_ticker: "dict[str, TickerStats]" = {}
        self.failures: "list[tuple[str, Exception]]" = []

    @property
    def ok(self) -> bool:
        return not self.failures

    def summary(self) -> str:
        total_rows = len(self.dataframe)
        total_dropped = sum(s.dropped for s in self.per_ticker.values())
        return (
            f"tickers={len(self.per_ticker)} rows={total_rows} "
            f"dropped_unparseable={total_dropped} failures={len(self.failures)}"
        )


def load_fundamentals(tickers: "list[str]", client: Optional[EdgarClient] = None) -> LoadResult:
    """Fetch + normalize + validate EDGAR fundamentals for every ticker.

    A ticker whose fetch raises (unknown company, no facts, network error) is
    recorded in ``result.failures`` and skipped; every other ticker is still
    attempted. The returned dataframe is empty (not raised) when every ticker
    fails or yields zero readable facts.
    """
    client = client or EdgarClient()
    result = LoadResult()
    all_rows: "list[dict[str, Any]]" = []

    for ticker in tickers:
        try:
            cik, raw_facts = client.fetch_facts(ticker)
        except Exception as exc:  # noqa: BLE001 - isolate tickers
            result.failures.append((ticker, exc))
            log.error("ticker %s: fetch failed: %s", ticker, exc)
            continue

        rows = N.normalize_facts(ticker, cik, raw_facts)
        result.per_ticker[ticker] = TickerStats(
            cik=cik, fetched=len(raw_facts), kept=len(rows), dropped=len(raw_facts) - len(rows)
        )
        all_rows.extend(rows)

    if all_rows:
        result.dataframe = S.validate(S.CHANNEL_EDGAR_FUNDAMENTALS, pd.DataFrame(all_rows))
    log.info("load done: %s", result.summary())
    return result
