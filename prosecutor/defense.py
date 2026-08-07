"""The defense: the strongest answer the record actually supports.

SPEC §8 step 7 requires the tribute's author to answer the prosecution in
writing, and makes an unanswered material objection a bar to graduation. This
module drafts the defense *from the record*, before the author writes theirs,
for two reasons:

* it sets the bar — the author's written answer has to beat the best case the
  evidence already makes for them, so a defense that is only rhetoric is
  visibly no better than the automatic one; and
* it makes "answered" a checkable property rather than an impression. Every
  response is one of four statuses, and two of them mean *not answered*.

The load-bearing honesty rule: **when the record contains no exculpatory
evidence, the defense says so.** It never manufactures a rebuttal. A charge
that rests on a bad number that is not in dispute is ``CONCEDED``; a charge
that rests on work nobody did is ``UNANSWERED`` and is closed by doing the
work, not by arguing. Neither counts as an answer, so
``ProsecutorFiling.unanswered_material_charges`` stays honest and
``gamemaker/verdict.py`` — which owns the verdict, not this package — can act
on it.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Optional, Sequence, Tuple

from prosecutor.charges import (
    Charge,
    DSR_ALIVE_BAR,
    DSR_STRONG_BAR,
    Severity,
)
from prosecutor.dossier import Citation, TributeDossier, try_cite


class ResponseStatus(str, Enum):
    """How well the record answers a charge.

    REBUTTED  — evidence in the record contradicts the charge.
    MITIGATED — evidence limits its force without dissolving it.
    CONCEDED  — the charge rests on a reported number that is not in dispute.
    UNANSWERED— the record is silent; only new work closes it.
    """

    REBUTTED = "rebutted"
    MITIGATED = "mitigated"
    CONCEDED = "conceded"
    UNANSWERED = "unanswered"


#: Statuses that do NOT constitute an answer for SPEC §8.7 purposes.
UNRESOLVED_STATUSES = frozenset({ResponseStatus.CONCEDED, ResponseStatus.UNANSWERED})


@dataclass(frozen=True)
class DefenseResponse:
    """The defense's answer to one charge.

    ``llm_addendum`` holds prose an injected model contributed. It is stored
    beside the deterministic response and can never change ``status`` — see
    :mod:`prosecutor.llm`.
    """

    charge_code: str
    status: ResponseStatus
    rebuttal: str
    citations: Tuple[Citation, ...] = ()
    llm_addendum: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "citations", tuple(self.citations))

    @property
    def answers_the_charge(self) -> bool:
        return self.status not in UNRESOLVED_STATUSES


# --- per-charge defense strategies -------------------------------------------
#
# Each returns a response or None to fall through to the honest default.

Strategy = Callable[[TributeDossier, Charge], Optional[DefenseResponse]]


def _cites(dossier: TributeDossier, specs: Sequence[Tuple[str, str]]) -> Tuple[Citation, ...]:
    found = [try_cite(dossier, source, note) for source, note in specs]
    return tuple(c for c in found if c is not None)


def _defend_sample_size(d: TributeDossier, charge: Charge) -> Optional[DefenseResponse]:
    dsr = d.gauntlet.dsr
    if dsr is None or dsr < DSR_ALIVE_BAR:
        return None
    return DefenseResponse(
        charge_code=charge.code,
        status=ResponseStatus.MITIGATED,
        rebuttal=(
            f"The sample is short, but the Deflated Sharpe Ratio already prices that: its "
            f"sqrt(T-1) term penalises exactly this, and the tribute still returns "
            f"DSR={dsr:.3g}"
            + (
                f", above the {DSR_STRONG_BAR} strong bar."
                if dsr >= DSR_STRONG_BAR
                else f", above the {DSR_ALIVE_BAR} bar RULES §2 sets for a live tribute."
            )
            + " The objection is to the width of the interval, not to the direction."
        ),
        citations=_cites(
            d,
            [
                ("gauntlet.dsr", "already penalised for sample length"),
                ("gauntlet.n_trades", "the sample being defended"),
            ],
        ),
    )


def _defend_regime_dependence(d: TributeDossier, charge: Charge) -> Optional[DefenseResponse]:
    """Regime dependence is only defensible if it was declared in advance."""
    declared_terms = ("regime", "bull", "bear", "deleverag", "chop", "volatility")
    mechanism = (d.mechanism or "").lower()
    if not any(term in mechanism for term in declared_terms):
        return None
    return DefenseResponse(
        charge_code=charge.code,
        status=ResponseStatus.MITIGATED,
        rebuttal=(
            "The regime dependence is declared, not discovered: the mechanism paragraph "
            "conditions the edge on a regime up front, so the split confirms the stated "
            "hypothesis rather than exposing an unstated one. That makes this a "
            "Cryochamber case with a regime predicate (SPEC §9) — it does not make the "
            "aggregate number a general-purpose edge, and the prosecution's point that it "
            "cannot be traded unconditionally stands."
        ),
        citations=_cites(
            d,
            [
                ("manifest.mechanism", "regime condition stated in advance"),
                ("gauntlet.regimes", "split consistent with the stated condition"),
            ],
        ),
    )


def _defend_catastrophic_loss(d: TributeDossier, charge: Charge) -> Optional[DefenseResponse]:
    """A pre-committed drawdown kill-criterion is a real, citable answer."""
    criteria = d.manifest.get("kill_criteria")
    if not isinstance(criteria, (list, tuple)):
        return None
    drawdown_limits = [
        item["live_dd_pct"]
        for item in criteria
        if isinstance(item, dict) and isinstance(item.get("live_dd_pct"), (int, float))
    ]
    if not drawdown_limits:
        return None
    limit = min(drawdown_limits)
    return DefenseResponse(
        charge_code=charge.code,
        status=ResponseStatus.MITIGATED,
        rebuttal=(
            f"The regime loss is real, but it is not a loss this tribute would have been "
            f"allowed to take: a {limit}% live drawdown kill criterion was pre-committed at "
            "entry, so live capital exits long before the backtested regime loss completes. "
            "The backtest figure is the unmanaged path, not the risk-managed one."
        ),
        citations=_cites(
            d,
            [
                ("manifest.kill_criteria", "drawdown limit pre-committed at entry"),
            ],
        ),
    )


def _defend_conditional_dsr(d: TributeDossier, charge: Charge) -> Optional[DefenseResponse]:
    dsr = d.gauntlet.dsr
    if dsr is None or dsr < DSR_ALIVE_BAR:
        return None
    return DefenseResponse(
        charge_code=charge.code,
        status=ResponseStatus.MITIGATED,
        rebuttal=(
            f"DSR={dsr:.3g} is inside the conditional band, which RULES §2 treats as alive "
            "and short of strong. The correct reading is 'more data', and SPEC §9 already "
            "has a destination for that — the Cryochamber with a data-volume predicate — "
            "rather than the Graveyard."
        ),
        citations=_cites(d, [("gauntlet.dsr", "inside the conditional band")]),
    )


def _defend_no_benchmark(d: TributeDossier, charge: Charge) -> Optional[DefenseResponse]:
    if d.gauntlet.beta_to_benchmark is None:
        return None
    return DefenseResponse(
        charge_code=charge.code,
        status=ResponseStatus.MITIGATED,
        rebuttal=(
            f"No benchmark Sharpe was filed, but the exposure question it exists to answer "
            f"was measured directly: beta to the benchmark is "
            f"{d.gauntlet.beta_to_benchmark:.3g}. The missing comparison is a reporting gap, "
            "not an unmeasured risk."
        ),
        citations=_cites(d, [("gauntlet.beta_to_benchmark", "exposure measured directly")]),
    )


def _defend_minor_cost_share(d: TributeDossier, charge: Charge) -> Optional[DefenseResponse]:
    costs = d.gauntlet.costs
    net = costs.net_edge_bps
    if net is None or net <= 0:
        return None
    if costs.slippage_model is None or "flat" in costs.slippage_model.lower():
        return None
    return DefenseResponse(
        charge_code=charge.code,
        status=ResponseStatus.MITIGATED,
        rebuttal=(
            f"The edge survives the cost model that was actually applied: {net:.3g} bps net, "
            f"measured under {costs.slippage_model!r} rather than an assumption. Sensitivity "
            "to the fee tier is a real constraint on where this can trade, and is the "
            "Cryochamber predicate SPEC §9 provides for; it is not evidence that the edge "
            "is absent."
        ),
        citations=_cites(
            d,
            [
                ("gauntlet.costs.gross_edge_bps", "before costs"),
                ("gauntlet.costs.cost_bps", "charged by the Arena cost model"),
                ("gauntlet.costs.slippage_model", "fill model actually used"),
            ],
        ),
    )


_STRATEGIES: dict = {
    "INSUFFICIENT_SAMPLE": _defend_sample_size,
    "SINGLE_REGIME_DEPENDENCE": _defend_regime_dependence,
    "CATASTROPHIC_REGIME_LOSS": _defend_catastrophic_loss,
    "DSR_BELOW_BAR": _defend_conditional_dsr,
    "NO_BENCHMARK_COMPARISON": _defend_no_benchmark,
    "EDGE_MOSTLY_CONSUMED_BY_COSTS": _defend_minor_cost_share,
}


# --- the honest default ------------------------------------------------------


def _default_response(dossier: TributeDossier, charge: Charge) -> DefenseResponse:
    """No exculpatory evidence in the record — say that, precisely.

    The two unresolved statuses are not interchangeable, and the difference is
    the whole point of ``Charge.rests_on_absence``: a charge built on a gap
    tells the author what work closes it, a charge built on a reported number
    tells them the number itself has to change.
    """
    if charge.rests_on_absence:
        return DefenseResponse(
            charge_code=charge.code,
            status=ResponseStatus.UNANSWERED,
            rebuttal=(
                "The record is silent on this. No evidence in the dossier answers the "
                "charge, and none can be constructed from what was filed — it is closed by "
                "producing the missing work ("
                + (charge.rule or "see the cited rule")
                + "), not by argument."
            ),
            citations=charge.citations,
        )
    return DefenseResponse(
        charge_code=charge.code,
        status=ResponseStatus.CONCEDED,
        rebuttal=(
            "Conceded on the evidence. The charge rests on what the tribute itself filed, "
            "and nothing else in the dossier weighs against it; answering this means "
            "changing the underlying fact, not re-reading the record."
        ),
        citations=charge.citations,
    )


def build_defense(
    dossier: TributeDossier, charges: Sequence[Charge]
) -> Tuple[DefenseResponse, ...]:
    """One response per charge, in the order the charges were filed."""
    responses: List[DefenseResponse] = []
    for charge in charges:
        strategy = _STRATEGIES.get(charge.code)
        response = strategy(dossier, charge) if strategy is not None else None
        responses.append(response or _default_response(dossier, charge))
    return tuple(responses)


def unresolved_material(
    charges: Sequence[Charge], responses: Sequence[DefenseResponse]
) -> Tuple[Charge, ...]:
    """Material charges the record does not answer (SPEC §8.7's blocking set)."""
    by_code = {r.charge_code: r for r in responses}
    return tuple(
        charge
        for charge in charges
        if charge.severity is Severity.MATERIAL
        and (
            charge.code not in by_code
            or by_code[charge.code].status in UNRESOLVED_STATUSES
        )
    )
