"""The Prosecutor — the strongest case against a tribute (SPEC §8 step 7).

Before anyone gets attached to a result, this package argues that it is luck,
leakage or overfitting, from the three personas SPEC §8.7 names — the
statistician, the microstructure trader, the macro skeptic — and then drafts
the strongest defense the record actually supports. Both memos are filed as
one structured :class:`~prosecutor.record.ProsecutorFiling`.

    from prosecutor import Prosecutor, TributeDossier, GauntletReport

    dossier = TributeDossier(tribute_id="T-0042", manifest=frontmatter,
                             gauntlet=GauntletReport(n_trades=812, dsr=0.91, ...))
    filing = Prosecutor().file(dossier)          # no LLM: the deterministic floor
    filing = Prosecutor(client).file(dossier)    # + whatever a model can support

    filing.unanswered_material_charges           # SPEC §8.7's blocking set
    filing.to_markdown()                         # the stored memo
    filing.to_dict()                             # the stored row

Three invariants hold this package together:

**No verdict.** The filing reports what was charged and what the record
answers. ``gamemaker/verdict.py`` applies RULES §2 and decides. An advocate
that also decides argues toward the decision it prefers.

**The prosecution is not decorative.** Every objection reachable from the
numbers is filed by code in :mod:`prosecutor.charges`, before any model is
called. An injected LLM can add charges and sharpen prose; it cannot remove
one, lower a severity, change a defense status, or cite a number that is not
in the dossier. If the model is down, the prosecution is filed anyway with
the failure recorded. A prosecutor that cannot fail a bad tribute is worse
than none.

**No reach.** The one outbound seam is ``complete(prompt) -> str``, injected
by the caller (CLAUDE.md: LLM components have zero write access to orders,
allocations or risk config; SPEC §17). This package opens no file, makes no
network call, imports nothing from the execution, risk or allocation path,
and returns its filing rather than storing it — persistence is the caller's,
and so is capital.
"""
from prosecutor.charges import (
    Charge,
    DETECTORS,
    Origin,
    Persona,
    Severity,
    build_charges,
)
from prosecutor.defense import (
    DefenseResponse,
    ResponseStatus,
    UNRESOLVED_STATUSES,
    build_defense,
    unresolved_material,
)
from prosecutor.dossier import (
    AuditFinding,
    Citation,
    CostReport,
    GauntletReport,
    RegimeResult,
    TributeDossier,
    cite,
    try_cite,
)
from prosecutor.llm import (
    DroppedClaim,
    LlmClient,
    RaisingLlmClient,
    ScriptedLlmClient,
    defense_prompt,
    merge_llm_charges,
    parse_llm_charges,
    parse_llm_defense,
    prosecution_prompt,
)
from prosecutor.prosecutor import Prosecutor, prosecute
from prosecutor.record import ProsecutorFiling

__all__ = [
    "AuditFinding",
    "Charge",
    "Citation",
    "CostReport",
    "DETECTORS",
    "DefenseResponse",
    "DroppedClaim",
    "GauntletReport",
    "LlmClient",
    "Origin",
    "Persona",
    "Prosecutor",
    "ProsecutorFiling",
    "RaisingLlmClient",
    "RegimeResult",
    "ResponseStatus",
    "ScriptedLlmClient",
    "Severity",
    "TributeDossier",
    "UNRESOLVED_STATUSES",
    "build_charges",
    "build_defense",
    "cite",
    "defense_prompt",
    "merge_llm_charges",
    "parse_llm_charges",
    "parse_llm_defense",
    "prosecute",
    "prosecution_prompt",
    "try_cite",
    "unresolved_material",
]
