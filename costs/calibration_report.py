"""Turn ``costs.calibrate`` measurements on ``fixtures/real/`` into a report.

This is the Track V deliverable: measure spread/σ/ADV per symbol from the
committed real Kraken fixtures, and decide — per field — whether the
measurement can become the new default.

RULES §3 gate (binding, pre-registration document): "Costs may be made MORE
conservative at any time; making them LESS conservative requires an
amendment with justification independent of any strategy's performance."
That is a per-parameter test, applied here mechanically against the frozen
``_ORIGINAL_GUESS`` table below (the guesses as they stood before this
report, i.e. what shipped in ``costs.aggregate.DEFAULT_ASSET_PARAMS`` prior
to Track V):

* narrower ``spread_bps_median`` -> lower half-spread cost -> LESS
  conservative -> withheld without an amendment.
* lower ``sigma_daily`` -> lower impact cost -> LESS conservative ->
  withheld.
* lower ``adv_usd`` -> HIGHER impact cost (impact ~ 1/sqrt(ADV)) -> MORE
  conservative -> applied freely.
* ``spread_bps_std`` is withheld/applied in lockstep with its paired median
  — it feeds ``bps_std`` (an uncertainty band), not the RULES-gated expected
  cost, but shipping a measured std against a guessed median would pair
  incompatible windows.
* ``tod_spread_mult`` is a separate axis: NOT ESTIMABLE regardless of RULES,
  see ``_TOD_NOT_ESTIMABLE_REASON``.

A worker session cannot execute the amendment itself (RULES.md/DECISIONS.md
are out of scope here), so absent an amendment, "withheld" means: report the
measurement, keep the guess in ``costs.aggregate``, and surface the pending
decision for the integrator.

RULES Amendment 4 (2026-08-09, operator-approved; DECISIONS D-104) has since
been committed and explicitly authorizes adopting the fields Track V
withheld: ``spread_bps_median``/``spread_bps_std`` on all three D1 symbols
and ``sigma_daily`` on BTC-USD/SOL-USD (ETH-USD's ``sigma_daily`` already
applied under the plain RULES §3 test, since it measured MORE conservative
than its guess). ``_AMENDMENT_4_FIELDS`` below is that allowlist, applied
mechanically after the RULES §3 decision so the §3 test itself, and its
documented reasoning, stay intact and auditable. Amendment 4 is explicit
that it does NOT extend to ``tod_spread_mult`` (stays NOT ESTIMABLE,
``_TOD_NOT_ESTIMABLE_REASON``) or to the adverse-selection term
(``maker_adverse_bps`` — out of this report's scope regardless, needs fills
not raw frames; stays a pessimistic guess per RULES §3).
"""
from __future__ import annotations

import dataclasses
from typing import Literal

from costs.aggregate import AssetCostParams
from costs.calibrate import calibrate_asset_params
from costs.calibrate_io import SYMBOLS, load_recorded_frames

Status = Literal[
    "applied", "withheld_rules3", "not_estimable", "applied_amendment4", "rescinded_amendment5"
]

#: Per-symbol allowlist of fields RULES Amendment 4 (2026-08-09, D-104)
#: authorizes promoting from ``withheld_rules3`` to applied, despite
#: measuring LESS conservative than the pre-registered guess. Exactly the
#: amendment's text: "spread_bps_median, spread_bps_std (all three symbols)
#: and sigma_daily (BTC-USD, SOL-USD)". ``adv_usd`` is untouched by the
#: amendment because it already applies under the plain RULES §3 test on
#: every symbol (it measured MORE conservative). ``tod_spread_mult`` is
#: untouched because the amendment explicitly declines to invent it.
_AMENDMENT_4_FIELDS: dict[str, frozenset[str]] = {
    "BTC-USD": frozenset({"spread_bps_median", "spread_bps_std", "sigma_daily"}),
    "ETH-USD": frozenset({"spread_bps_median", "spread_bps_std"}),
    "SOL-USD": frozenset({"spread_bps_median", "spread_bps_std", "sigma_daily"}),
}

