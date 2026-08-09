"""The scorecard: what the record says, with beating nothing as the default answer.

The null hypothesis is :attr:`Verdict.BEATS_NEITHER` — MiroFish has no skill
over the market price and none over the base rate. Everything in this module is
arranged so that the null is what comes out unless the record forces otherwise,
because the failure mode of a forecasting programme is not producing a wrong
number, it is producing a flattering one:

* the verdict starts at ``BEATS_NEITHER`` and is only raised by evidence;
* beating a benchmark requires the advantage to be positive on **both** proper
  scoring rules, with a bootstrap interval clear of zero, on at least
  :data:`~mirofish.scoring.MIN_EVENTS_FOR_INFERENCE` distinct events;
* the default scoring policy is :attr:`ScoringPolicy.FIRST` — the first
  forecast registered for an event is the one that counts. Revisions stay in
  the record and appear in the report, but a forecaster cannot improve its
  score by forecasting an event again as the answer gets clearer;
* every forecast the scorecard did *not* score is counted, by reason. A
  scorecard that quietly drops the awkward ones is the exact artifact this
  package exists to make impossible, so :attr:`Scorecard.accounting` has to sum
  back to the number of forecasts in the record, and a test asserts it does.

**"Beats the base rate but not the market" is the expected outcome**, and it is
a real result worth publishing: it means the model knows something about the
world and nothing the market has not already priced. Only the market column
implies tradeable edge, and even that is before fees — nothing here nets a
spread, and no verdict in this module authorises a position. Graduation to
capital is the gauntlet's decision (SPEC §8), not this scorecard's.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Sequence, Tuple

from mirofish.contracts import Outcome
from mirofish.record import ForecastRecord, RecordedForecast, RecordedResolution
from mirofish.scoring import (
    MIN_EVENTS_FOR_INFERENCE,
    Calibration,
    PairedComparison,
    brier_score,
    calibration,
    log_loss,
    paired_comparison,
    was_clipped,
)


class ScoringPolicy(str, Enum):
    """Which registration counts when an event was forecast more than once."""

    FIRST = "first"    # the pre-registered one; the default, and the strict reading
    LATEST = "latest"  # the last one before resolution; reported, never the default
    ALL = "all"        # every registration scored separately


class Verdict(str, Enum):
    """The four possible readings. ``BEATS_NEITHER`` is the null."""

    BEATS_NEITHER = "beats_neither"
    BEATS_BASE_RATE_ONLY = "beats_base_rate_only"
    BEATS_MARKET_ONLY = "beats_market_only"
    BEATS_BOTH = "beats_both"


#: Why a registered forecast was not scored. Every forecast lands in exactly
#: one of these or in the scored set.
EXCLUSION_UNRESOLVED = "unresolved"
EXCLUSION_VOID = "void_contract"
EXCLUSION_LATE = "late_registration"
EXCLUSION_SUPERSEDED = "not_selected_by_policy"

_EXCLUSION_REASONS = (
    EXCLUSION_UNRESOLVED, EXCLUSION_VOID, EXCLUSION_LATE, EXCLUSION_SUPERSEDED,
)


@dataclass(frozen=True)
class ScoredForecast:
    """One resolved forecast scored against both benchmarks."""

    forecast_id: str
    event_ticker: str
    question: str
    registered_at: str
    outcome: int
    probability: float
    market_probability: float
    base_rate_probability: float
    brier_forecast: float
    brier_market: float
    brier_base_rate: float
    logloss_forecast: float
    logloss_market: float
    logloss_base_rate: float
    clipped: bool
    trial_run_id: Optional[str]

    def to_dict(self) -> Dict[str, object]:
        return {
            "forecast_id": self.forecast_id,
            "event_ticker": self.event_ticker,
            "registered_at": self.registered_at,
            "outcome": self.outcome,
            "probability": self.probability,
            "market_probability": self.market_probability,
            "base_rate_probability": self.base_rate_probability,
            "brier": {
                "forecast": self.brier_forecast,
                "market": self.brier_market,
                "base_rate": self.brier_base_rate,
            },
            "log_loss": {
                "forecast": self.logloss_forecast,
                "market": self.logloss_market,
                "base_rate": self.logloss_base_rate,
            },
            "clipped": self.clipped,
            "trial_run_id": self.trial_run_id,
        }


@dataclass(frozen=True)
class Scorecard:
    """The whole reportable answer, including the answer "nothing yet"."""

    policy: ScoringPolicy
    scored: Tuple[ScoredForecast, ...]
    accounting: Dict[str, int]
    brier_vs_market: PairedComparison
    brier_vs_base_rate: PairedComparison
    logloss_vs_market: PairedComparison
    logloss_vs_base_rate: PairedComparison
    calibration: Calibration
    n_clipped: int
    n_untrialled: int

    # --- the reading ----------------------------------------------------------

    @property
    def n_scored(self) -> int:
        return len(self.scored)

    @property
    def n_events(self) -> int:
        return len({s.event_ticker for s in self.scored})

    @property
    def underpowered(self) -> bool:
        """True when the record is too small for any comparison to conclude.

        Reported separately from the verdict on purpose. "We have no evidence
        of skill" and "we have evidence of no skill" are both
        ``BEATS_NEITHER``, and conflating them is how a young record gets
        talked about as a failed one — or a failed one as a young one.
        """
        return self.n_events < MIN_EVENTS_FOR_INFERENCE

    @property
    def beats_market(self) -> bool:
        """Both scoring rules must agree. Brier and log loss disagreeing means
        the advantage lives entirely in how confidence was distributed, which is
        not a result to trade."""
        return self.brier_vs_market.beats_benchmark and self.logloss_vs_market.beats_benchmark

    @property
    def beats_base_rate(self) -> bool:
        return (
            self.brier_vs_base_rate.beats_benchmark
            and self.logloss_vs_base_rate.beats_benchmark
        )

    @property
    def verdict(self) -> Verdict:
        if self.beats_market and self.beats_base_rate:
            return Verdict.BEATS_BOTH
        if self.beats_market:
            return Verdict.BEATS_MARKET_ONLY
        if self.beats_base_rate:
            return Verdict.BEATS_BASE_RATE_ONLY
        return Verdict.BEATS_NEITHER

    @property
    def null_hypothesis_retained(self) -> bool:
        """The plain-language question: did the record fail to beat anything?"""
        return self.verdict is Verdict.BEATS_NEITHER

    # --- serialisation --------------------------------------------------------

    def to_dict(self) -> Dict[str, object]:
        return {
            "policy": self.policy.value,
            "verdict": self.verdict.value,
            "null_hypothesis_retained": self.null_hypothesis_retained,
            "underpowered": self.underpowered,
            "n_scored": self.n_scored,
            "n_events": self.n_events,
            "accounting": dict(self.accounting),
            "brier_vs_market": self.brier_vs_market.to_dict(),
            "brier_vs_base_rate": self.brier_vs_base_rate.to_dict(),
            "logloss_vs_market": self.logloss_vs_market.to_dict(),
            "logloss_vs_base_rate": self.logloss_vs_base_rate.to_dict(),
            "calibration": self.calibration.to_dict(),
            "n_clipped": self.n_clipped,
            "n_untrialled": self.n_untrialled,
            "forecasts": [s.to_dict() for s in self.scored],
        }

    def to_markdown(self) -> str:
        lines: List[str] = [
            "# MiroFish D3 forecast scorecard",
            "",
            f"**Verdict: {self.verdict.value}** "
            f"(policy: {self.policy.value}; {self.n_scored} forecast(s) scored across "
            f"{self.n_events} event(s))",
            "",
        ]
        if self.null_hypothesis_retained:
            lines += [
                "The null hypothesis stands: these forecasts do not beat the market price, "
                "and they do not beat the base rate.",
                "",
            ]
        if self.underpowered:
            lines += [
                f"> **Under-powered.** {self.n_events} distinct event(s) resolved; "
                f"{MIN_EVENTS_FOR_INFERENCE} is the floor for calling any comparison. "
                "This is an absence of evidence, not evidence of absence — no verdict "
                "above the null can be reached from this record yet.",
                "",
            ]

        lines += [
            "## Against the benchmarks",
            "",
            "Lower scores are better. *Advantage* is the mean per-forecast amount by which "
            "the benchmark's score exceeds MiroFish's, so positive means MiroFish did better. "
            "The interval is a seeded percentile bootstrap; a benchmark counts as beaten only "
            "when the interval clears zero on **both** rules.",
            "",
            "| Rule | Benchmark | MiroFish | Benchmark score | Advantage | 95% interval | Beaten? |",
            "|---|---|---|---|---|---|---|",
        ]
        for rule, comparison, label in (
            ("Brier", self.brier_vs_market, "market price"),
            ("Brier", self.brier_vs_base_rate, "base rate"),
            ("Log loss", self.logloss_vs_market, "market price"),
            ("Log loss", self.logloss_vs_base_rate, "base rate"),
        ):
            lines.append(
                f"| {rule} | {label} | {comparison.mean_forecast_score:.4f} | "
                f"{comparison.mean_benchmark_score:.4f} | {comparison.mean_advantage:+.4f} | "
                f"[{comparison.ci_low:+.4f}, {comparison.ci_high:+.4f}] | "
                f"{'yes' if comparison.beats_benchmark else 'no'} |"
            )

        lines += [
            "",
            "## Calibration",
            "",
            f"Expected calibration error: {self.calibration.expected_calibration_error:.4f} "
            "(mean absolute gap between stated probability and observed frequency). "
            "Calibration is not skill — a forecaster that always says the base rate is "
            "perfectly calibrated and adds nothing.",
            "",
        ]
        if self.calibration.bins:
            lines += [
                "| Bin | n | Mean forecast | Observed | Gap |",
                "|---|---|---|---|---|",
            ]
            for b in self.calibration.bins:
                lines.append(
                    f"| {b.lower:.1f}–{b.upper:.1f} | {b.n} | {b.mean_forecast:.3f} | "
                    f"{b.observed_frequency:.3f} | {b.gap:+.3f} |"
                )
        else:
            lines.append("No resolved forecasts to bin.")

        lines += [
            "",
            "## What was not scored",
            "",
            "| Reason | Count |",
            "|---|---|",
            f"| scored | {self.n_scored} |",
        ]
        for reason in _EXCLUSION_REASONS:
            lines.append(f"| {reason} | {self.accounting.get(reason, 0)} |")
        lines += [
            f"| **registered in total** | **{self.accounting.get('registered', 0)}** |",
            "",
        ]
        if self.accounting.get(EXCLUSION_LATE, 0):
            lines += [
                f"{self.accounting[EXCLUSION_LATE]} forecast(s) were registered at or after "
                "their event's venue settlement time and are permanently disqualified. They "
                "remain in the record — nothing is deleted — but they are not scored.",
                "",
            ]
        if self.n_clipped:
            lines += [
                f"{self.n_clipped} forecast(s) stated a probability extreme enough to require "
                "clipping for log loss, i.e. claimed effective certainty.",
                "",
            ]
        if self.n_untrialled:
            lines += [
                f"> {self.n_untrialled} scored forecast(s) carry no MLflow trial id. "
                "RULES §2: mentor submissions are trial-counted, and an unregistered forecast "
                "is missing from the multiple-testing denominator.",
                "",
            ]
        return "\n".join(lines)


def _select(
    forecasts: Sequence[RecordedForecast], policy: ScoringPolicy
) -> Tuple[List[RecordedForecast], int]:
    """Apply the policy per event; return (selected, count dropped as superseded)."""
    if policy is ScoringPolicy.ALL:
        return list(forecasts), 0

    by_event: Dict[str, List[RecordedForecast]] = {}
    for f in forecasts:
        by_event.setdefault(f.event_ticker.upper(), []).append(f)

    selected: List[RecordedForecast] = []
    dropped = 0
    for group in by_event.values():
        ordered = sorted(group, key=lambda f: (f.registered_at, f.seq))
        keep = ordered[0] if policy is ScoringPolicy.FIRST else ordered[-1]
        selected.append(keep)
        dropped += len(ordered) - 1
    selected.sort(key=lambda f: (f.registered_at, f.seq))
    return selected, dropped


def score_record(
    record: ForecastRecord,
    policy: ScoringPolicy = ScoringPolicy.FIRST,
    n_bins: int = 10,
) -> Scorecard:
    """Read an append-only record and produce its scorecard.

    Pure with respect to the record: this function only reads. It never appends
    a correction, never marks anything, and never writes the scorecard back —
    scoring is a view over the facts, and a scorer that could edit its inputs
    would be the hole in everything :mod:`mirofish.record` is protecting.
    """
    record.verify()

    all_forecasts = record.forecasts()
    resolutions: Dict[str, RecordedResolution] = {
        r.event_ticker.upper(): r for r in record.resolutions()
    }
    late_ids = {fid for r in resolutions.values() for fid in r.late_forecast_ids}

    accounting = {"registered": len(all_forecasts)}
    for reason in _EXCLUSION_REASONS:
        accounting[reason] = 0

    eligible: List[RecordedForecast] = []
    for forecast in all_forecasts:
        resolution = resolutions.get(forecast.event_ticker.upper())
        if resolution is None:
            accounting[EXCLUSION_UNRESOLVED] += 1
            continue
        if resolution.outcome is Outcome.VOID:
            accounting[EXCLUSION_VOID] += 1
            continue
        if forecast.forecast_id in late_ids:
            accounting[EXCLUSION_LATE] += 1
            continue
        eligible.append(forecast)

    selected, superseded = _select(eligible, policy)
    accounting[EXCLUSION_SUPERSEDED] = superseded

    scored: List[ScoredForecast] = []
    for forecast in selected:
        resolution = resolutions[forecast.event_ticker.upper()]
        y = resolution.outcome.indicator
        market_p = forecast.market.mid_probability
        base_p = forecast.base_rate.probability
        scored.append(
            ScoredForecast(
                forecast_id=forecast.forecast_id,
                event_ticker=forecast.event_ticker,
                question=forecast.question,
                registered_at=forecast.registered_at,
                outcome=y,
                probability=forecast.probability,
                market_probability=market_p,
                base_rate_probability=base_p,
                brier_forecast=brier_score(forecast.probability, y),
                brier_market=brier_score(market_p, y),
                brier_base_rate=brier_score(base_p, y),
                logloss_forecast=log_loss(forecast.probability, y),
                logloss_market=log_loss(market_p, y),
                logloss_base_rate=log_loss(base_p, y),
                clipped=was_clipped(forecast.probability),
                trial_run_id=forecast.trial_run_id,
            )
        )

    n_events = len({s.event_ticker for s in scored})
    brier_f = [s.brier_forecast for s in scored]
    ll_f = [s.logloss_forecast for s in scored]

    return Scorecard(
        policy=policy,
        scored=tuple(scored),
        accounting=accounting,
        brier_vs_market=paired_comparison(
            brier_f, [s.brier_market for s in scored], n_independent_events=n_events),
        brier_vs_base_rate=paired_comparison(
            brier_f, [s.brier_base_rate for s in scored], n_independent_events=n_events),
        logloss_vs_market=paired_comparison(
            ll_f, [s.logloss_market for s in scored], n_independent_events=n_events),
        logloss_vs_base_rate=paired_comparison(
            ll_f, [s.logloss_base_rate for s in scored], n_independent_events=n_events),
        calibration=calibration(
            [s.probability for s in scored], [s.outcome for s in scored], n_bins=n_bins),
        n_clipped=sum(1 for s in scored if s.clipped),
        n_untrialled=sum(1 for s in scored if not s.trial_run_id),
    )
