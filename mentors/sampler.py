"""Drawing structured candidates from the SPEC §10 grammar.

``mentors/grammar.py`` VALIDATES a hypothesis once one exists; nothing in
this repo produced one. This module is the other half: a deterministic,
seedable sampler over the grammar's product space (signal family × universe
× horizon × conditioning variable × sizing scheme) whose every output is
re-checked by ``validate_hypothesis`` before it leaves the module.

Why determinism is load-bearing, not a nicety
---------------------------------------------
Every candidate that becomes a tribute spends a trial from a counter that
can never be decremented (RULES §2: DSR is computed with N = the full trial
count). "Which candidates did we consider, in what order, from what seed"
must therefore be reconstructible from a record, not from a memory of a
process that has since exited. :meth:`GrammarSampler.record` returns exactly
that record — seed, space fingerprint, seen fingerprint, mode, and the
ordered keys actually emitted — as plain data the caller can log.

The exhaustive/random crossover rule (stated, not implicit)
-----------------------------------------------------------
If the space has **at most ``exhaustive_max`` cells (default
``EXHAUSTIVE_MAX_CELLS`` = 10,000)**, the sampler ENUMERATES it in
lexicographic order over the canonical axis order (family, universe,
horizon, conditioning variable, sizing scheme), consuming no randomness at
all: the seed does not affect the output in this mode, and the whole space
is covered exactly once across successive batches. Above that, it draws
distinct indices from a seeded RNG — sampling **without replacement**, never
with. Both branches emit any given cell at most once for the life of the
sampler.

The threshold is where "materialise and order the whole thing" stops being
free: a cell is a 5-tuple of short strings, so 10,000 of them are a couple
of megabytes and instant to walk, and a space that small is one a weekly
cap of K≈5 draws will actually exhaust, making guaranteed coverage worth
more than randomisation. Beyond it, coverage is hopeless anyway, so the
question changes from "cover it" to "sample it without bias" — and the
index-decoding trick below samples a 10^9-cell space with the same memory
as a 10-cell one. Drawing with replacement is never correct here in either
regime: two draws of the same cell are one idea counted twice, which would
inflate apparent breadth exactly where breadth is the thing being measured.

Deduplication
-------------
A cell already represented by a registered or drafted tribute is not
re-emitted as new. Two levels, because the SPEC §7 manifest does not record
the conditioning variable:

* **exact** — the full 5-axis key, available from a ``Hypothesis`` the
  caller already has, or from a manifest that happens to carry a
  ``conditioning_variable`` frontmatter key;
* **projected** — the 4 axes a manifest always records (family, universe,
  horizon, sizing). A manifest matching on those blocks the whole
  conditioning-variable row. That is deliberately conservative: proposing
  the same family/universe/horizon/sizing with a different conditioning
  variable is a variation on an idea already in flight, which is the
  grammar-mining the SPEC §10 rate limit exists to stop.

:func:`seen_from_manifests` reads that through the seam that already exists
(``tools.lint_manifests.parse_frontmatter``, the same parser ``intake``
uses) and reports what it could not read rather than silently skipping it.
No persistence layer is invented here: if a caller knows about tributes
that are not on disk, it passes them in as a ``seen`` argument.

Note for whoever wires this: the manifests committed today use universe and
sizing values that predate the grammar's controlled vocabularies
(``d1_perps_pending_kraken_derivatives_connector``,
``fixed_units_per_leg_draft_v1``), so their projections match no cell in the
default space and dedup against them is currently vacuous. That is a fact
about those manifests, not a bug here — it starts to bite the moment
grammar-drawn candidates are drafted, and it is the reason the reader
reports what it read.

What this module refuses to decide
----------------------------------
The sampler picks grammar coordinates. It does NOT invent the fields the
grammar leaves to the researcher — predicted sign, entry/exit rules, kill
criteria — because those are pre-registered claims, not axes.
:func:`scaffold_dresser` will fill them in from explicit arguments the
caller must type out (there is no default sign and no default kill
criterion anywhere in this file), and its rule text is labelled SCAFFOLD in
the manifest so a human reviewing the draft can see it was templated.

Nothing here calls an LLM, opens a socket, mints an id, registers anything,
or writes a file — the only I/O is *reading* manifests in
:func:`seen_from_manifests`. A Mentor drafts; it never registers
(``tests/mentors/test_no_registration.py``).

Not wired into production: ``flows.mentor_flow.default_dependencies`` still
ships its ``_NotBuilt`` placeholder for ``candidate_source``. Pointing a
live Mentor loop at a sampler — and ratifying the default axis
vocabularies below — is a human decision (CLAUDE.md), taken deliberately
with a DECISIONS.md entry, not a side effect of this module existing.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence, Tuple

from tools.lint_manifests import FAMILIES, ManifestError, parse_frontmatter

from mentors.errors import GrammarRejected
from mentors.grammar import (
    SIZING_SCHEMES,
    UNIVERSE_DISTRICTS,
    Hypothesis,
    validate_hypothesis,
)

# --- default axis vocabularies ----------------------------------------------
#
# The grammar validates horizons by PATTERN (any ``<int><m|h|d|w>``) and
# accepts any non-empty conditioning variable, so those two axes are
# infinite as far as the validator is concerned. A sampler cannot enumerate
# an infinite axis, so it pins a finite, ordered vocabulary. These are
# defaults on :class:`AxisSpace`, not law: they are data, and a caller may
# narrow or replace them. Which conditioning variables a Mentor is allowed
# to propose is a methodological choice and belongs in DECISIONS.md before
# any real run — see the module docstring.

DEFAULT_HORIZONS: "Tuple[str, ...]" = ("5m", "15m", "1h", "4h", "8h", "1d", "3d", "1w")

DEFAULT_CONDITIONING_VARIABLES: "Tuple[str, ...]" = (
    "unconditional",  # the no-conditioning control: the plain signal, on purpose
    "funding_rate_percentile",
    "realized_vol_percentile",
    "trailing_volume_percentile",
    "open_interest_change",
    "liquidation_intensity",
    "quoted_spread_percentile",
    "book_depth_imbalance",
    "time_since_scheduled_event",
    "market_cap_decile",
)

#: Spaces with at most this many cells are enumerated, not sampled. See the
#: module docstring for the reasoning behind the number.
EXHAUSTIVE_MAX_CELLS = 10_000

#: The canonical axis order. Everything ordered in this module — enumeration,
#: index decoding, structural keys, fingerprints — uses it, in SPEC §10's
#: own listing order.
AXIS_ORDER: "Tuple[str, ...]" = (
    "signal_family",
    "universe",
    "horizon",
    "conditioning_variable",
    "sizing_scheme",
)

#: The subset of :data:`AXIS_ORDER` a SPEC §7 manifest always records. The
#: conditioning variable is absent from the manifest schema, which is why
#: manifest-derived dedup is a projection rather than an exact key.
MANIFEST_AXES: "Tuple[str, ...]" = ("signal_family", "universe", "horizon", "sizing_scheme")

StructuralKey = Tuple[str, ...]


# --- cells ------------------------------------------------------------------


@dataclass(frozen=True)
class GrammarCell:
    """One point in the grammar's product space: the five SPEC §10 axes.

    A cell is not yet a :class:`~mentors.grammar.Hypothesis` — it carries no
    predicted sign, no rules and no kill criteria, because those are claims
    a researcher makes, not coordinates a sampler picks.
    """

    signal_family: str
    universe: str
    horizon: str
    conditioning_variable: str
    sizing_scheme: str

    @property
    def key(self) -> StructuralKey:
        """The exact 5-axis structural key."""
        return tuple(getattr(self, axis) for axis in AXIS_ORDER)

    @property
    def projection(self) -> StructuralKey:
        """The 4-axis key recoverable from a SPEC §7 manifest."""
        return tuple(getattr(self, axis) for axis in MANIFEST_AXES)


def structural_key(hypothesis: Hypothesis) -> StructuralKey:
    """The exact 5-axis key of an existing hypothesis.

    Deliberately excludes ``predicted_sign``: proposing both signs of one
    structure is two shots at a single idea, and would spend two trials to
    guarantee that one of them "works". Sign is a claim about a cell, not a
    coordinate of it.
    """
    return tuple(getattr(hypothesis, axis) for axis in AXIS_ORDER)


def projected_key(hypothesis: Hypothesis) -> StructuralKey:
    """The manifest-recoverable projection of a hypothesis's key."""
    return tuple(getattr(hypothesis, axis) for axis in MANIFEST_AXES)


