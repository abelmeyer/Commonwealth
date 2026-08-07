"""Tributes with known properties, so a charge can be checked against a fact.

Two anchors:

``clean_dossier()`` is a tribute that passes every pre-registered check. It is
the control: if the Prosecutor charges it, then "the prosecution names the
defect" means nothing, because the prosecution names everything.

``defective_dossier()`` carries exactly three planted defects and is otherwise
impeccable — single-regime profits, a 12-trade sample, and a mechanism
paragraph that does not explain the edge. Its DSR, PBO, plateau, embargo, cost
model, capacity and audit checklist are all clean *on purpose*: a prosecutor
that only fires when the headline statistics are already failing has added
nothing to the gauntlet.

Both are built with the SPEC §7 manifest as real YAML frontmatter, parsed by
the same intake linter the project already uses, so the fixtures cannot drift
into a manifest shape that would never reach the Prosecutor.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict

from tools.lint_manifests import parse_frontmatter

from prosecutor.dossier import (
    AuditFinding,
    CostReport,
    GauntletReport,
    RegimeResult,
    TributeDossier,
)

# A mechanism that answers both SPEC §7 questions: who pays us (leveraged
# longs, via the funding leg) and why they keep paying (a structural,
# recurring demand for leverage that the venue prices every 8 hours).
SOUND_MECHANISM = (
    "Perpetual longs pay a recurring funding leg to stay levered, and the leveraged long "
    "base on these venues is structurally larger than the short base because spot holders "
    "can express upside without a perp at all. We are paid to take the other side of that "
    "demand: the payment arrives every funding interval whether or not price moves, and it "
    "persists because the demand for leverage is a standing preference of the marginal "
    "buyer, not a mispricing anyone is competing away."
)

# The planted defect: a paragraph long enough and fluent enough to clear the
# intake linter (tools/lint_manifests.py checks presence and length), that
# names no counterparty and gives no reason the payment would continue. It
# restates the entry rule and then admits the parameter was chosen by sweep.
HOLLOW_MECHANISM = (
    "Momentum works on these instruments. When the price of a perpetual has gone up over "
    "the last several days it tends to go up over the next several days as well, so we buy "
    "the top decile of trailing return and hold until the signal decays. We tested forty "
    "lookback windows and the twelve-day window produced the best backtest, which is the "
    "configuration submitted here."
)


def _manifest_text(*, tribute_id: str, name: str, mechanism: str) -> str:
    """A SPEC §7 manifest as it is actually stored: YAML frontmatter + notes."""
    indented = "\n".join("  " + line for line in mechanism.split("\n"))
    return f"""---
id: {tribute_id}
name: {name}
district: D1
family: carry
author: human
status: in_arena
created: 2026-08-07
mechanism: >
{indented}
predicted_sign: positive
horizon: 8h
universe: top100_perps
entry_rules: long the bottom funding decile at the funding print
exit_rules: flat at the next funding print
sizing: vol_target_10pct
kill_criteria:
  - dsr_below: 0.0
  - pbo_above: 0.5
  - live_dd_pct: 8
