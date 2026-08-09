"""One run end to end: quote, ask, pre-register — or fail and write nothing.

The runner is where the pieces meet, so the tests here are mostly about the
seams between them: that the record's clock and the recorded book are the only
sources of a registration's timestamp and benchmark, that a failure at any step
leaves the record byte-identical, and that a settled contract costs zero tokens
because it is refused before the model is called.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from mirofish import (
    BaseRate,
    Category,
    ContractRef,
    ForecastAfterResolution,
    ForecastRecord,
    MiroFishRejected,
    MiroFishRun,
    Outcome,
    RaisingMiroFishClient,
    RoundBudgetExhausted,
    ScriptedMiroFishClient,
    UnusableMarketQuote,
)
from mirofish.llm import MAX_ROUNDS
from tests.mirofish.fixtures import (
    CPI_TICKER,
    FED_TICKER,
    T0,
    FrozenClock,
    base_rate,
    contract,
    response,
    simple_book,
)


def make_run(tmp_path, client, book=None, clock=None, **kwargs):
    record = ForecastRecord(tmp_path / "forecasts.jsonl", clock=clock or FrozenClock())
    run = MiroFishRun(record, client, book if book is not None else simple_book(), **kwargs)
    return record, run


def test_a_run_registers_the_forecast_with_the_recorded_market_price(tmp_path):
    client = ScriptedMiroFishClient([response(0.62)])
    record, run = make_run(tmp_path, client)

    outcome = run.forecast(contract(), base_rate(0.4), model_id="fake-1")

    assert outcome.rounds_used == 1
    assert outcome.forecast.probability == 0.62
    assert outcome.forecast.market.yes_bid_cents == 40
    assert outcome.forecast.market.yes_ask_cents == 42
    assert outcome.forecast.base_rate.probability == 0.4
    assert outcome.forecast.registered_at.startswith("2026-08-09T12:00:00")
    assert len(record) == 1
    assert client.prompts and "CPI" in client.prompts[0]


def test_the_timestamp_and_benchmarks_do_not_come_from_the_model(tmp_path):
    """The model tries to set all three; the record takes none of them."""
    client = ScriptedMiroFishClient([
        '{"probability": 0.62, "rationale": "r", "registered_at": "2020-01-01T00:00:00+00:00",'
        ' "market_price": 0.99, "base_rate": 0.99, "outcome": "yes"}'
    ])
    record, run = make_run(tmp_path, client)

    outcome = run.forecast(contract(), base_rate(0.4))

    assert outcome.forecast.registered_at.startswith("2026-08-09")
    assert outcome.forecast.market.mid_probability == pytest.approx(0.41)
    assert outcome.forecast.base_rate.probability == 0.4
    assert set(outcome.ignored_model_fields) == {
        "registered_at", "market_price", "base_rate", "outcome"
    }
    assert record.resolution_for(CPI_TICKER) is None, "a model cannot resolve an event"


def test_a_settled_contract_is_refused_before_a_single_token_is_spent(tmp_path):
    clock = FrozenClock()
    client = ScriptedMiroFishClient([response(0.99)])
    record, run = make_run(tmp_path, client, clock=clock)
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 - timedelta(hours=1))

    with pytest.raises(MiroFishRejected):
        run.forecast(contract(), base_rate(0.4))

    assert client.prompts == [], "the model was never called"
    assert record.forecasts() == ()


def test_the_record_still_refuses_even_if_the_runner_check_were_bypassed(tmp_path):
    """Defence in depth: the runner's early check is an optimisation, and the
    record's refusal is the invariant."""
    clock = FrozenClock()
    record = ForecastRecord(tmp_path / "forecasts.jsonl", clock=clock)
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 - timedelta(hours=1))

    from mirofish import Forecast
    from mirofish.seam import quote_at

    with pytest.raises(ForecastAfterResolution):
        record.register(
            contract(),
            Forecast(probability=0.99, rationale="late"),
            market=quote_at(simple_book(), CPI_TICKER, record.now()),
            base_rate=base_rate(),
        )


def test_no_usable_book_means_no_forecast(tmp_path):
    """A forecast we cannot benchmark is a forecast we cannot judge, so the
    honest outcome is not to have made it."""
    client = ScriptedMiroFishClient([response(0.62)])
    record, run = make_run(tmp_path, client, book=simple_book(ticker=FED_TICKER))

    with pytest.raises(UnusableMarketQuote):
        run.forecast(contract(), base_rate(0.4))

    assert len(record) == 0
    assert client.prompts == [], "the quote is read before the model is called"


def test_a_stale_book_means_no_forecast(tmp_path):
    client = ScriptedMiroFishClient([response(0.62)])
    record, run = make_run(
        tmp_path, client,
        book=simple_book(known_ts=T0 - timedelta(hours=6)),
    )
    with pytest.raises(UnusableMarketQuote):
        run.forecast(contract(), base_rate(0.4))
    assert len(record) == 0