def default_candidate_name(cell: GrammarCell) -> str:
    """A deterministic ``lower_snake_case`` name encoding the whole cell.

    Same cell ⇒ same name, in any process, so a drafted manifest's ``name``
    is itself a readable record of which grammar coordinates produced it.
    """
    return "_".join(
        (
            cell.signal_family,
            cell.conditioning_variable,
            cell.universe,
            cell.horizon,
            cell.sizing_scheme,
        )
    )


# --- the product space ------------------------------------------------------

_PROBE = Hypothesis(
    name="probe",
    signal_family=sorted(FAMILIES)[0],
    universe=sorted(UNIVERSE_DISTRICTS)[0],
    horizon="1d",
    conditioning_variable="probe",
    sizing_scheme=sorted(SIZING_SCHEMES)[0],
    predicted_sign="positive",
    entry_rules="probe",
    exit_rules="probe",
    kill_criteria=({"probe": 0},),
)


def _axis_errors(axis: str, value: Any) -> "list[str]":
    """Grammar errors for ONE axis value, judged by the real validator.

    Checking a candidate axis value with ``validate_hypothesis`` itself —
    rather than a second copy of its rules — is what makes it impossible for
    this module to admit a value the validator would later reject.
    """
    probe = replace(_PROBE, **{axis: value})
    return [error for error in validate_hypothesis(probe) if error.startswith(axis)]


