"""The scorecard, with beating nothing as the default answer.

Two things are under test. The first is arithmetic: the right forecasts are
scored against the right benchmarks. The second is temperament — that the
report reaches ``BEATS_NEITHER`` unless the record genuinely forces otherwise,
distinguishes "no evidence" from "evidence of nothing", and accounts for every
forecast it declined to score. A scorecard that quietly drops the awkward ones
is the artifact this whole package exists to make impossible, so the accounting
identity is asserted directly.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from mirofish import (
    BaseRate,
    Category,
    ContractRef,
    Forecast,
    ForecastRecord,
    MarketQuote,
    Outcome,
    ScoringPolicy,
    Verdict,
    score_record,
)
from mirofish.record import iso
from mirofish.report import (
    EXCLUSION_LATE,
    EXCLUSION_SUPERSEDED,
    EXCLUSION_UNRESOLVED,
    EXCLUSION_VOID,
    _EXCLUSION_REASONS,
)
from mirofish.scoring import MIN_EVENTS_FOR_INFERENCE
from tests.mirofish.fixtures import T0, StepClock

QUOTE_TS = iso(T0 - timedelta(hours=1))
SETTLEMENT = T0 + timedelta(days=30)


def quote(mid: float) -> MarketQuote:
    """A 2c-wide book centred on ``mid``, as recorded cents."""
    centre = int(round(mid * 100))
    return MarketQuote(
        yes_bid_cents=max(1, centre - 1),
        yes_ask_cents=min(99, centre + 1),
        quote_known_ts=QUOTE_TS,
    )


def base(p: float) -> BaseRate:
    return BaseRate(probability=p, source="FRED", method="10y frequency")


def ticker(index: int) -> str:
    return "KXCPIYOY-26AUG-T%03d" % index


def contract_for(index: int) -> ContractRef:
    return ContractRef(
        ticker(index), "Will CPI YoY print above threshold %d?" % index, Category.INFLATION
    )


def build_record(
    tmp_path,
    rows,
    resolve=True,
    trial_run_id="run-1",
):
    """``rows`` is a list of ``(forecast_p, market_mid, base_p, outcome)`` tuples.

    One event per row, resolved after every registration so nothing is late.
    """
    record = ForecastRecord(tmp_path / "forecasts.jsonl", clock=StepClock())
    for index, (p, market_mid, base_p, outcome) in enumerate(rows):
        record.register(
            contract_for(index),
            Forecast(probability=p, rationale="because", model_id="fake-1"),
            market=quote(market_mid),
            base_rate=base(base_p),
            trial_run_id=trial_run_id,
        )
    if resolve:
        for index, row in enumerate(rows):
            record.resolve(ticker(index), row[3], resolved_at=SETTLEMENT)
    return record


def alternating(n, forecast_p, market_mid, base_p):
    """``n`` events, half YES half NO, with the forecaster and market both
    leaning the right way by the given confidences."""
    rows = []
    for i in range(n):
        outcome = Outcome.YES if i % 2 == 0 else Outcome.NO
        if outcome is Outcome.YES:
            rows.append((forecast_p, market_mid, base_p, outcome))
        else:
            rows.append((1 - forecast_p, 1 - market_mid, base_p, outcome))
    return rows


# --- the null is the default ----------------------------------------------------


def test_an_empty_record_reports_the_null_and_says_it_is_underpowered(tmp_path):
    card = score_record(ForecastRecord(tmp_path / "f.jsonl", clock=StepClock()))
    assert card.verdict is Verdict.BEATS_NEITHER
    assert card.null_hypothesis_retained
    assert card.underpowered
    assert card.n_scored == 0
    assert "null hypothesis stands" in card.to_markdown()


def test_a_forecaster_that_restates_the_market_does_not_beat_the_market(tmp_path):
    """Even with plenty of events and a perfectly respectable Brier score.

    It does beat the 0.5 base rate, and that is the correct reading: copying a
    well-informed market is genuinely better than knowing nothing, and
    genuinely worth nothing on top of the price.
    """
    n = MIN_EVENTS_FOR_INFERENCE + 30
    rows = alternating(n, forecast_p=0.8, market_mid=0.8, base_p=0.5)
    card = score_record(build_record(tmp_path, rows))

    assert card.n_scored == n
    assert not card.underpowered
    assert card.brier_vs_market.mean_advantage == pytest.approx(0.0, abs=1e-9)
    assert not card.beats_market
    assert card.verdict is Verdict.BEATS_BASE_RATE_ONLY


def test_a_real_edge_on_too_few_events_still_reports_the_null(tmp_path):
    """Under-powered is reported alongside the null, never instead of it —
    absence of evidence and evidence of absence are different sentences."""
    rows = alternating(6, forecast_p=0.97, market_mid=0.6, base_p=0.5)
    card = score_record(build_record(tmp_path, rows))

    assert card.brier_vs_market.mean_advantage > 0
    assert card.underpowered
    assert card.verdict is Verdict.BEATS_NEITHER
    assert "Under-powered" in card.to_markdown()


def test_the_expected_outcome_beating_the_base_rate_but_not_the_market(tmp_path):
    """Knows something about the world; nothing the market has not priced."""
    n = MIN_EVENTS_FOR_INFERENCE + 30
    rows = alternating(n, forecast_p=0.7, market_mid=0.9, base_p=0.5)
    card = score_record(build_record(tmp_path, rows))

    assert card.beats_base_rate
    assert not card.beats_market
    assert card.verdict is Verdict.BEATS_BASE_RATE_ONLY
    assert not card.null_hypothesis_retained


def test_a_genuinely_better_forecaster_beats_both(tmp_path):
    n = MIN_EVENTS_FOR_INFERENCE + 30
    rows = alternating(n, forecast_p=0.95, market_mid=0.7, base_p=0.5)
    card = score_record(build_record(tmp_path, rows))

    assert card.verdict is Verdict.BEATS_BOTH
    assert card.brier_vs_market.ci_low > 0
    assert card.logloss_vs_market.ci_low > 0


def test_both_scoring_rules_must_agree_before_a_benchmark_counts_as_beaten(tmp_path):
    """A Brier edge that log loss contradicts lives in how confidence was
    distributed, not in knowing more — not a result to trade."""
    n = MIN_EVENTS_FOR_INFERENCE + 30
    rows = alternating(n, forecast_p=0.95, market_mid=0.7, base_p=0.5)
    card = score_record(build_record(tmp_path, rows))
    assert card.beats_market == (
        card.brier_vs_market.beats_benchmark and card.logloss_vs_market.beats_benchmark
    )


# --- what is scored, and what is not ---------------------------------------------


def test_every_registered_forecast_is_either_scored_or_accounted_for(tmp_path):
    """The identity that stops a scorecard flattering itself by omission."""
    record = ForecastRecord(tmp_path / "f.jsonl", clock=StepClock())

    # 0: scored. 1: unresolved. 2: void. 3+4: same event, so one is superseded.
    for index, p in enumerate((0.6, 0.6, 0.6, 0.6)):
        record.register(contract_for(index), Forecast(probability=p, rationale="x"),
                        market=quote(0.5), base_rate=base(0.5), trial_run_id="r")
    record.register(contract_for(3), Forecast(probability=0.7, rationale="revised"),
                    market=quote(0.5), base_rate=base(0.5), trial_run_id="r")

    record.resolve(ticker(0), Outcome.YES, resolved_at=SETTLEMENT)
    record.resolve(ticker(2), Outcome.VOID, resolved_at=SETTLEMENT)
    record.resolve(ticker(3), Outcome.NO, resolved_at=SETTLEMENT)

    card = score_record(record)
    accounting = card.accounting
    assert accounting["registered"] == 5
    assert accounting[EXCLUSION_UNRESOLVED] == 1
    assert accounting[EXCLUSION_VOID] == 1
    assert accounting[EXCLUSION_SUPERSEDED] == 1
    assert card.n_scored == 2
    assert card.n_scored + sum(accounting[r] for r in _EXCLUSION_REASONS) == accounting["registered"]


def test_a_voided_contract_is_excluded_rather_than_scored_as_no(tmp_path):
    """Scoring VOID as NO silently rewards every forecast that said no."""
    record = build_record(tmp_path, [(0.05, 0.5, 0.5, Outcome.VOID)])
    card = score_record(record)
    assert card.n_scored == 0
    assert card.accounting[EXCLUSION_VOID] == 1


def test_a_late_forecast_is_excluded_and_reported(tmp_path):
    """It stays in the record forever; it never reaches the scorecard."""
    clock = StepClock()
    record = ForecastRecord(tmp_path / "f.jsonl", clock=clock)
    record.register(contract_for(0), Forecast(probability=0.99, rationale="after the fact"),
                    market=quote(0.5), base_rate=base(0.5), trial_run_id="r")
    record.resolve(ticker(0), Outcome.YES, resolved_at=T0 - timedelta(days=1))

    card = score_record(record)
    assert card.n_scored == 0
    assert card.accounting[EXCLUSION_LATE] == 1
    assert "permanently disqualified" in card.to_markdown()
    assert record.forecasts(), "the forecast is disqualified, not deleted"


def test_an_unresolved_forecast_is_not_scored_early(tmp_path):
    record = build_record(tmp_path, [(0.6, 0.5, 0.5, Outcome.YES)], resolve=False)
    card = score_record(record)
    assert card.n_scored == 0
    assert card.accounting[EXCLUSION_UNRESOLVED] == 1


# --- policy ------------------------------------------------------------------------


def revised_record(tmp_path):
    """One event forecast twice: 0.5 first, then 0.9 as the answer got clearer."""
    record = ForecastRecord(tmp_path / "f.jsonl", clock=StepClock())
    record.register(contract_for(0), Forecast(probability=0.5, rationale="early"),
                    market=quote(0.5), base_rate=base(0.5), trial_run_id="r")
    record.register(contract_for(0), Forecast(probability=0.9, rationale="later"),
                    market=quote(0.5), base_rate=base(0.5), trial_run_id="r")
    record.resolve(ticker(0), Outcome.YES, resolved_at=SETTLEMENT)
    return record


def test_the_default_policy_scores_the_first_registration(tmp_path):
    """The strict reading of pre-registration: a forecaster cannot improve its
    score by forecasting the same event again as the answer firms up."""
    card = score_record(revised_record(tmp_path))
    assert card.policy is ScoringPolicy.FIRST
    assert card.n_scored == 1
    assert card.scored[0].probability == 0.5
    assert card.accounting[EXCLUSION_SUPERSEDED] == 1


def test_the_latest_policy_is_available_but_never_the_default(tmp_path):
    card = score_record(revised_record(tmp_path), policy=ScoringPolicy.LATEST)
    assert card.scored[0].probability == 0.9


def test_the_all_policy_scores_every_registration(tmp_path):
    card = score_record(revised_record(tmp_path), policy=ScoringPolicy.ALL)
    assert sorted(s.probability for s in card.scored) == [0.5, 0.9]
    assert card.accounting[EXCLUSION_SUPERSEDED] == 0
    assert card.n_events == 1, "two forecasts on one event are still one event"


# --- the numbers on a single scored forecast ------------------------------------


def test_one_forecast_is_scored_against_both_benchmarks(tmp_path):
    record = build_record(tmp_path, [(0.7, 0.4, 0.2, Outcome.YES)])
    scored = score_record(record).scored[0]

    assert scored.outcome == 1
    assert scored.probability == 0.7
    assert scored.market_probability == pytest.approx(0.4)
    assert scored.base_rate_probability == pytest.approx(0.2)
    assert scored.brier_forecast == pytest.approx(0.09)
    assert scored.brier_market == pytest.approx(0.36)
    assert scored.brier_base_rate == pytest.approx(0.64)


def test_a_forecast_without_a_trial_id_is_counted_and_flagged(tmp_path):
    """RULES §2: an unregistered mentor submission is missing from the
    multiple-testing denominator."""
    record = build_record(tmp_path, [(0.6, 0.5, 0.5, Outcome.YES)], trial_run_id=None)
    card = score_record(record)
    assert card.n_untrialled == 1
    assert "no MLflow trial id" in card.to_markdown()


def test_clipped_forecasts_are_counted(tmp_path):
    record = build_record(tmp_path, [(1.0, 0.5, 0.5, Outcome.YES)])
    card = score_record(record)
    assert card.n_clipped == 1
    assert "effective certainty" in card.to_markdown()


# --- shape ------------------------------------------------------------------------


def test_the_scorecard_serialises_and_renders(tmp_path):
    rows = alternating(MIN_EVENTS_FOR_INFERENCE + 2, 0.8, 0.7, 0.5)
    card = score_record(build_record(tmp_path, rows))

    payload = card.to_dict()
    assert payload["verdict"] == card.verdict.value
    assert payload["accounting"]["registered"] == len(rows)
    assert len(payload["forecasts"]) == card.n_scored

    markdown = card.to_markdown()
    assert "MiroFish D3 forecast scorecard" in markdown
    assert "Calibration" in markdown
    assert "What was not scored" in markdown


def test_scoring_never_writes_to_the_record(tmp_path):
    """A scorer that could edit its inputs would be the hole in everything the
    record protects."""
    path = tmp_path / "forecasts.jsonl"
    record = ForecastRecord(path, clock=StepClock())
    record.register(contract_for(0), Forecast(probability=0.6, rationale="x"),
                    market=quote(0.5), base_rate=base(0.5), trial_run_id="r")
    record.resolve(ticker(0), Outcome.YES, resolved_at=SETTLEMENT)

    before = path.read_bytes()
    score_record(record)
    score_record(record, policy=ScoringPolicy.ALL)
    assert path.read_bytes() == before
