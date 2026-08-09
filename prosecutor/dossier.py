"""The evidence file the Prosecutor argues from (SPEC §8 step 7).

A ``TributeDossier`` is the complete, frozen record of what is known about a
tribute at the moment it is charged: its SPEC §7 manifest frontmatter and the
numbers the earlier Gamemakers produced (SPEC §8 steps 1-6). Nothing else is
admissible — every charge and every defense must cite a path into this object,
which is what stops both the deterministic detectors and the LLM from arguing
about facts that are not in evidence.

Two deliberate properties:

* **Optional means "not reported", and silence is not innocence.** A field left
  ``None`` is not a neutral default — it is the absence of evidence, and the
  detectors in :mod:`prosecutor.charges` file charges for the absences that
  matter (undisclosed trial count, no cost model, no embargo).
* **No I/O.** This package never opens a file, never reads market data and
  never persists anything (see :mod:`prosecutor`). The caller parses the
  manifest — ``tools.lint_manifests.parse_frontmatter`` already does it — and
  hands the mapping in.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence, Tuple

# --- pieces of the gauntlet record ------------------------------------------


@dataclass(frozen=True)
class RegimeResult:
    """One row of the regime split (SPEC §8 Gamemaker 5).

    ``name`` is the Observatory's label for the period ("2022_deleveraging").
    ``total_return_pct`` is the strategy's cumulative return in that regime,
    in percent, on the same cost basis as the headline number.
    """

    name: str
    sharpe: Optional[float] = None
    total_return_pct: Optional[float] = None
    n_trades: Optional[int] = None


@dataclass(frozen=True)
class AuditFinding:
    """One line of the cheap-model audit checklist (SPEC §8 Gamemaker 1)."""

    check: str
    status: str  # PASS | FAIL | FIX
    note: str = ""


@dataclass(frozen=True)
class CostReport:
    """What the Arena charged the strategy, and what it could hold.

    ``slippage_model`` is the identifier of the fill model actually used;
    RULES §3 fixes the admissible ones per district and bans a flat slippage
    assumption for D1 outright.
    """

    net_of_costs: Optional[bool] = None
    slippage_model: Optional[str] = None
    gross_edge_bps: Optional[float] = None
    cost_bps: Optional[float] = None
    capacity_estimate_usd: Optional[float] = None
    intended_size_usd: Optional[float] = None

    @property
    def net_edge_bps(self) -> Optional[float]:
        if self.gross_edge_bps is None or self.cost_bps is None:
            return None
        return self.gross_edge_bps - self.cost_bps


@dataclass(frozen=True)
class GauntletReport:
    """Everything Gamemakers 1-6 reported about one tribute.

    Only ``n_trades`` is mandatory: a backtest that cannot say how many trades
    it took has no record at all. Every other field may be ``None``, and the
    prosecution treats each ``None`` as the specific absence it is.
    """

    n_trades: int
    sharpe: Optional[float] = None
    total_return_pct: Optional[float] = None
    dsr: Optional[float] = None
    pbo: Optional[float] = None
    plateau_passed: Optional[bool] = None
    plateau_max_sharpe: Optional[float] = None
    plateau_median_sharpe: Optional[float] = None
    regimes: Tuple[RegimeResult, ...] = ()
    audit_findings: Tuple[AuditFinding, ...] = ()
    trials_at_entry: Optional[int] = None
    embargo_bars: Optional[int] = None
    label_horizon_bars: Optional[int] = None
    benchmark_sharpe: Optional[float] = None
    beta_to_benchmark: Optional[float] = None
    costs: CostReport = field(default_factory=CostReport)
    backtest_start: Optional[str] = None  # ISO date, as reported
    backtest_end: Optional[str] = None

    def __post_init__(self) -> None:
        if int(self.n_trades) != self.n_trades or self.n_trades < 0:
            raise ValueError(f"n_trades must be a non-negative integer, got {self.n_trades!r}")
        object.__setattr__(self, "regimes", tuple(self.regimes))
        object.__setattr__(self, "audit_findings", tuple(self.audit_findings))

    @property
    def realized_sign(self) -> Optional[str]:
        """"positive"/"negative" from the reported total return, for the
        manifest's ``predicted_sign`` cross-check. ``None`` if unreported."""
        if self.total_return_pct is None:
            return None
        return "positive" if self.total_return_pct > 0 else "negative"