def _canonical_axis(axis: str, values: Iterable[str]) -> "Tuple[str, ...]":
    ordered = tuple(sorted(set(values)))
    if not ordered:
        raise ValueError(f"axis {axis!r} is empty; a product space needs at least one value per axis")
    errors = [error for value in ordered for error in _axis_errors(axis, value)]
    if errors:
        raise GrammarRejected(errors)
    return ordered


@dataclass(frozen=True)
class AxisSpace:
    """The finite product space a sampler draws from.

    Each axis is canonicalised (deduplicated and sorted) at construction, so
    the enumeration order — and the fingerprint — are functions of the SET of
    values, never of the order a caller happened to pass them in. Every value
    is checked against :func:`~mentors.grammar.validate_hypothesis` here, so a
    space that constructs cannot produce a candidate the validator rejects on
    a grammar axis.

    Sorting is lexicographic over the axis strings, deliberately not semantic:
    horizons order ``15m, 1d, 1h, 1w, 3d, 4h, 5m, 8h``, not shortest-first.
    Enumeration order is an arbitrary-but-fixed convention whose only job is
    to be the same every time; reading duration priority into it would be
    reading a claim into a coin flip.
    """

    signal_families: "Tuple[str, ...]" = tuple(sorted(FAMILIES))
    universes: "Tuple[str, ...]" = tuple(sorted(UNIVERSE_DISTRICTS))
    horizons: "Tuple[str, ...]" = DEFAULT_HORIZONS
    conditioning_variables: "Tuple[str, ...]" = DEFAULT_CONDITIONING_VARIABLES
    sizing_schemes: "Tuple[str, ...]" = tuple(sorted(SIZING_SCHEMES))

    def __post_init__(self) -> None:
        for axis, attribute in zip(AXIS_ORDER, _AXIS_ATTRIBUTES):
            object.__setattr__(
                self, attribute, _canonical_axis(axis, getattr(self, attribute))
            )

    @property
    def axes(self) -> "Tuple[Tuple[str, ...], ...]":
        """Every axis's values, in :data:`AXIS_ORDER` (most significant first)."""
        return tuple(getattr(self, attribute) for attribute in _AXIS_ATTRIBUTES)

    @property
    def size(self) -> int:
        total = 1
        for values in self.axes:
            total *= len(values)
        return total

    def cell_at(self, index: int) -> GrammarCell:
        """The cell at ``index`` in lexicographic order over :data:`AXIS_ORDER`.

        A bijection between ``range(size)`` and the space (mixed-radix
        decoding, first axis most significant). It is what lets the sampled
        branch draw from a space far too large to materialise: only the
        drawn indices are ever turned into cells.
        """
        if not 0 <= index < self.size:
            raise IndexError(f"index {index} out of range for a space of {self.size} cells")
        digits: "list[str]" = []
        remainder = index
        for values in reversed(self.axes):
            remainder, digit = divmod(remainder, len(values))
            digits.append(values[digit])
        return GrammarCell(*reversed(digits))

    def __iter__(self) -> "Iterator[GrammarCell]":
        for index in range(self.size):
            yield self.cell_at(index)

    def index_of(self, cell: GrammarCell) -> int:
        """Inverse of :meth:`cell_at`. Raises if ``cell`` is not in the space."""
        index = 0
        for axis, values in zip(AXIS_ORDER, self.axes):
            value = getattr(cell, axis)
            if value not in values:
                raise ValueError(f"{axis}={value!r} is not in this space")
            index = index * len(values) + values.index(value)
        return index

    def fingerprint(self) -> str:
        """A stable digest of the space. Two spaces with the same values have
        the same fingerprint in any process (``hashlib``, never the salted
        builtin ``hash``), which is what makes a recorded seed replayable."""
        return _digest({axis: list(values) for axis, values in zip(AXIS_ORDER, self.axes)})


