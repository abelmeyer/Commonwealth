"""Named, independent random substreams — the reproducibility contract.

Every stochastic component of a stress path draws from its **own** substream,
derived from the scenario seed by name. Two consequences, both deliberate:

1. **Same seed ⇒ byte-identical paths.** The derivation is pure: the same
   ``(seed, name)`` pair always yields the same ``Generator`` state, on any
   machine, in any process, in any order. Nothing here touches global NumPy
   state and no substream is created lazily in a data-dependent way.
2. **Turning a component off does not move the others.** Setting the jump
   intensity to zero changes only the jump substreams; the diffusion draws are
   bit-for-bit what they were. That is what makes "a zero-jump configuration
   reduces to plain diffusion" an *exact* statement rather than a statistical
   one — see ``tests/stress/test_paths.py``.

The ids below are a wire format. **Never renumber an existing stream and never
reuse a retired id** — either would silently change every path ever generated
under a given seed, which is the one failure mode this module exists to
prevent. Add new components with new ids and leave the table alone (same rule
as ``observatory.metrics``).
"""
from __future__ import annotations

from typing import Dict, Tuple

import numpy as np

DIFFUSION = "diffusion"
"""Standard normals for the Brownian part, shape (n_paths, n_steps, n_assets)."""

REGIME = "regime"
"""Uniforms driving the vol-regime Markov chain, shape (n_paths, n_steps)."""

IDIO_JUMP_COUNTS = "idio_jump_counts"
"""Per-asset Poisson jump counts, shape (n_paths, n_steps, n_assets)."""

IDIO_JUMP_SIZES = "idio_jump_sizes"
"""Standard normals scaling per-asset jump sizes, same shape as the counts."""

SYSTEMIC_JUMP_COUNTS = "systemic_jump_counts"
"""Poisson counts of the market-wide jump, shape (n_paths, n_steps)."""

SYSTEMIC_JUMP_SIZES = "systemic_jump_sizes"
"""Standard normals scaling the market-wide jump size, shape (n_paths, n_steps)."""

FUNDING = "funding"
"""Standard normals for the funding-rate innovations, (n_paths, n_steps, n_assets)."""

_STREAM_IDS: Dict[str, int] = {
    DIFFUSION: 1,
    REGIME: 2,
    IDIO_JUMP_COUNTS: 3,
    IDIO_JUMP_SIZES: 4,
    SYSTEMIC_JUMP_COUNTS: 5,
    SYSTEMIC_JUMP_SIZES: 6,
    FUNDING: 7,
}

STREAM_NAMES: Tuple[str, ...] = tuple(_STREAM_IDS)


def substream(seed: int, name: str) -> np.random.Generator:
    """Return the generator for component ``name`` under scenario ``seed``.

    Uses ``SeedSequence(entropy=seed, spawn_key=(id,))`` — NumPy's documented
    mechanism for deriving statistically independent streams from one root.
    Independence here is a *property of the derivation*, not of draw order:
    callers may create the substreams in any order, or not at all.

    Raises ``KeyError`` for an unknown component name (a typo must not silently
    produce a valid-looking but unrelated stream) and ``ValueError`` for a
    negative seed.
    """
    if name not in _STREAM_IDS:
        raise KeyError(
            "unknown stress substream {!r}; known streams: {}".format(
                name, ", ".join(STREAM_NAMES)
            )
        )
    seed_int = int(seed)
    if seed_int < 0:
        raise ValueError("seed must be a non-negative integer, got {!r}".format(seed))
    return np.random.default_rng(
        np.random.SeedSequence(entropy=seed_int, spawn_key=(_STREAM_IDS[name],))
    )