# --- the dossier -------------------------------------------------------------

_MISSING = object()


@dataclass(frozen=True)
class TributeDossier:
    """Manifest + gauntlet numbers for one tribute. The whole case file."""

    tribute_id: str
    manifest: Mapping[str, Any]
    gauntlet: GauntletReport

    def __post_init__(self) -> None:
        if not isinstance(self.manifest, Mapping):
            raise TypeError("manifest must be a mapping (parsed SPEC §7 frontmatter)")
        if not str(self.tribute_id).strip():
            raise ValueError("tribute_id is empty")

    # Convenience readers for the manifest fields the prosecution leans on.
    @property
    def name(self) -> str:
        return str(self.manifest.get("name", self.tribute_id))

    @property
    def mechanism(self) -> Optional[str]:
        value = self.manifest.get("mechanism")
        return value if isinstance(value, str) else None

    @property
    def predicted_sign(self) -> Optional[str]:
        value = self.manifest.get("predicted_sign")
        return value if isinstance(value, str) else None

    def resolve(self, source: str) -> Any:
        """Follow a dotted citation path into the dossier.

        ``"gauntlet.costs.slippage_model"``, ``"manifest.mechanism"`` and
        ``"gauntlet.regimes.0.sharpe"`` all resolve. Returns the sentinel from
        :func:`is_missing` when any segment does not exist — an unresolvable
        path is how an invented citation is detected, so this must never
        raise on a bad path.
        """
        current: Any = self
        for segment in str(source).split("."):
            if isinstance(current, Mapping):
                if segment not in current:
                    return _MISSING
                current = current[segment]
            elif isinstance(current, (list, tuple)) and segment.lstrip("-").isdigit():
                index = int(segment)
                if not -len(current) <= index < len(current):
                    return _MISSING
                current = current[index]
            elif hasattr(current, segment) and not segment.startswith("_"):
                current = getattr(current, segment)
            else:
                return _MISSING
        return current


def is_missing(value: Any) -> bool:
    """True if ``value`` is the sentinel :meth:`TributeDossier.resolve` returns
    for a path that does not exist in the dossier."""
    return value is _MISSING


# --- citations ---------------------------------------------------------------


@dataclass(frozen=True)
class Citation:
    """A pointer to the specific evidence an argument rests on.

    ``source`` is a dotted path that resolved against the dossier at the time
    the argument was made, ``value`` the rendered value it held, and ``note``
    one clause on why that number matters here. Arguments carry citations so a
    reader can check the claim without re-running anything.
    """

    source: str
    value: str
    note: str = ""

    def __str__(self) -> str:
        rendered = f"{self.source}={self.value}"
        return f"{rendered} ({self.note})" if self.note else rendered


def render_value(value: Any) -> str:
    """Compact, stable rendering of an evidence value for a citation."""
    if value is None:
        return "not reported"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.4g}"
    if isinstance(value, str):
        collapsed = " ".join(value.split())
        return collapsed if len(collapsed) <= 120 else collapsed[:117] + "..."
    if isinstance(value, (list, tuple)):
        return f"{len(value)} item(s)"
    if isinstance(value, RegimeResult):
        return f"{value.name}: sharpe={render_value(value.sharpe)}, return={render_value(value.total_return_pct)}%"
    return str(value)


def cite(dossier: TributeDossier, source: str, note: str = "") -> Citation:
    """Build a citation, refusing to point at evidence that is not there.

    Used by the deterministic detectors, where an unresolvable path is a bug
    in the detector rather than a hallucination. For untrusted (LLM-supplied)
    citations use :func:`try_cite`, which returns ``None`` instead.
    """
    value = dossier.resolve(source)
    if is_missing(value):
        raise KeyError(f"citation path {source!r} does not resolve against the dossier")
    return Citation(source=source, value=render_value(value), note=note)


def try_cite(dossier: TributeDossier, source: str, note: str = "") -> Optional[Citation]:
    """Citation for an untrusted path: ``None`` if it does not resolve."""
    value = dossier.resolve(source)
    if is_missing(value):
        return None
    return Citation(source=source, value=render_value(value), note=note)


def citations_for(
    dossier: TributeDossier, specs: Sequence[Tuple[str, str]]
) -> Tuple[Citation, ...]:
    """Build several citations at once from ``(source, note)`` pairs."""
    return tuple(cite(dossier, source, note) for source, note in specs)