_AXIS_ATTRIBUTES: "Tuple[str, ...]" = (
    "signal_families",
    "universes",
    "horizons",
    "conditioning_variables",
    "sizing_schemes",
)


def _digest(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.blake2b(encoded, digest_size=16).hexdigest()


# --- what the sampler will not invent ---------------------------------------


@dataclass(frozen=True)
class Dressing:
    """The non-axis fields a cell needs to become a :class:`Hypothesis`.

    Every one of these is a pre-registered claim (RULES §4) rather than a
    grammar coordinate, which is why a sampler never picks them itself.
    """

    predicted_sign: str
    entry_rules: str
    exit_rules: str
    kill_criteria: "Sequence[Mapping[str, Any]]"
    name: Optional[str] = None


#: A caller-supplied function turning one cell into its non-axis fields.
Dresser = Callable[[GrammarCell], Dressing]

SCAFFOLD_MARKER = "SCAFFOLD"


def scaffold_dresser(
    *,
    predicted_sign: str,
    kill_criteria: "Sequence[Mapping[str, Any]]",
    name_for: Callable[[GrammarCell], str] = default_candidate_name,
) -> Dresser:
    """A :data:`Dresser` that templates entry/exit rules from the cell.

    Both ``predicted_sign`` and ``kill_criteria`` are keyword-only and
    REQUIRED — this module has no default sign and no default kill criterion
    anywhere, because a default would be an unowned pre-registered claim
    riding into a manifest on the back of a coordinate choice. The rule text
    it produces is prefixed ``SCAFFOLD`` so a human reading the drafted
    manifest can see at a glance that it was templated from the grammar and
    still needs a researcher's rule.
    """
    if not isinstance(predicted_sign, str) or not predicted_sign.strip():
        raise ValueError("predicted_sign must be a non-empty string (SPEC §7 enum)")
    if not kill_criteria:
        raise ValueError(
            "kill_criteria must be a non-empty, pre-committed list (CLAUDE.md/SPEC §7)"
        )
    frozen_criteria = tuple(dict(criterion) for criterion in kill_criteria)

    def dress(cell: GrammarCell) -> Dressing:
        if cell.conditioning_variable == "unconditional":
            condition = f"take the {cell.signal_family} signal unconditionally"
        else:
            condition = (
                f"take the {cell.signal_family} signal only in the top decile of "
                f"{cell.conditioning_variable} over its trailing distribution"
            )
        return Dressing(
            predicted_sign=predicted_sign,
            entry_rules=(
                f"{SCAFFOLD_MARKER} (templated from the grammar, not a researched rule): "
                f"across {cell.universe}, {condition}; hold for {cell.horizon}; "
                f"size per {cell.sizing_scheme}."
            ),
            exit_rules=(
                f"{SCAFFOLD_MARKER} (templated from the grammar, not a researched rule): "
                f"exit after one {cell.horizon} holding period, or earlier if the entry "
                f"condition no longer holds."
            ),
            kill_criteria=frozen_criteria,
            name=name_for(cell),
        )

    return dress


# --- what already exists ----------------------------------------------------


@dataclass(frozen=True)
class SeenTributes:
    """Structures already registered or drafted, so they are not re-proposed.

    Two levels — exact 5-axis keys and 4-axis manifest projections — for the
    reason given in the module docstring. Plain immutable data: this class
    reads nothing on its own and persists nothing.
    """

    keys: "frozenset[StructuralKey]" = frozenset()
    projections: "frozenset[StructuralKey]" = frozenset()
    unreadable: "Tuple[Tuple[str, str], ...]" = ()

    def blocks(self, cell: GrammarCell) -> bool:
        return cell.key in self.keys or cell.projection in self.projections

    def combined_with(self, other: "SeenTributes") -> "SeenTributes":
        return SeenTributes(
            keys=self.keys | other.keys,
            projections=self.projections | other.projections,
            unreadable=self.unreadable + other.unreadable,
        )

    def fingerprint(self) -> str:
        return _digest(
            {
                "keys": sorted(list(key) for key in self.keys),
                "projections": sorted(list(key) for key in self.projections),
            }
        )


def seen_from_hypotheses(hypotheses: "Iterable[Hypothesis]") -> SeenTributes:
    """Both key levels for hypotheses the caller already holds in memory."""
    materialised = list(hypotheses)
    return SeenTributes(
        keys=frozenset(structural_key(h) for h in materialised),
        projections=frozenset(projected_key(h) for h in materialised),
    )


def _axes_from_frontmatter(data: "Mapping[str, Any]") -> "Optional[dict[str, str]]":
    axes = {
        "signal_family": data.get("family"),
        "universe": data.get("universe"),
        "horizon": data.get("horizon"),
        "sizing_scheme": data.get("sizing"),
    }
    if any(not isinstance(value, str) or not value.strip() for value in axes.values()):
        return None
    return {axis: value.strip() for axis, value in axes.items()}  # type: ignore[union-attr]


def seen_from_manifests(paths: "Iterable[str | Path]") -> SeenTributes:
    """Read committed manifests and drafts through the parser ``intake`` uses.

    ``paths`` may name files or directories (directories are walked for
    ``*.md``). A path that does not exist, a file that is not a parseable
    manifest, and one missing an axis are each reported in
    :attr:`SeenTributes.unreadable` with a reason rather than dropped quietly
    — "we deduplicated against nothing" is precisely the failure that would
    silently re-propose an idea already in flight, and a mistyped drafts
    directory is the cheapest way to cause it.

    A manifest that happens to carry a ``conditioning_variable`` frontmatter
    key (the SPEC §7 schema does not require one, and the linter permits
    extra keys) also contributes an exact 5-axis key; without it, only the
    4-axis projection is recoverable.
    """
    keys: "set[StructuralKey]" = set()
    projections: "set[StructuralKey]" = set()
    files, missing = _manifest_files(paths)
    unreadable: "list[Tuple[str, str]]" = [
        (str(path), "path does not exist") for path in missing
    ]

    for path in files:
        try:
            data = parse_frontmatter(path.read_text(encoding="utf-8"))
        except ManifestError as exc:
            unreadable.append((str(path), f"not a parseable manifest: {exc}"))
            continue
        except OSError as exc:
            unreadable.append((str(path), f"unreadable file: {exc}"))
            continue

        axes = _axes_from_frontmatter(data)
        if axes is None:
            unreadable.append((str(path), "frontmatter is missing family/universe/horizon/sizing"))
            continue

        projections.add(tuple(axes[axis] for axis in MANIFEST_AXES))
        conditioning = data.get("conditioning_variable")
        if isinstance(conditioning, str) and conditioning.strip():
            full = dict(axes)
            full["conditioning_variable"] = conditioning.strip()
            keys.add(tuple(full[axis] for axis in AXIS_ORDER))

    return SeenTributes(
        keys=frozenset(keys),
        projections=frozenset(projections),
        unreadable=tuple(sorted(unreadable)),
    )


def _manifest_files(paths: "Iterable[str | Path]") -> "Tuple[list[Path], list[Path]]":
    """``(files to read, paths that are not there)``."""
    files: "list[Path]" = []
    missing: "list[Path]" = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(path.rglob("*.md")))
        elif path.exists():
            files.append(path)
        else:
            missing.append(path)
    return sorted(set(files)), sorted(set(missing))


