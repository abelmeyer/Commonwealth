"""Every way the Observatory's persistence layer refuses.

One base class so a caller can catch the package, and specific subclasses so
a caller that wants to distinguish "this record is malformed" from "you are
trying to revise a reading that was already written" can. Nothing here is
caught inside the package: a refusal is meant to reach the operator, because
every one of them means the regime series would otherwise have acquired a
fact that is not true — either about the world, or about *when we believed
it*, which for this series is the same thing.
"""
from __future__ import annotations


class ObservatoryError(Exception):
    """Base class for every refusal in ``observatory/``."""


class RegimeRecordError(ObservatoryError):
    """A persisted regime reading is malformed or internally inconsistent."""


class RegimeJournalError(ObservatoryError):
    """The append-only regime journal refused a write, or could not be read.

    Note the "or could not be read" half. A journal that cannot be parsed is
    not an empty journal: "nothing has been recorded" and "we could not look"
    are different facts (capitol/CONTRACT.md §3) and collapsing them is how a
    broken series comes to render as a quiet one.
    """


class RegimeReadingRevision(RegimeJournalError):
    """A reading already exists for this ``(as_of, known_ts)`` pair.

    A reading, once written, is never revised. Two records claiming different
    things about the same period *at the same instant of knowledge* is not a
    changed mind, it is a rewritten one — and once written the second record
    is indistinguishable from a legitimate one. If the engine later disagrees
    about a past period, that disagreement is a NEW record with a LATER
    ``known_ts``, and both readings stay on the record forever.
    """


class BackdatedRegimeReading(RegimeJournalError):
    """A reading whose ``known_ts`` precedes one already in the journal.

    Backdating is how a regime history gets curated without anybody writing
    anything provably false: the readings that make the system look
    prescient are easy to insert afterwards, and the ones that do not are
    easy to leave out. ``known_ts`` only ever moves forward, so the file's
    order *is* the order in which the system actually formed its beliefs.
    """
