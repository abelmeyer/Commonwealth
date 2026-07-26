"""D1 crypto-perp recorder: cryptofeed -> canonical rows -> ArcticDB (SPEC §5).

Public surface. The pure, unit-tested core (schemas, normalize, buffer, gap)
imports without cryptofeed / arcticdb installed; the I/O edges (storage, feed)
import those lazily at run time.
"""
from . import gap, normalize, schemas  # noqa: F401  (pure core, always importable)
from .buffer import ChannelBuffer  # noqa: F401
from .config import RecorderConfig  # noqa: F401

__all__ = ["schemas", "normalize", "gap", "ChannelBuffer", "RecorderConfig"]
