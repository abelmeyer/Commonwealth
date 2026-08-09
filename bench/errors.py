"""Every way this package refuses.

One base class so a caller can catch the package, and specific subclasses so a
caller that wants to distinguish "this record is malformed" from "this journal
already has that day" can. Nothing here is caught inside the package: a refusal
is meant to reach the operator, because every one of them means the shadow
record would otherwise have acquired a fact that is not true.
"""
from __future__ import annotations


class BenchError(Exception):
    """Base class for every refusal in ``bench/``."""


class ShadowRecordError(BenchError):
    """A daily shadow record is malformed or internally inconsistent."""


class ShadowJournalError(BenchError):
    """The append-only daily journal refused a write or could not be read."""


class DuplicateShadowDay(ShadowJournalError):
    """A record already exists for this ``(tribute_id, date)``.

    Re-running a day and appending a second record for it would double-count
    that day in every statistic computed from the journal, and would do it
    silently — the second record looks exactly like a legitimate one. A day is
    written once.
    """


class OutOfOrderShadowDay(ShadowJournalError):
    """A record dated at or before this tribute's latest recorded day.

    Back-filling a day into a shadow record is how a record gets curated: the
    days that flatter the tribute are easy to reconstruct later, the days that
    do not are easy to forget. The journal only ever moves forward.
    """


class BenchConfigurationError(BenchError):
    """The shadow stack was wired in a way that would produce a false record.

    Raised at construction, never mid-run — a runner that discovered its
    position book was not the adapter's after a hundred fills would already
    have written a hundred wrong numbers.
    """


class ShadowLookaheadError(BenchError):
    """A strategy asked to trade on information it could not have had.

    Raised, never counted, and never clamped: an order stamped later than the
    event that produced it is a strategy decided on the future, and every other
    number in the shadow record becomes meaningless once one order was placed
    that way. CLAUDE.md treats confirmed lookahead as permanent death, not as a
    data-quality note, so the run stops rather than producing a record that
    would be read as evidence.
    """


class ShadowPerformanceError(BenchError):
    """A set of daily records cannot be summarised honestly."""


class ExitPolicyError(BenchError):
    """An exit policy is missing, incomplete, or self-contradictory."""


class ExitProposalError(BenchError):
    """A proposed Bench exit is not one the lifecycle or the taxonomy allows."""
