"""Errors the Chronicle raises rather than papering over.

RULES §7 says every judged tribute is reported — alive, cryo, or dead. A
research log that quietly renders four tributes when it was handed five has
broken that rule in the only way that matters, and it has done it invisibly:
the artifact still looks complete, because a missing row leaves no hole.

So every discrepancy this package can detect between what it was given and
what it produced is an exception, not a warning and not a log line. The
Chronicle is generated offline, in a build step a human runs (``paper.build``,
``chronicle.generator.write``); the cost of raising is a build that stops and
names the bad row, and the cost of not raising is a published document with a
death missing from it.
"""
from __future__ import annotations


class ChronicleError(Exception):
    """Base class for every error this package raises."""


class ChronicleReconciliationError(ChronicleError):
    """Source rows and rendered output disagree about how much there is.

    Raised when the count (or the identity) of what went in does not match
    what came out: a duplicate tribute id whose page would overwrite another's,
    an entry with no page, a death missing from the kill list.
    """


class ChronicleReadError(ChronicleError):
    """The source could not be read completely, or completeness is unprovable.

    Raised by :mod:`chronicle.reader` when pagination cannot be trusted — a
    client that ignores ``.range()`` returns a truncated table that looks
    exactly like a small one, which is the silent-omission failure this
    package exists to refuse.
    """