# --- the record -------------------------------------------------------------


@dataclass(frozen=True)
class SamplerRecord:
    """Everything needed to replay a draw, as plain loggable data.

    Not a log line and not a file: this module writes nothing. The caller
    (a flow, a notebook) decides where a record goes.
    """

    seed: int
    mode: str  # "exhaustive" | "sampled"
    space_size: int
    exhaustive_max: int
    space_fingerprint: str
    seen_fingerprint: str
    emitted: "Tuple[StructuralKey, ...]" = ()

    def as_dict(self) -> "dict[str, Any]":
        return {
            "seed": self.seed,
            "mode": self.mode,
            "space_size": self.space_size,
            "exhaustive_max": self.exhaustive_max,
            "space_fingerprint": self.space_fingerprint,
            "seen_fingerprint": self.seen_fingerprint,
            "emitted": [list(key) for key in self.emitted],
        }


# --- the sampler ------------------------------------------------------------


@dataclass
class GrammarSampler:
    """A ``flows.contracts.CandidateSource`` over the SPEC §10 grammar.

    Satisfies that Protocol structurally (``next_batch(limit) -> Iterable``)
    without importing ``flows`` — ``mentors/`` depends on nothing upstream of
    it, and the flow layer duck-types.

    Guarantees, each pinned by a test in ``tests/mentors/test_sampler.py``:

    * **Reproducible.** Same seed and same space ⇒ the same underlying draw
      sequence, in this process or another. The emitted subsequence is that
      draw sequence with blocked cells removed, so a full replay needs the
      seen set too — which is why :meth:`record` carries its fingerprint.
    * **No replacement.** A cell is emitted at most once for the life of the
      sampler, across as many ``next_batch`` calls as the caller makes.
    * **Deduplicated.** A cell already in ``seen`` is never emitted.
    * **Validator-accepted.** Every emitted candidate has been through
      ``validate_hypothesis``; a dresser that produces an invalid one raises
      :class:`~mentors.errors.GrammarRejected` here instead of shipping a
      candidate the draft pipeline would reject downstream.
    """

    space: AxisSpace
    dress: Dresser
    seed: int = 0
    seen: SeenTributes = SeenTributes()
    exhaustive_max: int = EXHAUSTIVE_MAX_CELLS

    _cursor: int = field(default=0, init=False, repr=False)
    _drawn: "set[int]" = field(default_factory=set, init=False, repr=False)
    _emitted: "list[StructuralKey]" = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        if not callable(self.dress):
            raise TypeError("dress must be a callable taking a GrammarCell (see scaffold_dresser)")
        if self.exhaustive_max < 0:
            raise ValueError("exhaustive_max must be non-negative")
        self._rng = random.Random(self._derived_seed())

    # -- introspection --------------------------------------------------

    def _derived_seed(self) -> int:
        """Seed the RNG from (seed, space) only — deliberately NOT from the
        seen set, so growing the seen set filters the draw sequence rather
        than replacing it wholesale."""
        material = f"{self.seed}|{self.space.fingerprint()}".encode("utf-8")
        return int.from_bytes(hashlib.blake2b(material, digest_size=8).digest(), "big")

    @property
    def mode(self) -> str:
        """``"exhaustive"`` or ``"sampled"`` — the crossover rule, applied."""
        return "exhaustive" if self.space.size <= self.exhaustive_max else "sampled"

    @property
    def exhausted(self) -> bool:
        if self.mode == "exhaustive":
            return self._cursor >= self.space.size
        return len(self._drawn) >= self.space.size

    @property
    def emitted_keys(self) -> "Tuple[StructuralKey, ...]":
        return tuple(self._emitted)

    def record(self) -> SamplerRecord:
        return SamplerRecord(
            seed=self.seed,
            mode=self.mode,
            space_size=self.space.size,
            exhaustive_max=self.exhaustive_max,
            space_fingerprint=self.space.fingerprint(),
            seen_fingerprint=self.seen.fingerprint(),
            emitted=self.emitted_keys,
        )

    # -- drawing --------------------------------------------------------

    def next_batch(self, limit: int) -> "Tuple[Hypothesis, ...]":
        """Up to ``limit`` fresh candidates. Fewer (possibly none) when the
        space is exhausted or everything left is blocked — never a repeat,
        and never a filler candidate to pad the count.
        """
        if limit is None or limit <= 0:
            return ()
        drawer = self._next_cell_exhaustive if self.mode == "exhaustive" else self._next_cell_sampled
        candidates: "list[Hypothesis]" = []
        while len(candidates) < limit:
            cell = drawer()
            if cell is None:
                break
            candidates.append(self._to_hypothesis(cell))
        return tuple(candidates)

    def _next_cell_exhaustive(self) -> Optional[GrammarCell]:
        while self._cursor < self.space.size:
            cell = self.space.cell_at(self._cursor)
            self._cursor += 1
            if self.seen.blocks(cell):
                continue
            return cell
        return None

    def _next_cell_sampled(self) -> Optional[GrammarCell]:
        # Rejection sampling over indices. The space is > exhaustive_max here
        # and a Mentor draws single digits per week, so collisions are rare;
        # the attempt cap only exists so a pathological seen set (nearly
        # everything blocked) degrades into "returned fewer candidates"
        # rather than an unbounded loop.
        attempts = 0
        max_attempts = 1024
        while attempts < max_attempts and not self.exhausted:
            attempts += 1
            index = self._rng.randrange(self.space.size)
            if index in self._drawn:
                continue
            self._drawn.add(index)
            cell = self.space.cell_at(index)
            if self.seen.blocks(cell):
                continue
            return cell
        return None

    def _to_hypothesis(self, cell: GrammarCell) -> Hypothesis:
        dressing = self.dress(cell)
        candidate = Hypothesis(
            name=dressing.name or default_candidate_name(cell),
            signal_family=cell.signal_family,
            universe=cell.universe,
            horizon=cell.horizon,
            conditioning_variable=cell.conditioning_variable,
            sizing_scheme=cell.sizing_scheme,
            predicted_sign=dressing.predicted_sign,
            entry_rules=dressing.entry_rules,
            exit_rules=dressing.exit_rules,
            kill_criteria=tuple(dressing.kill_criteria),
        )
        errors = validate_hypothesis(candidate)
        if errors:
            raise GrammarRejected(errors)
        self._emitted.append(cell.key)
        return candidate
