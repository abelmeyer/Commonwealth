"""The Prosecutor (SPEC §8 step 7) — assembles the case, files it, stops there.

Order of operations, and the reason for it:

1. Deterministic charges are built first, from the dossier alone
   (:mod:`prosecutor.charges`). This happens before any model is contacted,
   so the floor of the prosecution does not depend on one being reachable,
   cooperative, or unpersuaded.
2. If a client was injected, it is asked for the charges the mechanical
   checks cannot reach. Its output is validated against the dossier and
   *added*. If the call fails, the failure is recorded in the filing and the
   prosecution proceeds — a model outage must never quietly produce a clean
   record.
3. The defense is drafted from the record (:mod:`prosecutor.defense`), and
   the model may add prose to it but not change a single status.
4. A :class:`~prosecutor.record.ProsecutorFiling` is returned. Not written,
   not sent, not scored: ``gamemaker/verdict.py`` owns the verdict and the
   caller owns storage.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from prosecutor.charges import build_charges
from prosecutor.defense import DefenseResponse, build_defense
from prosecutor.dossier import TributeDossier
from prosecutor.llm import (
    DEFENSE_SYSTEM,
    PROSECUTOR_SYSTEM,
    DroppedClaim,
    LlmClient,
    MAX_LLM_CHARGES,
    defense_prompt,
    merge_llm_charges,
    parse_llm_charges,
    parse_llm_defense,
    prosecution_prompt,
)
from prosecutor.record import ProsecutorFiling

Clock = Callable[[], str]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(dossier: TributeDossier) -> Dict[str, Any]:
    """The headline numbers, copied into the filing so the memo is readable
    without re-opening the dossier."""
    g = dossier.gauntlet
    return {
        "n_trades": g.n_trades,
        "sharpe": g.sharpe,
        "dsr": g.dsr,
        "pbo": g.pbo,
        "plateau_passed": g.plateau_passed,
        "trials_at_entry": g.trials_at_entry,
        "regimes": [r.name for r in g.regimes],
        "net_edge_bps": g.costs.net_edge_bps,
        "backtest_window": [g.backtest_start, g.backtest_end],
    }


class Prosecutor:
    """Builds the case against one tribute. Holds no capital-facing state.

    ``client`` is any object with ``complete(prompt, *, system) -> str``; pass
    ``None`` (the default) to run the deterministic prosecution alone. This
    class never constructs a client itself — wiring a real model is a caller's
    decision, and the package ships only the scripted stand-in.
    """

    def __init__(
        self,
        client: Optional[LlmClient] = None,
        *,
        clock: Clock = utc_now_iso,
        max_llm_charges: int = MAX_LLM_CHARGES,
    ):
        self.client = client
        self.clock = clock
        self.max_llm_charges = max_llm_charges

    # --- the seam ------------------------------------------------------------

    def _ask(self, system: str, prompt: str) -> tuple:
        """Call the model, converting any failure into a recorded string.

        Broad by intention: whatever a transport raises — timeout, auth,
        parse, a client that does not honour the protocol — the prosecution
        must still be filed, with the failure visible in the record.
        """
        if self.client is None:
            return None, ""
        try:
            response = self.client.complete(prompt, system=system)
        except Exception as exc:  # noqa: BLE001 - see docstring
            return None, f"{type(exc).__name__}: {exc}"
        if not isinstance(response, str):
            return None, f"client returned {type(response).__name__}, expected str"
        return response, ""

    # --- the case ------------------------------------------------------------

    def charge(self, dossier: TributeDossier) -> tuple:
        """Deterministic charges, then any the model can support. Never fewer."""
        charges = build_charges(dossier)
        dropped: List[DroppedClaim] = []
        error = ""
        if self.client is not None:
            response, error = self._ask(
                PROSECUTOR_SYSTEM, prosecution_prompt(dossier, charges)
            )
            if response is not None:
                extra, dropped_claims = parse_llm_charges(
                    response,
                    dossier,
                    existing_codes=[c.code for c in charges],
                    max_charges=self.max_llm_charges,
                )
                dropped = list(dropped_claims)
                charges = merge_llm_charges(charges, extra)
        return charges, tuple(dropped), error

    def defend(self, dossier: TributeDossier, charges) -> tuple:
        """Deterministic defense, optionally with model prose appended."""
        responses = build_defense(dossier, charges)
        error = ""
        if self.client is not None:
            response, error = self._ask(DEFENSE_SYSTEM, defense_prompt(dossier, charges))
            if response is not None:
                addenda = parse_llm_defense(response, [c.code for c in charges])
                if addenda:
                    responses = tuple(
                        # status and citations are deterministic and stay that way;
                        # the model's contribution is stored beside them.
                        DefenseResponse(
                            charge_code=r.charge_code,
                            status=r.status,
                            rebuttal=r.rebuttal,
                            citations=r.citations,
                            llm_addendum=addenda.get(r.charge_code, ""),
                        )
                        for r in responses
                    )
        return responses, error

    def file(self, dossier: TributeDossier) -> ProsecutorFiling:
        """The full SPEC §8.7 filing for one tribute. Returns it; stores nothing."""
        charges, dropped, charge_error = self.charge(dossier)
        responses, defense_error = self.defend(dossier, charges)
        errors = [e for e in (charge_error, defense_error) if e]
        return ProsecutorFiling(
            tribute_id=dossier.tribute_id,
            tribute_name=dossier.name,
            filed_at=self.clock(),
            charges=charges,
            responses=responses,
            dropped_claims=dropped,
            llm_consulted=self.client is not None and not errors,
            llm_error="; ".join(dict.fromkeys(errors)),
            dossier_digest=_digest(dossier),
        )


def prosecute(
    dossier: TributeDossier,
    client: Optional[LlmClient] = None,
    *,
    clock: Clock = utc_now_iso,
) -> ProsecutorFiling:
    """One-call convenience wrapper around :class:`Prosecutor`."""
    return Prosecutor(client, clock=clock).file(dossier)
