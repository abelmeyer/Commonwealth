"""Point-in-time loaders over the recorded Cornucopia (SPEC §5, Track F).

Everything in this package reads by ``known_ts`` — the honest clock — never by
``event_ts`` alone (the two-timestamp rule). These loaders are the data access
layer the lookahead audit suite (tests/lookahead/) exercises: the audits are
only as real as the loaders they run against, so this package is deliberately
small, defensive, and fully unit-tested against synthetic data.

Public surface:

* ``MemoryStore`` / ``TapeStore`` / ``ArcticStore`` — storage backends (store.py).
* ``PITLoader`` — window loads per channel, keyed on ``known_ts``, with a
  two-timestamp leak guard (pit.py).
* ``PITUniverse`` / ``Listing`` — survivorship-safe ``universe(asof)`` that
  includes since-delisted names (universe.py).
* ``features`` — reference PIT features, forward-return labels, IC (features.py).
"""
from .pit import PITLoader, PITViolation, find_leaks
from .store import ArcticStore, MemoryStore, TapeStore
from .universe import Listing, PITUniverse

__all__ = [
    "ArcticStore",
    "Listing",
    "MemoryStore",
    "PITLoader",
    "PITUniverse",
    "PITViolation",
    "TapeStore",
    "find_leaks",
]
