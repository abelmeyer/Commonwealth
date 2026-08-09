"""One forecasting run: quote the market, ask the model, pre-register the answer.

This is the only place the pieces meet, and the order they meet in is the
whole design:

1. **Refuse a resolved event first.** Before a single token is spent, the
   record is asked whether this contract has already settled. A forecast made
   after the fact is refused at the cheapest possible point, and the run never
   happens.
2. **Read the market benchmark from the recorded book**, as of the record's own
   clock. If the archive cannot produce an honest two-sided quote, the run
   stops here and nothing is registered — a forecast we cannot benchmark is a
   forecast we cannot judge, so the honest outcome is not to have made it.
3. **Ask the model**, with the market price deliberately absent from the
   prompt.
4. **Register**, taking the timestamp from the record and the benchmark from
   step 2. The model's contribution is a probability and a rationale, and the
   parser is the reason it cannot be anything else.

If any step fails, the run raises and the record is untouched. There is no
partial success: this module never writes a placeholder, never registers a
default probability, and never falls back to a stale quote.

**No capital, no orders, no allocations** (CLAUDE.md). This package imports
nothing from the execution, risk or allocation path, and a
:class:`~mirofish.report.Scorecard` is a measurement, not an authorisation —
MiroFish graduates like any tribute, through the gauntlet, or not at all.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Callable, Optional, Sequence, Tuple

import pandas as pd

from mirofish.contracts import BaseRate, ContractRef, Forecast, MarketQuote
from mirofish.errors import ForecastUnparseable, MiroFishRejected, RoundBudgetExhausted
from mirofish.llm import MAX_ROUNDS, MiroFishClient, build_prompt, parse_forecast
from mirofish.record import ForecastRecord, RecordedForecast
from mirofish.seam import DEFAULT_MAX_STALENESS, quote_at

#: Rounds spent before giving up by default. SPEC §10's 40 is the CEILING, not
#: the target: a model that cannot answer in three attempts is not going to
#: produce a forecast worth recording on the thirtieth, and every extra round
#: is metered spend against the Ledger.
DEFAULT_MAX_ROUNDS = 3

#: A trial registrar is any callable returning an MLflow run id for this
#: submission (RULES §2 — mentor submissions are trial-counted). It is injected
#: rather than imported so this package never depends on MLflow being up.
TrialRegistrar = Callable[[ContractRef, float], str]


@dataclass(frozen=True)
class RunOutcome:
    """What one completed run produced, including what it had to throw away."""

    forecast: RecordedForecast
    quote: MarketQuote
    rounds_used: int
    ignored_model_fields: Tuple[str, ...]
    rejected_responses: Tuple[str, ...]


class MiroFishRun:
    """A bounded forecasting run against a record, a book and a model client."""

    def __init__(
        self,
        record: ForecastRecord,
        client: MiroFishClient,
        book: pd.DataFrame,
        trial_registrar: Optional[TrialRegistrar] = None,
        max_rounds: int = DEFAULT_MAX_ROUNDS,
        max_staleness: Optional[timedelta] = DEFAULT_MAX_STALENESS,
    ) -> None:
        if not 1 <= max_rounds <= MAX_ROUNDS:
            raise ValueError(
                f"max_rounds must be between 1 and the SPEC §10 ceiling of {MAX_ROUNDS}, "
                f"got {max_rounds}"
            )
        self.record = record
        self.client = client
        self.book = book
        self.trial_registrar = trial_registrar
        self.max_rounds = max_rounds
        self.max_staleness = max_staleness

    def forecast(
        self,
        contract: ContractRef,
        base_rate: BaseRate,
        resolution_criteria: str = "",
        context: Sequence[str] = (),
        model_id: str = "",
    ) -> RunOutcome:
        """Run once and pre-register the result. Raises rather than half-succeeding."""
        if not isinstance(base_rate, BaseRate):
            raise TypeError(
                "base_rate must be a mirofish.BaseRate — a bare float has no provenance "
                "and could be chosen after the outcome is known"
            )

        settled = self.record.resolution_for(contract.event_ticker)
        if settled is not None:
            raise MiroFishRejected(
                f"{contract.event_ticker}: already resolved at {settled.resolved_at}; "
                "no run is started for a settled contract"
            )

        asof = self.record.now()
        quote = quote_at(
            self.book,
            contract.event_ticker,
            asof,
            max_staleness=self.max_staleness,
        )

        prompt = build_prompt(
            question=contract.question,
            resolution_criteria=resolution_criteria,
            context=context,
        )

        parsed = None
        rejected: list = []
        rounds = 0
        for rounds in range(1, self.max_rounds + 1):
            try:
                response = self.client.complete(prompt)
            except Exception as exc:  # an endpoint outage is a failed round, not a forecast
                rejected.append(f"client raised: {exc}")
                continue
            try:
                parsed = parse_forecast(response)
                break
            except ForecastUnparseable as exc:
                rejected.append(str(exc))

        if parsed is None:
            raise RoundBudgetExhausted(self.max_rounds)

        trial_run_id = None
        if self.trial_registrar is not None:
            # Deliberately un-caught: a mentor submission that could not be
            # trial-counted must not be registered. RULES §2 — the denominator
            # is infrastructure, not an honour system.
            trial_run_id = self.trial_registrar(contract, parsed.probability)

        recorded = self.record.register(
            contract,
            Forecast(
                probability=parsed.probability,
                rationale=parsed.rationale,
                forecaster="mirofish",
                model_id=model_id,
            ),
            market=quote,
            base_rate=base_rate,
            trial_run_id=trial_run_id,
        )
        return RunOutcome(
            forecast=recorded,
            quote=quote,
            rounds_used=rounds,
            ignored_model_fields=parsed.ignored_fields,
            rejected_responses=tuple(rejected),
        )
