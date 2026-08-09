"""MiroFish — the D3 pre-registered forecasting harness (SPEC §4, §10; RULES §4).

A forecast is registered before its event resolves, together with the market
price and the base rate at that moment, and is later scored by Brier and log
loss against BOTH of those benchmarks. Beating neither is the null hypothesis
and the default reading::

    from mirofish import (
        BaseRate, Category, ContractRef, ForecastRecord, MiroFishRun,
        Outcome, ScriptedMiroFishClient, quote_at, score_record,
    )

    record = ForecastRecord("data/mirofish/forecasts.jsonl")
    contract = ContractRef("KXCPIYOY-26AUG-T3.2", "Will CPI YoY be above 3.2%?",
                           Category.INFLATION)

    run = MiroFishRun(record, client, recorded_book)
    run.forecast(contract, BaseRate(0.41, source="FRED CPIAUCSL",
                                    method="frequency, 2015-2025 prints"))
    ...
    record.resolve(contract.event_ticker, Outcome.YES, resolved_at=venue_settlement_ts)

    print(score_record(record).to_markdown())

**The invariant this package exists to enforce**: a forecast recorded after its
event resolved, or edited after registration, is *impossible* — not
discouraged. The record is append-only at the OS (``O_APPEND``), hash-chained
so an out-of-band edit cannot be denied, and clock-monotone so an entry cannot
be backdated into a gap. There is no update, amend or delete method anywhere in
this package. ``tests/mirofish/test_append_only.py`` proves the refusals; the
last test in it walks every public method of every public class looking for a
mutating verb, so adding one is a test failure rather than a code review someone
might wave through.

Scope and boundaries:

* **Economic/financial contracts only.** SPEC §4 excludes sports from D3, so
  :class:`~mirofish.contracts.Category` has no sports member and
  :class:`~mirofish.contracts.ContractRef` checks the series against the
  recorder's own ``config/d3_universe.yaml`` allowlist.
* **Reads the archive; never polls.** ``cornucopia/kalshi/`` records the books;
  :mod:`mirofish.seam` reads what it wrote, point-in-time on ``known_ts``.
* **Fake clients only.** :mod:`mirofish.llm` ships the protocol and
  deterministic stand-ins. There is no network code, no endpoint config and no
  key handling in this package.
* **Zero capital.** Nothing here reaches orders, allocations or risk config.
  A scorecard is a measurement; graduation is the gauntlet's decision.
"""
from mirofish.contracts import (
    BaseRate,
    Category,
    ContractRef,
    Forecast,
    MarketQuote,
    Outcome,
    economic_universe,
    series_of,
)
from mirofish.errors import (
    AlreadyResolved,
    ClockRegression,
    ForecastAfterResolution,
    ForecastUnparseable,
    IncompleteRegistration,
    MiroFishRejected,
    NonEconomicContract,
    RecordTampered,
    RoundBudgetExhausted,
    UnusableMarketQuote,
)
from mirofish.llm import (
    MAX_ROUNDS,
    MiroFishClient,
    ParsedForecast,
    RaisingMiroFishClient,
    ScriptedMiroFishClient,
    build_prompt,
    parse_forecast,
)
from mirofish.record import (
    Entry,
    ForecastRecord,
    RecordedForecast,
    RecordedResolution,
    read_entries,
)
from mirofish.report import (
    Scorecard,
    ScoredForecast,
    ScoringPolicy,
    Verdict,
    score_record,
)
from mirofish.runner import MiroFishRun, RunOutcome
from mirofish.scoring import (
    MIN_EVENTS_FOR_INFERENCE,
    Calibration,
    PairedComparison,
    brier_score,
    calibration,
    log_loss,
    paired_comparison,
    skill_score,
)
from mirofish.seam import DEFAULT_MAX_STALENESS, load_recorded_book, quote_at

__all__ = [
    "MAX_ROUNDS",
    "MIN_EVENTS_FOR_INFERENCE",
    "DEFAULT_MAX_STALENESS",
    "AlreadyResolved",
    "BaseRate",
    "Calibration",
    "Category",
    "ClockRegression",
    "ContractRef",
    "Entry",
    "Forecast",
    "ForecastAfterResolution",
    "ForecastRecord",
    "ForecastUnparseable",
    "IncompleteRegistration",
    "MarketQuote",
    "MiroFishClient",
    "MiroFishRejected",
    "MiroFishRun",
    "NonEconomicContract",
    "Outcome",
    "PairedComparison",
    "ParsedForecast",
    "RaisingMiroFishClient",
    "RecordTampered",
    "RecordedForecast",
    "RecordedResolution",
    "RoundBudgetExhausted",
    "RunOutcome",
    "Scorecard",
    "ScoredForecast",
    "ScoringPolicy",
    "ScriptedMiroFishClient",
    "UnusableMarketQuote",
    "Verdict",
    "brier_score",
    "build_prompt",
    "calibration",
    "economic_universe",
    "load_recorded_book",
    "log_loss",
    "paired_comparison",
    "parse_forecast",
    "quote_at",
    "read_entries",
    "score_record",
    "series_of",
    "skill_score",
]
