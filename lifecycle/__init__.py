"""Tribute lifecycle: states, death taxonomy, Cryochamber, Warden, revival
(SPEC §9, RULES §5's regime-persistence readings feed the Warden's
predicates but this package owns none of the Observatory itself).

Scope, per CLAUDE.md's worker-session boundary for this track: the tribute
status state machine (``lifecycle.states``), the permanent-death vs
conditional-death taxonomy (``lifecycle.taxonomy``), the Cryochamber and
Graveyard record shapes (``lifecycle.cryo``, ``lifecycle.graveyard``),
revival-predicate evaluation (``lifecycle.predicates``), the Warden's
nightly pure function (``lifecycle.warden``), and revival accounting
(``lifecycle.revival``).

Explicitly OUT of scope (D-037 carve-out and CLAUDE.md hard invariants):
allocation, position sizing, capital, and any live-trading flag. Bench is
modelled here only as a status — this package contains no shadow-trading
execution logic.
"""
from lifecycle.cryo import CryoRecord
from lifecycle.graveyard import DeathRecord
from lifecycle.predicates import (
    DEFAULT_MAX_READING_AGE,
    MissingReadingError,
    PredicateEvaluator,
    ReadingsUnavailableError,
    ReadingSource,
    RegimeJournalReadings,
    RevivalPredicate,
    UnknownOperatorError,
    UnmeasurableReadingError,
    UnusableReadingError,
    evaluate_predicate,
    predicate_from_mapping,
)
from lifecycle.revival import (
    CryochamberReviver,
    RevivalError,
    RevivalResult,
    RevivalWindowNotConfigured,
    env_revival_window,
    revive,
    validate_revival_window,
)
from lifecycle.states import (
    STATUSES,
    TERMINAL_STATUSES,
    IllegalTransitionError,
    Transition,
    UnknownStatusError,
    is_legal_transition,
    legal_next_statuses,
    transition,
)
from lifecycle.taxonomy import (
    CRYOCHAMBER_CAUSES,
    GRAVEYARD_CAUSES,
    UnknownCauseError,
    validate_cryochamber_reason,
    validate_graveyard_cause,
)
from lifecycle.warden import (
    CryochamberError,
    CryochamberRegistry,
    CryoTribute,
    WardenVerdict,
    evaluate_cryo_record,
    warden_run,
)

__all__ = [
    "STATUSES",
    "TERMINAL_STATUSES",
    "IllegalTransitionError",
    "Transition",
    "UnknownStatusError",
    "is_legal_transition",
    "legal_next_statuses",
    "transition",
    "GRAVEYARD_CAUSES",
    "CRYOCHAMBER_CAUSES",
    "UnknownCauseError",
    "validate_graveyard_cause",
    "validate_cryochamber_reason",
    "RevivalPredicate",
    "UnknownOperatorError",
    "MissingReadingError",
    "UnmeasurableReadingError",
    "UnusableReadingError",
    "ReadingsUnavailableError",
    "ReadingSource",
    "RegimeJournalReadings",
    "PredicateEvaluator",
    "DEFAULT_MAX_READING_AGE",
    "evaluate_predicate",
    "predicate_from_mapping",
    "CryoRecord",
    "DeathRecord",
    "CryoTribute",
    "CryochamberError",
    "CryochamberRegistry",
    "WardenVerdict",
    "evaluate_cryo_record",
    "warden_run",
    "CryochamberReviver",
    "RevivalError",
    "RevivalWindowNotConfigured",
    "RevivalResult",
    "env_revival_window",
    "revive",
    "validate_revival_window",
]
