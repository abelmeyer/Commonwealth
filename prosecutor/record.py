"""The filing: prosecution and defense as one structured, storable record.

SPEC §8 step 7 ends with "Both memos stored" and "unanswered material
objection → no graduation". This module is both halves of that: a frozen
record that serialises to JSON for the tribute row and renders to markdown for
the human memo, exposing ``unanswered_material_charges`` as the machine-
checkable form of the graduation bar.

**This record contains no verdict, and never will.** It reports what was
charged, what the record answers and what it does not. Whether the tribute
lives is ``gamemaker/verdict.py``'s call, against RULES §2 — the Prosecutor
would be marking its own homework, and a component that both argues and
decides ends up arguing for the decision it wants to make.

The filing is a return value. This package never writes it anywhere: the
caller persists it (Supabase is the system of record, SPEC §16), which keeps
the whole LLM-facing path free of storage, network and capital access.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from prosecutor.charges import Charge, Origin, Persona, Severity
from prosecutor.defense import DefenseResponse, unresolved_material
from prosecutor.dossier import Citation
from prosecutor.llm import DroppedClaim


def _citation_dicts(citations: Tuple[Citation, ...]) -> List[Dict[str, str]]:
    return [{"source": c.source, "value": c.value, "note": c.note} for c in citations]


@dataclass(frozen=True)
class ProsecutorFiling:
    """One tribute's prosecution + defense, as filed."""

    tribute_id: str
    tribute_name: str
    filed_at: str  # ISO-8601, supplied by an injected clock
    charges: Tuple[Charge, ...]
    responses: Tuple[DefenseResponse, ...]
    dropped_claims: Tuple[DroppedClaim, ...] = ()
    #: True only when a model was injected AND returned usable output. A model
    #: that was called and failed reads False here with the failure in
    #: ``llm_error`` — "we asked and got nothing" must not look like "a model
    #: reviewed this", which is the whole reason the field exists.
    llm_consulted: bool = False
    llm_error: str = ""
    dossier_digest: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "charges", tuple(self.charges))
        object.__setattr__(self, "responses", tuple(self.responses))
        object.__setattr__(self, "dropped_claims", tuple(self.dropped_claims))

    # --- the parts a caller acts on ------------------------------------------

    @property
    def material_charges(self) -> Tuple[Charge, ...]:
        return tuple(c for c in self.charges if c.severity is Severity.MATERIAL)

    @property
    def unanswered_material_charges(self) -> Tuple[Charge, ...]:
        """SPEC §8.7's blocking set. Input to the verdict, not a verdict."""
        return unresolved_material(self.charges, self.responses)

    @property
    def charge_codes(self) -> Tuple[str, ...]:
        return tuple(c.code for c in self.charges)

    def response_for(self, code: str) -> Optional[DefenseResponse]:
        for response in self.responses:
            if response.charge_code == code:
                return response
        return None

    def charges_by_persona(self, persona: Persona) -> Tuple[Charge, ...]:
        return tuple(c for c in self.charges if c.persona is persona)

    # --- serialisation --------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe record for the tribute row (Supabase, SPEC §16)."""
        return {
            "tribute_id": self.tribute_id,
            "tribute_name": self.tribute_name,
            "filed_at": self.filed_at,
            "llm_consulted": self.llm_consulted,
            "llm_error": self.llm_error,
            "charges": [
                {
                    "code": c.code,
                    "persona": c.persona.value,
                    "severity": c.severity.value,
                    "origin": c.origin.value,
                    "claim": c.claim,
                    "reasoning": c.reasoning,
                    "rule": c.rule,
                    "rests_on_absence": c.rests_on_absence,
                    "citations": _citation_dicts(c.citations),
                }
                for c in self.charges
            ],
            "defense": [
                {
                    "charge_code": r.charge_code,
                    "status": r.status.value,
                    "rebuttal": r.rebuttal,
                    "llm_addendum": r.llm_addendum,
                    "citations": _citation_dicts(r.citations),
                }
                for r in self.responses
            ],
            "dropped_llm_claims": [
                {"code": d.code, "reason": d.reason, "raw": d.raw}
                for d in self.dropped_claims
            ],
            "unanswered_material_charges": [c.code for c in self.unanswered_material_charges],
            "verdict": None,  # gamemaker/verdict.py owns this; never written here.
        }

    def to_markdown(self) -> str:
        """The stored memo (SPEC §8.7), prosecution then defense."""
        lines: List[str] = [
            f"# Prosecution — {self.tribute_id} ({self.tribute_name})",
            "",
            f"Filed {self.filed_at}. "
            f"{len(self.charges)} charge(s), {len(self.material_charges)} material. "
            f"LLM consulted: {'yes' if self.llm_consulted else 'no'}"
            + (f" (failed: {self.llm_error})" if self.llm_error else "")
            + ".",
            "",
            "No verdict is recorded here; RULES §2 is applied by `gamemaker/verdict.py`.",
            "",
        ]
        for persona in Persona:
            charges = self.charges_by_persona(persona)
            if not charges:
                continue
            lines.append(f"## The {persona.value.replace('_', ' ')}")
            lines.append("")
            for charge in charges:
                lines.append(
                    f"### {charge.code} — {charge.severity.value}"
                    + ("" if charge.origin is Origin.DETERMINISTIC else " (LLM)")
                )
                lines.append("")
                lines.append(charge.claim)
                lines.append("")
                if charge.reasoning:
                    lines.append(charge.reasoning)
                    lines.append("")
                if charge.rule:
                    lines.append(f"*Rule:* {charge.rule}")
                lines.append("*Evidence:* " + "; ".join(str(c) for c in charge.citations))
                lines.append("")
                response = self.response_for(charge.code)
                if response is not None:
                    lines.append(f"**Defense ({response.status.value}):** {response.rebuttal}")
                    if response.llm_addendum:
                        lines.append("")
                        lines.append(f"**Defense (further argument):** {response.llm_addendum}")
                    lines.append("")

        unanswered = self.unanswered_material_charges
        lines.append("## Unanswered material objections")
        lines.append("")
        if unanswered:
            lines.extend(f"- **{c.code}** — {c.claim}" for c in unanswered)
            lines.append("")
            lines.append(
                "SPEC §8.7: an unanswered material objection bars graduation until the "
                "tribute's author answers it in writing."
            )
        else:
            lines.append("None. Every material charge is answered by evidence in the record.")
        lines.append("")

        if self.dropped_claims:
            lines.append("## Discarded LLM claims")
            lines.append("")
            lines.extend(f"- `{d.code}`: {d.reason}" for d in self.dropped_claims)
            lines.append("")
        return "\n".join(lines)
