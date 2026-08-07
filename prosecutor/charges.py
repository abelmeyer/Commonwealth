"""The charges: deterministic detectors that make the prosecution non-optional.

SPEC §8 step 7 gives the Prosecutor three personas — the statistician
(overfitting, multiple testing, leakage), the microstructure trader (fills,
costs, adverse selection, capacity) and the macro skeptic (regime dependence,
crowding, hidden beta). This module is the part of each persona that is
**code, not prose**: given a dossier, it produces the charges that the record
compels, every one of them citing the exact number it rests on.

Why the floor is deterministic
------------------------------
An LLM prosecutor that has a bad day, is rate-limited, or is talked around by
a persuasive manifest produces a decorative prosecution — a memo that reads
like scrutiny and applies none. Every objection here is therefore reachable
without a model in the loop: the LLM in :mod:`prosecutor.llm` may *add*
charges and *sharpen* the language, and can never remove, downgrade or
silence one of these. A prosecutor that cannot fail a bad tribute is worse
than none.

What the detectors are and are not
----------------------------------
These are floors, not judgment. ``MECHANISM_DOES_NOT_EXPLAIN_EDGE`` in
particular is a lexical check for the two things SPEC §7 demands of a
mechanism paragraph — who pays us, and why they keep doing it — so false
negatives are expected and are exactly what the LLM personas are for. What
the check guarantees is that the crudest failure (a paragraph that names no
payer and gives no reason the payment persists) is charged every single time.

Thresholds are the pre-registered ones from RULES §2 / §3 and SPEC §8. They
are constants here so they read as one list, and none of them may be loosened
to rescue a tribute (RULES §3's rule for costs, applied to the whole gauntlet).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Optional, Sequence, Tuple

from prosecutor.dossier import Citation, TributeDossier, cite, try_cite

# --- pre-registered thresholds ----------------------------------------------

# RULES §2: DSR >= 0.80 alive, >= 0.95 strong.
DSR_ALIVE_BAR = 0.80
DSR_STRONG_BAR = 0.95
# RULES §2 / SPEC §8.4: PBO < 0.20 pass, 0.20-0.50 conditional, > 0.50 fail.
PBO_PASS_BAR = 0.20
PBO_FAIL_BAR = 0.50
# SPEC §8 lists "too-few trades" without a number. 30 is the floor the SPEC
# already uses elsewhere for a statistical claim ("minimum 30 resolved events
# before any calibration claim", §8 D3); 100 is the advisory line below which
# a Sharpe ratio is mostly sampling noise. Needs a DECISIONS entry.
TRADES_MATERIAL_FLOOR = 30
TRADES_ADVISORY_FLOOR = 100
# SPEC §8.5: "must not lose catastrophically in any major regime".
CATASTROPHIC_REGIME_RETURN_PCT = -20.0
# Share of the total profit that may come from a single regime before the
# result is a bet on that regime rather than an edge (SPEC §8.5).
REGIME_CONCENTRATION_LIMIT = 0.80
# Above this |beta| the record is consistent with a levered directional
# position wearing a strategy's clothes (SPEC §8.7, macro skeptic).
HIDDEN_BETA_LIMIT = 0.30

# The unfilled SPEC §7 mechanism template. tools/lint_manifests.py rejects
# this at intake; charged here too so a skipped intake is not a free pass.
_TEMPLATE_MECHANISM_MARKER = "REQUIRED. No mechanism, no entry."

# SPEC §7 asks a mechanism to answer two questions. These vocabularies are the
# mechanical test for whether it attempted either: WHO pays us...
COUNTERPARTY_TERMS: Tuple[str, ...] = (
    "hedger", "market maker", "liquidat", "forced seller", "forced buyer",
    "retail", "index fund", "etf", "rebalanc", "insurer", "miner", "borrower",
    "lender", "long-only", "passive fund", "margin call", "stop-out",
    "funding payer", "leveraged long", "leveraged short", "dealer", "issuer",
    "arbitrageur", "counterparty", "pays us", "pay us", "paid to us",
    "sells to us", "buys from us", "flow from",
)
# ...and WHY they keep doing it.
PERSISTENCE_TERMS: Tuple[str, ...] = (
    "structural", "persist", "constrain", "mandate", "regulat", "compensat",
    "risk transfer", "risk premium", "unwilling", "cannot ", "required to",
    "forced to", "balance sheet", "capital charge", "prospectus",
    "institutional", "inventory", "liquidity provision", "insurance",
    "recurring", "every funding interval", "systematically",
)


# --- charge model ------------------------------------------------------------


class Severity(str, Enum):
    """MATERIAL objections block graduation until answered (SPEC §8.7)."""

    MATERIAL = "material"
    MINOR = "minor"


class Persona(str, Enum):
    """The three attack angles SPEC §8 step 7 names."""

    STATISTICIAN = "statistician"
    MICROSTRUCTURE = "microstructure"
    MACRO_SKEPTIC = "macro_skeptic"


class Origin(str, Enum):
    """Where a charge came from. Deterministic charges are never removable."""

    DETERMINISTIC = "deterministic"
    LLM = "llm"


@dataclass(frozen=True)
class Charge:
    """One accusation, with the evidence it stands on.

    ``rests_on_absence`` marks a charge whose basis is a gap in the record
    rather than a bad number. The distinction drives the defense: a bad number
    can only be conceded, a gap can be closed by producing the missing work.
    """

    code: str
    persona: Persona
    severity: Severity
    claim: str
    reasoning: str
    citations: Tuple[Citation, ...] = ()
    rule: str = ""
    origin: Origin = Origin.DETERMINISTIC
    rests_on_absence: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "citations", tuple(self.citations))
        if not self.code.strip():
            raise ValueError("charge code is empty")
        if not self.citations:
            raise ValueError(f"charge {self.code} cites no evidence")

    @property
    def is_material(self) -> bool:
        return self.severity is Severity.MATERIAL


_PERSONA_ORDER = {
    Persona.STATISTICIAN: 0,
    Persona.MICROSTRUCTURE: 1,
    Persona.MACRO_SKEPTIC: 2,
}


def sort_charges(charges: Sequence[Charge]) -> Tuple[Charge, ...]:
    """Material first, then by persona in SPEC §8.7 order, then by code."""
    return tuple(
        sorted(
            charges,
            key=lambda c: (
                0 if c.is_material else 1,
                _PERSONA_ORDER.get(c.persona, 9),
                c.code,
            ),
        )
    )


def _fmt(value: Optional[float]) -> str:
    return "not reported" if value is None else f"{value:.3g}"


# --- persona 1: the statistician ---------------------------------------------


def _sample_size(d: TributeDossier) -> List[Charge]:
    n = d.gauntlet.n_trades
    if n >= TRADES_ADVISORY_FLOOR:
        return []
    material = n < TRADES_MATERIAL_FLOOR
    return [
        Charge(
            code="INSUFFICIENT_SAMPLE",
            persona=Persona.STATISTICIAN,
            severity=Severity.MATERIAL if material else Severity.MINOR,
            claim=(
                f"The record is {n} trades. At that sample the reported performance is "
                "indistinguishable from a lucky run."
            ),
            reasoning=(
                f"{n} trades is below the {TRADES_MATERIAL_FLOOR}-observation floor this "
                f"project already requires before any statistical claim"
                if material
                else
                f"{n} trades clears the {TRADES_MATERIAL_FLOOR}-trade floor but sits under "
                f"{TRADES_ADVISORY_FLOOR}, where a Sharpe ratio is dominated by sampling noise"
            )
            + ". The standard error on a Sharpe ratio scales as 1/sqrt(T); with a sample this "
            "short, any statistic downstream of it — including the DSR — inherits that width.",
            citations=(cite(d, "gauntlet.n_trades", "the entire evidentiary base"),),
            rule="SPEC §8.1 (too-few trades)",
        )
    ]


def _deflated_sharpe(d: TributeDossier) -> List[Charge]:
    dsr = d.gauntlet.dsr
    if dsr is None:
        return [
            Charge(
                code="DSR_UNREPORTED",
                persona=Persona.STATISTICIAN,
                severity=Severity.MATERIAL,
                claim="No Deflated Sharpe Ratio was reported, so the multiple-testing "
                      "correction was never applied to this result.",
                reasoning="RULES §2 makes DSR a condition of being alive. An unreported DSR "
                          "is not a passing DSR; the headline Sharpe is undeflated.",
                citations=(cite(d, "gauntlet.dsr", "Gamemaker 3 produced no number"),),
                rule="RULES §2, SPEC §8.3",
                rests_on_absence=True,
            )
        ]
    if dsr >= DSR_STRONG_BAR:
        return []
    material = dsr < DSR_ALIVE_BAR
    return [
        Charge(
            code="DSR_BELOW_BAR",
            persona=Persona.STATISTICIAN,
            severity=Severity.MATERIAL if material else Severity.MINOR,
            claim=(
                f"DSR is {_fmt(dsr)}, "
                + (
                    f"below the {DSR_ALIVE_BAR} bar RULES §2 sets for a live tribute."
                    if material
                    else f"in the {DSR_ALIVE_BAR}-{DSR_STRONG_BAR} conditional band, not a "
                         "strong result."
                )
            ),
            reasoning=(
                "The DSR already asks the only question that matters here: given how many "
                "strategies were tried, how likely is this Sharpe from chance alone? "
                + (
                    "At this value the answer is 'quite likely'."
                    if material
                    else "At this value the honest reading is 'more data needed' — SPEC §9 "
                         "calls that the Cryochamber, not a victory."
                )
            ),
            citations=(cite(d, "gauntlet.dsr", "deflated for the trial count"),),
            rule="RULES §2, SPEC §8.3",
        )
    ]


def _trial_disclosure(d: TributeDossier) -> List[Charge]:
    if d.gauntlet.trials_at_entry is not None:
        return []
    return [
        Charge(
            code="MULTIPLE_TESTING_UNDISCLOSED",
            persona=Persona.STATISTICIAN,
            severity=Severity.MATERIAL,
            claim="The trial count at entry is missing, so the deflation denominator N "
                  "cannot be checked and any DSR quoted here is unverifiable.",
            reasoning="SPEC §8.3 defines N as the MLflow trial count for the tribute's "
                      "family+district scope. Without the snapshot there is no way to tell "
                      "whether this result was the first idea tried or the fortieth.",
            citations=(cite(d, "gauntlet.trials_at_entry", "MLflow snapshot absent"),),
            rule="SPEC §8.3, D-003",
            rests_on_absence=True,
        )
    ]


def _overfitting_probability(d: TributeDossier) -> List[Charge]:
    pbo = d.gauntlet.pbo
    if pbo is None:
        return [
            Charge(
                code="PBO_UNREPORTED",
                persona=Persona.STATISTICIAN,
                severity=Severity.MATERIAL,
                claim="No PBO was reported; the probability that this configuration is the "
                      "lucky one out of the sweep is simply unknown.",
                reasoning="RULES §2 requires PBO < 0.20. Gamemaker 4 (CSCV) produced nothing "
                          "for this tribute, so the backtest-overfitting question is open.",
                citations=(cite(d, "gauntlet.pbo", "Gamemaker 4 produced no number"),),
                rule="RULES §2, SPEC §8.4",
                rests_on_absence=True,
            )
        ]
    if pbo < PBO_PASS_BAR:
        return []
    material = pbo > PBO_FAIL_BAR
    return [
        Charge(
            code="PBO_ABOVE_BAR",
            persona=Persona.STATISTICIAN,
            severity=Severity.MATERIAL if material else Severity.MINOR,
            claim=(
                f"PBO is {_fmt(pbo)}, "
                + (
                    "above 0.50 — the in-sample winner is more likely than not to "
                    "underperform the median out of sample."
                    if material
                    else f"above the {PBO_PASS_BAR} pass bar and inside the conditional band."
                )
            ),
            reasoning="CSCV measures exactly the failure mode this tournament exists to "
                      "catch: selection of the best backtest rather than the best strategy.",
            citations=(cite(d, "gauntlet.pbo", "probability of backtest overfitting"),),
            rule="RULES §2, SPEC §8.4",
        )
    ]


def _parameter_surface(d: TributeDossier) -> List[Charge]:
    g = d.gauntlet
    if g.plateau_passed is None:
        return [
            Charge(
                code="PLATEAU_UNTESTED",
                persona=Persona.STATISTICIAN,
                severity=Severity.MATERIAL,
                claim="The ±50% sensitivity surface was not run, so nothing rules out this "
                      "result sitting on a needle.",
                reasoning="SPEC §8.6 requires the perturbation grid on every parameter. An "
                          "untested surface is an untested claim.",
                citations=(cite(d, "gauntlet.plateau_passed", "Gamemaker 6 not run"),),
                rule="SPEC §8.6, RULES §2",
                rests_on_absence=True,
            )
        ]
    if g.plateau_passed:
        return []
    return [
        Charge(
            code="SHARP_PARAMETER_PEAK",
            persona=Persona.STATISTICIAN,
            severity=Severity.MATERIAL,
            claim=(
                f"The plateau test failed: peak Sharpe {_fmt(g.plateau_max_sharpe)} against a "
                f"neighborhood median of {_fmt(g.plateau_median_sharpe)}."
            ),
            reasoning="A real edge survives being slightly wrong about its parameters. A "
                      "surface whose optimum towers over its own neighborhood is a "
                      "description of the sample, not of the market.",
            citations=citations_or_available(
                d,
                [
                    ("gauntlet.plateau_passed", "Gamemaker 6 verdict"),
                    ("gauntlet.plateau_max_sharpe", "the swept optimum"),
                    ("gauntlet.plateau_median_sharpe", "its ±50% neighborhood"),
                ],
            ),
            rule="SPEC §8.6, RULES §2",
        )
    ]


def _purging_and_embargo(d: TributeDossier) -> List[Charge]:
    g = d.gauntlet
    if g.embargo_bars is None:
        return [
            Charge(
                code="EMBARGO_UNREPORTED",
                persona=Persona.STATISTICIAN,
                severity=Severity.MATERIAL,
                claim="No embargo length was reported for the purged CV, so label-window "
                      "leakage between folds cannot be excluded.",
                reasoning="SPEC §8.2 requires an embargo of at least the label horizon after "
                          "each test fold. Unreported is indistinguishable from zero.",
                citations=(cite(d, "gauntlet.embargo_bars", "Gamemaker 2 parameter absent"),),
                rule="SPEC §8.2 (AFML ch.7)",
                rests_on_absence=True,
            )
        ]
    horizon = g.label_horizon_bars
    if horizon is not None and g.embargo_bars < horizon:
        return [
            Charge(
                code="EMBARGO_SHORTER_THAN_HORIZON",
                persona=Persona.STATISTICIAN,
                severity=Severity.MATERIAL,
                claim=(
                    f"The embargo is {g.embargo_bars} bars against a {horizon}-bar label "
                    "horizon: test folds overlap labels that the training folds already saw."
                ),
                reasoning="That overlap is leakage by construction — the CV score is "
                          "partly in-sample, which inflates every statistic derived from it.",
                citations=citations_or_available(
                    d,
                    [
                        ("gauntlet.embargo_bars", "embargo actually applied"),
                        ("gauntlet.label_horizon_bars", "minimum admissible embargo"),
                    ],
                ),
                rule="SPEC §8.2 (AFML ch.7)",
            )
        ]
    return []


def _audit_checklist(d: TributeDossier) -> List[Charge]:
    charges: List[Charge] = []
    for index, finding in enumerate(d.gauntlet.audit_findings):
        status = str(finding.status).upper()
        if status == "PASS":
            continue
        material = status == "FAIL"
        charges.append(
            Charge(
                code=f"AUDIT_{status}_{finding.check.upper().replace(' ', '_')}",
                persona=Persona.STATISTICIAN,
                severity=Severity.MATERIAL if material else Severity.MINOR,
                claim=(
                    f"The Gamemaker 1 audit checklist returned {status} on "
                    f"'{finding.check}'"
                    + (f": {finding.note}" if finding.note else ".")
                ),
                reasoning=(
                    "A FAIL on the audit checklist is a confirmed defect, not a doubt; "
                    "SPEC §9 makes confirmed lookahead or leakage permanent death."
                    if material
                    else "A FIX is an unfinished repair. Until it is closed the numbers "
                         "downstream of it are provisional."
                ),
                citations=(
                    cite(d, f"gauntlet.audit_findings.{index}.check", "audited item"),
                    cite(d, f"gauntlet.audit_findings.{index}.status", "checklist result"),
                ),
                rule="SPEC §8.1",
            )
        )
    return charges


# --- persona 2: the microstructure trader ------------------------------------


def _cost_basis(d: TributeDossier) -> List[Charge]:
    costs = d.gauntlet.costs
    charges: List[Charge] = []
    if costs.net_of_costs is None:
        charges.append(
            Charge(
                code="COST_BASIS_UNREPORTED",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MATERIAL,
                claim="The record does not say whether the returns are net of costs.",
                reasoning="RULES §2 requires positive expected NET edge under the Arena cost "
                          "model. A number that may or may not include fees answers nothing.",
                citations=(cite(d, "gauntlet.costs.net_of_costs", "cost basis undeclared"),),
                rule="RULES §2, §3",
                rests_on_absence=True,
            )
        )
    elif costs.net_of_costs is False:
        charges.append(
            Charge(
                code="COSTS_NOT_APPLIED",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MATERIAL,
                claim="These are gross returns. Fees, funding and slippage have not been "
                      "charged to the strategy.",
                reasoning="Gross performance is not evidence of an edge; it is evidence of "
                          "turnover. RULES §2 requires the net number at intended size.",
                citations=(cite(d, "gauntlet.costs.net_of_costs", "returns are gross"),),
                rule="RULES §2, §3",
            )
        )
    if costs.slippage_model is None:
        charges.append(
            Charge(
                code="SLIPPAGE_MODEL_UNREPORTED",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MATERIAL,
                claim="No fill model is documented, so the fills behind these returns are "
                      "unaudited.",
                reasoning="RULES §3 fixes the admissible fill models per district and "
                          "requires them documented per run precisely so they cannot be "
                          "chosen after the fact to rescue a result.",
                citations=(cite(d, "gauntlet.costs.slippage_model", "no model named"),),
                rule="RULES §3",
                rests_on_absence=True,
            )
        )
    elif "flat" in costs.slippage_model.lower():
        charges.append(
            Charge(
                code="FLAT_SLIPPAGE_ASSUMPTION",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MATERIAL,
                claim=(
                    f"Fills were simulated with a flat slippage assumption "
                    f"({costs.slippage_model!r}), which RULES §3 forbids."
                ),
                reasoning="Flat slippage prices the easy fills and the impossible ones the "
                          "same. The pre-registered rule is recorded-L2 fill simulation — "
                          "'never a flat assumption'.",
                citations=(cite(d, "gauntlet.costs.slippage_model", "banned fill model"),),
                rule="RULES §3",
            )
        )
    return charges


def _edge_versus_costs(d: TributeDossier) -> List[Charge]:
    costs = d.gauntlet.costs
    net = costs.net_edge_bps
    if net is None:
        return []
    if net <= 0:
        return [
            Charge(
                code="EDGE_INSIDE_COSTS",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MATERIAL,
                claim=(
                    f"Net edge is {_fmt(net)} bps: {_fmt(costs.cost_bps)} bps of costs against "
                    f"{_fmt(costs.gross_edge_bps)} bps gross. There is nothing left."
                ),
                reasoning="SPEC §9 files this as conditional death — the Cryochamber with a "
                          "fee-tier predicate — not as a strategy.",
                citations=citations_or_available(
                    d,
                    [
                        ("gauntlet.costs.gross_edge_bps", "before costs"),
                        ("gauntlet.costs.cost_bps", "charged by the Arena cost model"),
                    ],
                ),
                rule="RULES §2, §3, SPEC §9",
            )
        ]
    if costs.cost_bps is not None and net < costs.cost_bps:
        return [
            Charge(
                code="EDGE_MOSTLY_CONSUMED_BY_COSTS",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MINOR,
                claim=(
                    f"Costs take more than half the gross edge "
                    f"({_fmt(costs.cost_bps)} of {_fmt(costs.gross_edge_bps)} bps)."
                ),
                reasoning="The surviving edge is a residual of two larger numbers, so it is "
                          "hostage to a fee-tier change or a spread widening it does not "
                          "control.",
                citations=citations_or_available(
                    d,
                    [
                        ("gauntlet.costs.gross_edge_bps", "before costs"),
                        ("gauntlet.costs.cost_bps", "charged by the Arena cost model"),
                    ],
                ),
                rule="RULES §3",
            )
        ]
    return []


def _capacity(d: TributeDossier) -> List[Charge]:
    costs = d.gauntlet.costs
    if costs.capacity_estimate_usd is None:
        return [
            Charge(
                code="CAPACITY_UNREPORTED",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MINOR,
                claim="No capacity estimate: it is unknown whether this edge survives at the "
                      "size it would actually be traded.",
                reasoning="SPEC §9 makes capacity below minimum viable a conditional death. "
                          "Without the estimate that test cannot be run.",
                citations=(
                    cite(d, "gauntlet.costs.capacity_estimate_usd", "Arena left it null"),
                ),
                rule="SPEC §9",
                rests_on_absence=True,
            )
        ]
    intended = costs.intended_size_usd
    if intended is not None and costs.capacity_estimate_usd < intended:
        return [
            Charge(
                code="CAPACITY_BELOW_INTENDED_SIZE",
                persona=Persona.MICROSTRUCTURE,
                severity=Severity.MATERIAL,
                claim=(
                    f"Estimated capacity ${costs.capacity_estimate_usd:,.0f} is below the "
                    f"intended size ${intended:,.0f}: the backtest traded a size the market "
                    "will not give it."
                ),
                reasoning="Impact is superlinear in size; a result measured below capacity "
                          "does not extrapolate up to it.",
                citations=citations_or_available(
                    d,
                    [
                        ("gauntlet.costs.capacity_estimate_usd", "what the book supports"),
                        ("gauntlet.costs.intended_size_usd", "what the tribute intends"),
                    ],
                ),
                rule="SPEC §9, RULES §3",
            )
        ]
    return []


# --- persona 3: the macro skeptic --------------------------------------------


def _regime_metric(regime) -> Optional[float]:
    """Return-first, Sharpe-fallback: whichever the regime split reported."""
    if regime.total_return_pct is not None:
        return float(regime.total_return_pct)
    if regime.sharpe is not None:
        return float(regime.sharpe)
    return None


def _regime_label(regime) -> str:
    """``2021_bull +47%`` or ``2021_bull SR 3.9`` — never a bare number, so a
    reader of the memo can tell which quantity is being quoted."""
    if regime.total_return_pct is not None:
        return f"{regime.name} {regime.total_return_pct:+.3g}%"
    return f"{regime.name} SR {_fmt(regime.sharpe)}"


def _regime_dependence(d: TributeDossier) -> List[Charge]:
    regimes = d.gauntlet.regimes
    scored = [(i, r, _regime_metric(r)) for i, r in enumerate(regimes)]
    usable = [(i, r, m) for i, r, m in scored if m is not None]
    if len(usable) < 2:
        return [
            Charge(
                code="REGIME_COVERAGE_MISSING",
                persona=Persona.MACRO_SKEPTIC,
                severity=Severity.MATERIAL,
                claim=(
                    f"The regime split reports {len(usable)} usable regime(s). A result that "
                    "has not been shown to survive a change of regime has not been tested."
                ),
                reasoning="SPEC §8.5 requires the labeled regimes (2021 bull, 2022 "
                          "deleveraging, 2023-24 chop, 2025-26). Without them, the backtest "
                          "window is one market state and the sample size in regimes is one.",
                citations=(cite(d, "gauntlet.regimes", "regime split as reported"),),
                rule="SPEC §8.5",
                rests_on_absence=True,
            )
        ]

    charges: List[Charge] = []
    positives = [(i, r, m) for i, r, m in usable if m > 0]
    total_positive = sum(m for _, _, m in positives)
    top = max(usable, key=lambda item: item[2])

    if len(positives) == 1 and len(usable) >= 2:
        index, regime, _ = positives[0]
        losers = ", ".join(_regime_label(r) for _, r, m in usable if m <= 0)
        charges.append(
            Charge(
                code="SINGLE_REGIME_DEPENDENCE",
                persona=Persona.MACRO_SKEPTIC,
                severity=Severity.MATERIAL,
                claim=(
                    f"All of the profit comes from one regime ({_regime_label(regime)}); "
                    f"every other regime is flat or negative ({losers})."
                ),
                reasoning="This is not an edge that a change of regime dented — it is a bet "
                          "on one regime that happened to be in the sample. SPEC §8.5 sends "
                          "single-regime-only profits to the Cryochamber with a regime "
                          "predicate, not to victory.",
                citations=(
                    cite(d, f"gauntlet.regimes.{index}", "the only profitable regime"),
                    cite(d, "gauntlet.regimes", "full regime split"),
                ),
                rule="SPEC §8.5, SPEC §9",
            )
        )
    elif total_positive > 0 and top[2] / total_positive >= REGIME_CONCENTRATION_LIMIT:
        index, regime, metric = top
        share = top[2] / total_positive
        charges.append(
            Charge(
                code="SINGLE_REGIME_DEPENDENCE",
                persona=Persona.MACRO_SKEPTIC,
                severity=Severity.MATERIAL,
                claim=(
                    f"{share:.0%} of the total profit comes from a single regime "
                    f"({_regime_label(regime)})."
                ),
                reasoning=f"Above the {REGIME_CONCENTRATION_LIMIT:.0%} concentration line the "
                          "aggregate statistic describes one market state that the sample "
                          "happened to contain (SPEC §8.5).",
                citations=(
                    cite(d, f"gauntlet.regimes.{index}", "dominant regime"),
                    cite(d, "gauntlet.regimes", "full regime split"),
                ),
                rule="SPEC §8.5",
            )
        )

    for index, regime, _ in usable:
        if regime.total_return_pct is not None and (
            regime.total_return_pct <= CATASTROPHIC_REGIME_RETURN_PCT
        ):
            charges.append(
                Charge(
                    code="CATASTROPHIC_REGIME_LOSS",
                    persona=Persona.MACRO_SKEPTIC,
                    severity=Severity.MATERIAL,
                    claim=(
                        f"The tribute loses {_fmt(regime.total_return_pct)}% in {regime.name}, "
                        f"past the {CATASTROPHIC_REGIME_RETURN_PCT:.0f}% catastrophic line."
                    ),
                    reasoning="SPEC §8.5 is explicit that a tribute must not lose "
                              "catastrophically in any major regime. The aggregate number "
                              "hides a regime in which this strategy is the wrong side.",
                    citations=(
                        cite(d, f"gauntlet.regimes.{index}", "loss regime"),
                    ),
                    rule="SPEC §8.5",
                )
            )
    return charges


def _hidden_beta(d: TributeDossier) -> List[Charge]:
    g = d.gauntlet
    charges: List[Charge] = []
    if g.beta_to_benchmark is not None and abs(g.beta_to_benchmark) >= HIDDEN_BETA_LIMIT:
        charges.append(
            Charge(
                code="HIDDEN_BETA",
                persona=Persona.MACRO_SKEPTIC,
                severity=Severity.MATERIAL,
                claim=(
                    f"Beta to the benchmark is {_fmt(g.beta_to_benchmark)}: a material share "
                    "of this return is directional exposure, not strategy."
                ),
                reasoning="Beta is purchasable for nothing. Any part of the return "
                          "attributable to it must be stripped before the tribute is "
                          "credited with an edge.",
                citations=(cite(d, "gauntlet.beta_to_benchmark", "measured exposure"),),
                rule="SPEC §8.7 (macro skeptic)",
            )
        )
    if g.benchmark_sharpe is None:
        charges.append(
            Charge(
                code="NO_BENCHMARK_COMPARISON",
                persona=Persona.MACRO_SKEPTIC,
                severity=Severity.MINOR,
                claim="No benchmark comparison was filed, so the result is unpriced against "
                      "simply holding the underlying.",
                reasoning="SPEC §8.1 lists benchmark comparison on the audit checklist. "
                          "A Sharpe with nothing to beat is a number, not a claim.",
                citations=(cite(d, "gauntlet.benchmark_sharpe", "no benchmark filed"),),
                rule="SPEC §8.1",
                rests_on_absence=True,
            )
        )
    return charges


def _mechanism(d: TributeDossier) -> List[Charge]:
    text = (d.mechanism or "").strip()
    if not text:
        return [
            Charge(
                code="MECHANISM_MISSING",
                persona=Persona.MACRO_SKEPTIC,
                severity=Severity.MATERIAL,
                claim="The manifest carries no mechanism paragraph.",
                reasoning="'Tributes without a mechanism paragraph are rejected at intake. "
                          "No exceptions.' Without one there is no hypothesis to test — only "
                          "a pattern found in a sample.",
                citations=(cite(d, "manifest", "frontmatter as filed"),),
                rule="SPEC §7, CLAUDE.md invariant",
                rests_on_absence=True,
            )
        ]
    if _TEMPLATE_MECHANISM_MARKER in text:
        return [
            Charge(
                code="MECHANISM_IS_TEMPLATE",
                persona=Persona.MACRO_SKEPTIC,
                severity=Severity.MATERIAL,
                claim="The mechanism field still holds the unfilled SPEC §7 template text.",
                reasoning="An unfilled template is a missing mechanism that passed a "
                          "presence check. Treated identically.",
                citations=(cite(d, "manifest.mechanism", "template placeholder"),),
                rule="SPEC §7, CLAUDE.md invariant",
                rests_on_absence=True,
            )
        ]

    lowered = text.lower()
    names_payer = any(term in lowered for term in COUNTERPARTY_TERMS)
    gives_reason = any(term in lowered for term in PERSISTENCE_TERMS)
    if names_payer and gives_reason:
        return []
    missing = []
    if not names_payer:
        missing.append("who pays us")
    if not gives_reason:
        missing.append("why they keep doing it")
    material = not names_payer and not gives_reason
    return [
        Charge(
            code="MECHANISM_DOES_NOT_EXPLAIN_EDGE",
            persona=Persona.MACRO_SKEPTIC,
            severity=Severity.MATERIAL if material else Severity.MINOR,
            claim=(
                "The mechanism paragraph does not answer "
                + " or ".join(missing)
                + ". It describes what the rule does, not who is on the other side of it."
            ),
            reasoning=(
                "SPEC §7 requires the mechanism to state who pays us and why they keep "
                "paying. A paragraph that restates the entry rule in prose supplies no "
                "reason for the edge to exist tomorrow, which leaves the backtest as the "
                "only argument — and the backtest is what is on trial."
                + (
                    ""
                    if material
                    else " Half the question is answered, which narrows the objection "
                         "without closing it."
                )
            ),
            citations=(cite(d, "manifest.mechanism", "as filed"),),
            rule="SPEC §7, SPEC §8.7",
        )
    ]


def _predicted_sign(d: TributeDossier) -> List[Charge]:
    predicted = d.predicted_sign
    realized = d.gauntlet.realized_sign
    if predicted is None or realized is None or predicted == realized:
        return []
    return [
        Charge(
            code="MECHANISM_SIGN_MISMATCH",
            persona=Persona.MACRO_SKEPTIC,
            severity=Severity.MATERIAL,
            claim=(
                f"The manifest pre-registered a {predicted} sign and the backtest came back "
                f"{realized} ({_fmt(d.gauntlet.total_return_pct)}%)."
            ),
            reasoning="A profitable result in the opposite direction to the stated mechanism "
                      "is not confirmation of the mechanism; it is an unexplained result "
                      "wearing a pre-registration that does not fit it.",
            citations=citations_or_available(
                d,
                [
                    ("manifest.predicted_sign", "pre-registered direction"),
                    ("gauntlet.total_return_pct", "realized direction"),
                ],
            ),
            rule="SPEC §7, RULES §2",
        )
    ]


# --- assembly ----------------------------------------------------------------


def citations_or_available(
    dossier: TributeDossier, specs: Sequence[Tuple[str, str]]
) -> Tuple[Citation, ...]:
    """Citations for the paths that resolve, keeping the ones that do.

    Several charges want to cite a companion number that may itself be
    unreported (a failed plateau with no median recorded, say). The charge
    still stands on the path that did resolve; a charge that ends up citing
    nothing is rejected by :class:`Charge` itself.
    """
    found = [try_cite(dossier, source, note) for source, note in specs]
    return tuple(c for c in found if c is not None)


Detector = Callable[[TributeDossier], List[Charge]]

DETECTORS: Tuple[Detector, ...] = (
    # statistician
    _sample_size,
    _deflated_sharpe,
    _trial_disclosure,
    _overfitting_probability,
    _parameter_surface,
    _purging_and_embargo,
    _audit_checklist,
    # microstructure trader
    _cost_basis,
    _edge_versus_costs,
    _capacity,
    # macro skeptic
    _regime_dependence,
    _hidden_beta,
    _mechanism,
    _predicted_sign,
)


def build_charges(dossier: TributeDossier) -> Tuple[Charge, ...]:
    """Every charge the record compels, without an LLM in the loop."""
    charges: List[Charge] = []
    for detector in DETECTORS:
        charges.extend(detector(dossier))
    return sort_charges(charges)