_AMENDMENT_4_REASON = (
    "RULES Amendment 4 (2026-08-09, DECISIONS D-104, operator-approved) "
    "authorizes adopting this measurement despite it being less conservative "
    "than the pre-registered guess; the amendment's justification is purely "
    "metrological and independent of any strategy's performance (the trial "
    "counter shows no strategy has ever been evaluated under either "
    "parameter set)."
)

#: The day-one guess table as it stood before Track V (costs/aggregate.py,
#: commit history prior to this change) — frozen here so the RULES §3
#: conservative-direction gate has a fixed baseline to compare against,
#: independent of what this module ends up shipping as the new defaults.
_ORIGINAL_GUESS = {
    "BTC-USD": dict(spread_bps_median=2.0, spread_bps_std=1.5, sigma_daily=0.03, adv_usd=150_000_000.0),
    "ETH-USD": dict(spread_bps_median=3.0, spread_bps_std=2.0, sigma_daily=0.04, adv_usd=60_000_000.0),
    "SOL-USD": dict(spread_bps_median=5.0, spread_bps_std=3.0, sigma_daily=0.06, adv_usd=30_000_000.0),
}

#: Per-symbol fields whose Amendment 4 promotion RULES Amendment 5
#: (2026-08-09, D-117, operator-approved) rescinds: the fill-sim validation
#: (Track AY, #96 / D-114) proved the recorded book stream is depth-capped
#: without removal events, so the spread calibrator's crossed-state filter
#: silently discarded 95%/98.5% of BTC/ETH samples and the surviving
#: minority is not a measurement. SOL-USD's reconstruction was independently
#: validated coherent, so its promotion stands. ``sigma_daily`` is measured
#: from trades, which the defect does not touch — untouched here.
_AMENDMENT_5_RESCINDED: dict[str, frozenset[str]] = {
    "BTC-USD": frozenset({"spread_bps_median", "spread_bps_std"}),
    "ETH-USD": frozenset({"spread_bps_median", "spread_bps_std"}),
}

_AMENDMENT_5_REASON = (
    "RULES Amendment 5 (2026-08-09, DECISIONS D-117, operator-approved) "
    "rescinds Amendment 4's adoption for this field: the book stream feeding "
    "the spread calibration is depth-capped without removal events (Track AY, "
    "D-114), the crossed-state filter silently discarded >95% of samples on "
    "this symbol, and the survivors are not a random sample. The guess ships "
    "again until a post-fix recalibration the AY harness scores VALIDATED."
)

_TOD_NOT_ESTIMABLE_REASON = (
    "book_l2 fixture coverage is two short bursts (~1.7h combined) inside a "
    "~50.6h recorder gap shared across all three symbols, touching only "
    "hours {1,2,4,5} UTC of 24 — 20 hours have zero book samples and the "
    "populated hours are single-burst, not independent daily observations "
    "(one bucket measures a 3x multiplier off a handful of ticks). Flat 1.0 "
    "guess kept."
)


@dataclasses.dataclass(frozen=True)
class FieldDecision:
    field: str
    guess: float
    measured: float
    applied: float
    status: Status
    reason: str


@dataclasses.dataclass(frozen=True)
class SymbolReport:
    symbol: str
    measured: AssetCostParams
    applied: AssetCostParams
    decisions: tuple[FieldDecision, ...]
    book_span: object
    trades_span: object


def _decide_scalar(field: str, guess: float, measured: float, *, lower_is_conservative: bool) -> FieldDecision:
    more_conservative = (measured > guess) if not lower_is_conservative else (measured < guess)
    if more_conservative or measured == guess:
        return FieldDecision(field, guess, measured, measured, "applied", "measured value is >= as conservative as the guess")
    return FieldDecision(
        field, guess, measured, guess, "withheld_rules3",
        "measured value would lower modelled cost vs the guess; RULES §3 requires a dated "
        "amendment before adoption, which this worker session cannot author",
    )