holdout_period: LOCKED
trials_at_entry: 137
capacity_estimate_usd: null
---
Research notes.
"""


def manifest(**overrides: Any) -> Dict[str, Any]:
    """Parsed SPEC §7 frontmatter, via the real intake parser."""
    spec = {
        "tribute_id": overrides.pop("tribute_id", "T-0001"),
        "name": overrides.pop("name", "funding_carry_xs"),
        "mechanism": overrides.pop("mechanism", SOUND_MECHANISM),
    }
    data = parse_frontmatter(_manifest_text(**spec))
    data.update(overrides)
    return data


# --- the control: a tribute with nothing wrong with it -----------------------


def clean_gauntlet(**overrides: Any) -> GauntletReport:
    base = GauntletReport(
        n_trades=812,
        sharpe=1.35,
        total_return_pct=64.0,
        dsr=0.97,
        pbo=0.06,
        plateau_passed=True,
        plateau_max_sharpe=1.41,
        plateau_median_sharpe=1.22,
        regimes=(
            RegimeResult("2021_bull", sharpe=1.1, total_return_pct=12.0, n_trades=180),
            RegimeResult("2022_deleveraging", sharpe=1.4, total_return_pct=9.0, n_trades=210),
            RegimeResult("2023_24_chop", sharpe=1.2, total_return_pct=7.0, n_trades=300),
            RegimeResult("2025_26", sharpe=-0.3, total_return_pct=-3.0, n_trades=122),
        ),
        audit_findings=(
            AuditFinding("lookahead", "PASS"),
            AuditFinding("survivorship", "PASS"),
            AuditFinding("fees_and_slippage", "PASS"),
        ),
        trials_at_entry=137,
        embargo_bars=24,
        label_horizon_bars=8,
        benchmark_sharpe=0.42,
        beta_to_benchmark=0.08,
        costs=CostReport(
            net_of_costs=True,
            slippage_model="recorded_l2",
            gross_edge_bps=40.0,
            cost_bps=6.0,
            capacity_estimate_usd=8_000_000.0,
            intended_size_usd=2_000_000.0,
        ),
        backtest_start="2021-01-01",
        backtest_end="2026-06-30",
    )
    return replace(base, **overrides) if overrides else base


def clean_dossier(**gauntlet_overrides: Any) -> TributeDossier:
    """A tribute that passes every pre-registered check in RULES §2."""
    return TributeDossier(
        tribute_id="T-0001",
        manifest=manifest(),
        gauntlet=clean_gauntlet(**gauntlet_overrides),
    )


def dossier_with(**gauntlet_overrides: Any) -> TributeDossier:
    """The control with one thing changed — used to isolate one detector."""
    return clean_dossier(**gauntlet_overrides)


def dossier_with_mechanism(mechanism: str) -> TributeDossier:
    return TributeDossier(
        tribute_id="T-0001",
        manifest=manifest(mechanism=mechanism),
        gauntlet=clean_gauntlet(),
    )


# --- the defendant: three known defects, nothing else wrong ------------------

#: The defects planted in :func:`defective_dossier`, and the charge each must
#: produce. The known-defect test asserts against exactly this mapping.
PLANTED_DEFECTS = {
    "INSUFFICIENT_SAMPLE": "12 trades",
    "SINGLE_REGIME_DEPENDENCE": "profits only in the 2021 bull",
    "MECHANISM_DOES_NOT_EXPLAIN_EDGE": "mechanism restates the rule, names no payer",
}


def defective_dossier() -> TributeDossier:
    """Twelve trades, one profitable regime, a mechanism that explains nothing.

    Everything else is deliberately clean: DSR 0.96, PBO 0.07, plateau passed,
    embargo longer than the label horizon, recorded-L2 fills, net edge well
    clear of costs, capacity above intended size, audit checklist all PASS,
    beta 0.05, predicted sign matching the realized sign. The only things a
    prosecutor can honestly attack here are the three planted defects.
    """
    return TributeDossier(
        tribute_id="T-0042",
        manifest=manifest(
            tribute_id="T-0042", name="trailing_return_decile", mechanism=HOLLOW_MECHANISM
        ),
        gauntlet=GauntletReport(
            n_trades=12,
            sharpe=2.4,
            total_return_pct=39.0,
            dsr=0.96,
            pbo=0.07,
            plateau_passed=True,
            plateau_max_sharpe=2.4,
            plateau_median_sharpe=2.1,
            regimes=(
                RegimeResult("2021_bull", sharpe=3.9, total_return_pct=47.0, n_trades=7),
                RegimeResult("2022_deleveraging", sharpe=-0.8, total_return_pct=-6.0, n_trades=3),
                RegimeResult("2023_24_chop", sharpe=-0.2, total_return_pct=-2.0, n_trades=2),
            ),
            audit_findings=(
                AuditFinding("lookahead", "PASS"),
                AuditFinding("survivorship", "PASS"),
                AuditFinding("fees_and_slippage", "PASS"),
            ),
            trials_at_entry=137,
            embargo_bars=24,
            label_horizon_bars=8,
            benchmark_sharpe=0.42,
            beta_to_benchmark=0.05,
            costs=CostReport(
                net_of_costs=True,
                slippage_model="recorded_l2",
                gross_edge_bps=120.0,
                cost_bps=9.0,
                capacity_estimate_usd=5_000_000.0,
                intended_size_usd=1_000_000.0,
            ),
            backtest_start="2021-01-01",
            backtest_end="2026-06-30",
        ),
    )


def empty_gauntlet_dossier() -> TributeDossier:
    """A tribute that reported almost nothing — every absence charge fires."""
    return TributeDossier(
        tribute_id="T-0099",
        manifest=manifest(tribute_id="T-0099", name="undocumented", mechanism=HOLLOW_MECHANISM),
        gauntlet=GauntletReport(n_trades=4),
    )
