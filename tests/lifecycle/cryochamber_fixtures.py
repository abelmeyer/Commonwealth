"""A fixture Cryochamber on disk: real manifests, a real ``tributes/`` tree.

``lifecycle.warden.CryochamberRegistry`` reads committed tribute manifests, so
testing it means writing manifests — real ones that pass
``tools.lint_manifests`` in full, not a stripped-down shape the registry might
happen to tolerate. A fixture the linter would reject proves nothing about a
registry whose job includes refusing exactly that.

Nothing here touches the repo's own ``tributes/``; every builder takes a
``tmp_path`` root. No network, no Supabase, no credentials (CLAUDE.md).
"""
from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any, Optional, Sequence

MECHANISM = (
    "Impatient takers pay the half-spread for immediacy and keep doing so because "
    "a market order is the price of certainty; the maker earns that half-spread net "
    "of adverse selection and the venue fee. The payer is anyone who needs to be "
    "filled now rather than at a better price later, which is a standing feature of "
    "the order flow rather than a temporary dislocation."
)
assert len(MECHANISM) >= 200, "the fixture mechanism must clear the linter's floor"

FEE_PREDICATE = {"metric": "maker_fee_tier", "op": "<=", "value": 0.0}
SPREAD_PREDICATE = {"metric": "median_spread_bps_30d", "op": "<", "value": 4.0}


def _yaml_predicates(predicates: "Sequence[dict]") -> str:
    lines = []
    for predicate in predicates:
        lines.append(f"    - metric: {predicate['metric']}")
        lines.append(f"      op: \"{predicate['op']}\"")
        lines.append(f"      value: {predicate['value']}")
    return "\n".join(lines)


def manifest_text(
    tribute_id: str = "T-0042",
    *,
    status: str = "cryo",
    family: str = "microstructure",
    district: str = "D1",
    frozen: str = "2026-11-02",
    reasons: "Sequence[str]" = ("costs_exceed_edge",),
    predicates: "Optional[Sequence[dict]]" = (FEE_PREDICATE, SPREAD_PREDICATE),
) -> str:
    """One complete SPEC §7 manifest as text.

    ``predicates=None`` omits ``revival_predicates`` entirely — a frozen
    tribute whose thaw conditions were never written down in machine-checkable
    form, which is a real state the sweep has to handle.
    """
    head = textwrap.dedent(
        f"""\
        ---
        id: {tribute_id}
        name: fixture_{tribute_id.lower().replace('-', '_')}
        district: {district}
        family: {family}
        author: human
        status: {status}
        created: 2026-08-14
        mechanism: >
          {MECHANISM}
        predicted_sign: positive
        horizon: 8h
        universe: top100_perps
        entry_rules: quote both sides at the reservation price
        exit_rules: flatten at inventory limit
        sizing: vol_target_10pct
        kill_criteria:
          - dsr_below: 0.0
          - pbo_above: 0.5
        holdout_period: LOCKED
        trials_at_entry: 12
        capacity_estimate_usd: null
        """
    )
    if status == "cryo":
        head += "cryo:\n"
        head += f"  frozen: {frozen}\n"
        head += "  reasons: [" + ", ".join(reasons) + "]\n"
        if predicates is not None:
            head += "  revival_predicates:\n"
            head += _yaml_predicates(predicates) + "\n"
    head += "---\n\nFixture manifest. Free-form notes below the frontmatter.\n"
    return head


def write_manifest(root: Path, tribute_id: str = "T-0042", **kwargs: Any) -> Path:
    """Write one manifest into ``<root>/tributes/<family>/`` and return its path."""
    family = kwargs.get("family", "microstructure")
    directory = root / "tributes" / family
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{tribute_id}-fixture.md"
    path.write_text(manifest_text(tribute_id, **kwargs), encoding="utf-8")
    return path


def make_cryochamber(root: Path, *manifests: dict) -> Path:
    """Build a ``tributes/`` tree under ``root`` from ``{tribute_id, ...}`` dicts.

    Always creates the directory, even with no manifests — an empty
    Cryochamber and a missing ``tributes/`` are different facts and the
    registry treats them differently.
    """
    (root / "tributes").mkdir(parents=True, exist_ok=True)
    for spec in manifests:
        spec = dict(spec)
        write_manifest(root, spec.pop("tribute_id", "T-0042"), **spec)
    return root