def calibrate_symbol_report(symbol: str) -> SymbolReport:
    """Measure ``symbol`` from ``fixtures/real/`` and apply the RULES §3 gate."""
    book_df, trades_df = load_recorded_frames(symbol)
    measured = calibrate_asset_params(book_df, trades_df)
    guess = _ORIGINAL_GUESS[symbol]

    decisions = [
        _decide_scalar("spread_bps_median", guess["spread_bps_median"], measured.spread_bps_median, lower_is_conservative=False),
        _decide_scalar("spread_bps_std", guess["spread_bps_std"], measured.spread_bps_std, lower_is_conservative=False),
        _decide_scalar("sigma_daily", guess["sigma_daily"], measured.sigma_daily, lower_is_conservative=False),
        _decide_scalar("adv_usd", guess["adv_usd"], measured.adv_usd, lower_is_conservative=True),
    ]
    by_field = {d.field: d for d in decisions}

    # spread_bps_median and spread_bps_std are paired — a withhold on either
    # withholds both, so the shipped pair always comes from the same window.
    if by_field["spread_bps_median"].status == "withheld_rules3" or by_field["spread_bps_std"].status == "withheld_rules3":
        for f in ("spread_bps_median", "spread_bps_std"):
            d = by_field[f]
            if d.status == "applied":
                by_field[f] = dataclasses.replace(
                    d, applied=d.guess, status="withheld_rules3",
                    reason="withheld to keep the (median, std) pair from the same window as its guess sibling",
                )

    # RULES Amendment 4 promotion: fields the §3 test above withheld, but
    # that Amendment 4 explicitly authorizes for this symbol, are applied
    # with the measured value. Runs strictly after the §3 pairing rule above
    # so a promoted median/std pair still always comes from the same window
    # (both are always in the same symbol's amendment allowlist, or neither).
    amendment_fields = _AMENDMENT_4_FIELDS.get(symbol, frozenset())
    for f in ("spread_bps_median", "spread_bps_std", "sigma_daily"):
        d = by_field[f]
        if d.status == "withheld_rules3" and f in amendment_fields:
            by_field[f] = dataclasses.replace(
                d, applied=d.measured, status="applied_amendment4", reason=_AMENDMENT_4_REASON,
            )

    # RULES Amendment 5 rescission: runs strictly after the Amendment 4
    # promotion because it rescinds specific promotions rather than editing
    # history — the decision trail shows withheld → promoted → rescinded,
    # which is what actually happened. The (median, std) pair is always
    # rescinded together (both fields are in the rescission set, or neither),
    # preserving the same-window lockstep rule.
    rescinded_fields = _AMENDMENT_5_RESCINDED.get(symbol, frozenset())
    for f in ("spread_bps_median", "spread_bps_std", "sigma_daily"):
        d = by_field[f]
        if d.status == "applied_amendment4" and f in rescinded_fields:
            by_field[f] = dataclasses.replace(
                d, applied=d.guess, status="rescinded_amendment5", reason=_AMENDMENT_5_REASON,
            )

    tod_decision = FieldDecision(
        "tod_spread_mult", guess=1.0, measured=1.0, applied=1.0,
        status="not_estimable", reason=_TOD_NOT_ESTIMABLE_REASON,
    )

    applied = AssetCostParams(
        venue=measured.venue,
        spread_bps_median=by_field["spread_bps_median"].applied,
        spread_bps_std=by_field["spread_bps_std"].applied,
        sigma_daily=by_field["sigma_daily"].applied,
        adv_usd=by_field["adv_usd"].applied,
        maker_adverse_bps=None,
        tod_spread_mult=tuple(1.0 for _ in range(24)),
        fee_volume_30d_usd=0.0,
    )

    return SymbolReport(
        symbol=symbol,
        measured=measured,
        applied=applied,
        decisions=(*by_field.values(), tod_decision),
        book_span=book_df["known_ts"].max() - book_df["known_ts"].min(),
        trades_span=trades_df["known_ts"].max() - trades_df["known_ts"].min(),
    )


def build_calibration_report() -> dict[str, SymbolReport]:
    return {symbol: calibrate_symbol_report(symbol) for symbol in SYMBOLS}


def _format_report(reports: dict[str, SymbolReport]) -> str:
    lines: list[str] = []
    for symbol, r in reports.items():
        lines.append(f"## {symbol}")
        lines.append(f"book span: {r.book_span}  trades span: {r.trades_span}")
        for d in r.decisions:
            lines.append(
                f"  {d.field:<18} guess={d.guess!r:<14} measured={d.measured!r:<22} "
                f"applied={d.applied!r:<14} status={d.status}"
            )
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    print(_format_report(build_calibration_report()))