def test_an_endpoint_outage_registers_nothing(tmp_path):
    client = RaisingMiroFishClient()
    record, run = make_run(tmp_path, client, max_rounds=3)

    with pytest.raises(RoundBudgetExhausted):
        run.forecast(contract(), base_rate(0.4))

    assert len(client.prompts) == 3, "every round was attempted"
    assert len(record) == 0


def test_unusable_output_every_round_registers_nothing(tmp_path):
    client = ScriptedMiroFishClient(["I can't help with that.", "still no", "nope"])
    record, run = make_run(tmp_path, client, max_rounds=3)

    with pytest.raises(RoundBudgetExhausted):
        run.forecast(contract(), base_rate(0.4))
    assert len(record) == 0


def test_a_bad_round_is_retried_within_the_budget_and_reported(tmp_path):
    client = ScriptedMiroFishClient(["not json at all", response(0.55)])
    record, run = make_run(tmp_path, client, max_rounds=3)

    outcome = run.forecast(contract(), base_rate(0.4))

    assert outcome.rounds_used == 2
    assert outcome.forecast.probability == 0.55
    assert len(outcome.rejected_responses) == 1
    assert len(record) == 1


def test_the_round_budget_cannot_exceed_the_spec_ceiling(tmp_path):
    with pytest.raises(ValueError):
        make_run(tmp_path, ScriptedMiroFishClient(), max_rounds=MAX_ROUNDS + 1)
    with pytest.raises(ValueError):
        make_run(tmp_path, ScriptedMiroFishClient(), max_rounds=0)


def test_a_trial_id_is_recorded_when_a_registrar_is_wired(tmp_path):
    seen = []

    def registrar(contract_ref, probability):
        seen.append((contract_ref.event_ticker, probability))
        return "mlflow-run-123"

    client = ScriptedMiroFishClient([response(0.62)])
    _, run = make_run(tmp_path, client, trial_registrar=registrar)

    outcome = run.forecast(contract(), base_rate(0.4))
    assert outcome.forecast.trial_run_id == "mlflow-run-123"
    assert seen == [(CPI_TICKER, 0.62)]


def test_a_submission_that_cannot_be_trial_counted_is_not_registered(tmp_path):
    """RULES §2: the multiple-testing denominator is infrastructure, not an
    honour system. A forecast missing from it is a forecast that never happened."""

    def registrar(contract_ref, probability):
        raise RuntimeError("MLflow is down")

    client = ScriptedMiroFishClient([response(0.62)])
    record, run = make_run(tmp_path, client, trial_registrar=registrar)

    with pytest.raises(RuntimeError):
        run.forecast(contract(), base_rate(0.4))
    assert len(record) == 0


def test_without_a_registrar_the_gap_is_recorded_rather_than_hidden(tmp_path):
    client = ScriptedMiroFishClient([response(0.62)])
    record, run = make_run(tmp_path, client)
    outcome = run.forecast(contract(), base_rate(0.4))
    assert outcome.forecast.trial_run_id is None


def test_a_bare_float_base_rate_is_refused(tmp_path):
    """A base rate without provenance can be chosen after the outcome is known."""
    _, run = make_run(tmp_path, ScriptedMiroFishClient([response(0.62)]))
    with pytest.raises(TypeError):
        run.forecast(contract(), 0.4)  # type: ignore[arg-type]


def test_a_full_cycle_scores_against_both_benchmarks(tmp_path):
    """Register, settle, score — the whole loop on one contract."""
    from mirofish import score_record

    clock = FrozenClock()
    client = ScriptedMiroFishClient([response(0.7)])
    record, run = make_run(tmp_path, client, clock=clock)

    run.forecast(contract(), base_rate(0.2))
    clock.advance(timedelta(days=30))
    record.resolve(CPI_TICKER, Outcome.YES, resolved_at=T0 + timedelta(days=29))

    card = score_record(record)
    scored = card.scored[0]
    assert scored.brier_forecast == pytest.approx(0.09)
    assert scored.brier_market == pytest.approx((1 - 0.41) ** 2)
    assert scored.brier_base_rate == pytest.approx(0.64)
    # One event is never enough to conclude anything.
    assert card.underpowered
    assert card.verdict.value == "beats_neither"


def test_a_second_contract_in_the_same_run_uses_its_own_book(tmp_path):
    import pandas as pd

    from tests.mirofish.fixtures import book_frame, snapshot_rows

    rows = snapshot_rows(CPI_TICKER, T0, yes_levels=((40, 10),), no_levels=((58, 10),))
    rows += snapshot_rows(FED_TICKER, T0, yes_levels=((70, 10),), no_levels=((28, 10),))
    book = book_frame(rows)

    client = ScriptedMiroFishClient([response(0.6), response(0.8)])
    record, run = make_run(tmp_path, client, book=book)

    first = run.forecast(contract(), base_rate(0.4))
    second = run.forecast(
        ContractRef(FED_TICKER, "Will the Fed hold at 4.50%?", Category.RATES),
        BaseRate(0.5, source="CME FedWatch", method="historical hold frequency"),
    )
    assert first.quote.mid_probability == pytest.approx(0.41)
    assert second.quote.mid_probability == pytest.approx(0.71)
    assert len(record) == 2
    assert isinstance(book, pd.DataFrame)
