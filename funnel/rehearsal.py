"""Synthetic tributes with known properties — the Phase 3 funnel rehearsal.

A funnel that cannot kill is worse than none, and a funnel that kills
everything is worse still. Neither claim can be checked against a real
tribute, because a real tribute's true state is exactly the thing under
investigation. So this module builds tributes whose defects (or absence of
defects) are known by construction, and the funnel's job is to reach the
right §9 destination *with the right taxonomy cause* on each of them.

    honest_manifest / honest_sweep     — nothing wrong with it
    leaked_frames                      — two-timestamp violation planted in the data
    regime_failure_sweep               — a catastrophic regime planted in the returns
    overfit_sweep                      — in-sample winner is the out-of-sample loser

Every generator says in its docstring what it planted and what the funnel is
expected to conclude, so a test that stops distinguishing them is visibly
broken rather than quietly green.

Three properties hold across all of them:

* **The data is synthetic and seeded.** Market frames come from
  ``tools.synth_market_data`` (the canonical generator, including its planted-
  leak mode); return matrices are built here from a seeded RNG. Nothing reads
  a live venue, a recorded file, or the locked holdout — there is no code path
  in this module that could.
* **Configurations share most of their noise.** A parameter sweep over one
  strategy is not a set of unrelated experiments: neighbouring configurations
  see the same market and differ in how well they exploit it. Modelling that
  with common random numbers plus a small idiosyncratic part is both more
  realistic than independent columns and what makes these fixtures
  deterministic — the winner is set by the planted quality profile, not by
  which column got the luckiest draw.
* **Trials are registered either way.** These sweeps go through
  ``funnel.sweeps.MatrixSweepRunner``, which registers every column with the
  trial counter before returning anything. A rehearsal that quietly skipped
  the counter would rehearse the wrong thing.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from audits.checklist import CHECKS
from cornucopia.recorder import schemas as S
from cornucopia.trials import TrialRegistry
from prosecutor.dossier import CostReport
from tools.synth_market_data import generate_book, generate_trades

from funnel.sweeps import MatrixSweepRunner

# ---------------------------------------------------------------------------
# Manifests
# ---------------------------------------------------------------------------

#: A mechanism that answers both SPEC §7 questions — who pays us (leveraged
#: longs, through the funding leg) and why they keep doing it (a standing,
#: structural demand for leverage the venue reprices every interval). Written
#: to clear ``prosecutor.charges``'s two vocabularies on the merits, not by
#: keyword-stuffing: the paragraph genuinely names a payer and a reason.
SOUND_MECHANISM = (
    "Perpetual longs pay a recurring funding leg to stay levered, and on these venues the "
    "leveraged long base is structurally larger than the short base because spot holders can "
    "express upside without a perp at all. We are paid to take the other side of that demand: "
    "the payment arrives every funding interval whether or not price moves, and it persists "
    "because the appetite for leverage is a standing preference of the marginal buyer rather "
    "than a mispricing anyone is competing away."
)

#: Long enough to clear the intake linter's 200-character mechanism floor, and
#: empty of both an identified counterparty and a reason the payment persists.
#: The gap the Prosecutor exists to cover, and the reason the funnel does NOT
#: map this charge to permanent death (see ``funnel.disposition``).
HOLLOW_MECHANISM = (
    "Momentum works on these instruments. When the price of a perpetual has risen over the "
    "last several days it tends to keep rising over the next several days, so we buy the top "
    "decile of trailing return and hold until the signal decays. We tested forty lookback "
    "windows and the twelve-day window produced the best backtest, which is the configuration "
    "submitted here."
)


def manifest_text(
    *,
    tribute_id: str = "T-0001",
    name: str = "funding_carry_xs",
    mechanism: str = SOUND_MECHANISM,
    district: str = "D1",
    family: str = "carry",
    status: str = "in_arena",
    predicted_sign: str = "positive",
    trials_at_entry: int = 137,
    created: str = "2026-08-09",
) -> str:
    """A SPEC §7 manifest as it is actually stored: YAML frontmatter + notes.

    ``holdout_period`` is the literal ``LOCKED`` the linter demands and
    nothing else — there is no date range here, in any fixture, ever
    (RULES §1).
    """
    indented = "\n".join("  " + line for line in mechanism.split("\n"))
    return f"""---
id: {tribute_id}
name: {name}
district: {district}
family: {family}
author: human
status: {status}
created: {created}
mechanism: >
{indented}
predicted_sign: {predicted_sign}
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
trials_at_entry: {trials_at_entry}
capacity_estimate_usd: null
---
Synthetic rehearsal tribute. Research notes would live here.
"""


def write_manifest(directory: "str | Path", **kwargs: Any) -> Path:
    """Write a rehearsal manifest into ``directory`` and return its path."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    tribute_id = kwargs.get("tribute_id", "T-0001")
    path = directory / f"{tribute_id}.md"
    path.write_text(manifest_text(**kwargs), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# The step-1 audit's fake model
# ---------------------------------------------------------------------------


def audit_response(**overrides: str) -> str:
    """A well-formed step-1 checklist reply: PASS everywhere unless overridden.

    ``audit_response(lookahead="FAIL")`` is the model reporting a confirmed
    lookahead defect; ``audit_response(unrealistic_fills="FIX")`` is a fixable
    one. The shape matches what ``audits.checklist`` asks the model for, so
    the parser under test is the real one.
    """
    unknown = set(overrides) - set(CHECKS)
    if unknown:
        raise ValueError(f"unknown check(s) {sorted(unknown)}; expected {list(CHECKS)}")
    payload = {
        check: {
            "status": overrides.get(check, "PASS"),
            "detail": (
                "no issue found"
                if check not in overrides
                else f"planted rehearsal finding on {check}"
            ),
        }
        for check in CHECKS
    }
    return json.dumps(payload)


class ScriptedAuditClient:
    """The canonical audits fake: one canned reply, prompts recorded.

    Kept here rather than imported from ``tests/audits/fakes.py`` so that
    :mod:`funnel.rehearsal` is importable outside the test tree; the surface
    is identical (``complete(prompt) -> str``) and the prompt log is what lets
    a test assert what was and was not sent to a model.
    """

    def __init__(self, response: str) -> None:
        self.response = response
        self.prompts: List[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


# ---------------------------------------------------------------------------
# Market frames
# ---------------------------------------------------------------------------


def clean_frames(periods: int = 240, seed: int = 7) -> Dict[str, pd.DataFrame]:
    """Synthetic book + trades with the two-timestamp rule intact."""
    return {
        S.CHANNEL_BOOK: generate_book(periods=periods, seed=seed),
        S.CHANNEL_TRADES: generate_trades(periods=periods, seed=seed),
    }


def leaked_frames(
    periods: int = 240, seed: int = 7, leak_frac: float = 0.05
) -> Dict[str, pd.DataFrame]:
    """THE PLANTED DEFECT: rows whose ``known_ts`` precedes their ``event_ts``.

    ``tools.synth_market_data``'s planted-leak mode marks the corrupted rows
    nowhere else in the frame, so the only way to find them is to compare the
    two timestamp columns — the same way a real recorder bug would present.

    Expected funnel outcome: **graveyard, cause ``lookahead``**, decided at the
    data door by :mod:`funnel.integrity` before any model is asked anything
    and before a single sweep cell is registered as a trial.
    """
    return {
        S.CHANNEL_BOOK: generate_book(
            periods=periods, seed=seed, planted_leak=True, leak_frac=leak_frac
        ),
        S.CHANNEL_TRADES: generate_trades(periods=periods, seed=seed),
    }


# ---------------------------------------------------------------------------
# Return matrices
# ---------------------------------------------------------------------------

#: The rehearsal sweep's parameter axis. Chosen so that the ±50% neighborhood
#: of the configuration the sweeps are built to select (``lookback=20``) has
#: both of its endpoints — 10 and 30 — actually evaluated on the grid. SPEC §8
#: step 6 pre-registers a ±50% surface; a grid that never reaches the endpoints
#: caps the plateau gate at CONDITIONAL however good the ratio is.
LOOKBACKS: Tuple[int, ...] = (10, 15, 20, 25, 30)

#: Relative edge capture per configuration: a broad ridge peaking at 20. This
#: is the shape a real, robust parameter is supposed to have, and it is what
#: makes the plateau test meaningful rather than decorative.
QUALITY: Dict[int, float] = {10: 0.95, 15: 0.97, 20: 1.00, 25: 0.97, 30: 0.95}

#: Three Observatory-style regime labels, in SPEC §8 step 5's vocabulary.
REGIMES: Tuple[str, ...] = ("2021_bull", "2022_deleveraging", "2023_24_chop")

#: Fraction of each column's noise shared with every other column. Neighbouring
#: configurations of one strategy see the same market; only 3% of the variance
#: is configuration-specific. See the module docstring.
COMMON_NOISE_SHARE = 0.97

#: Constant per-period return added to every cell of the overfit fixture, so
#: that tribute is genuinely profitable in aggregate and can only be caught by
#: the statistic that looks at the *selection* rather than the level.
OVERFIT_DRIFT = 0.0006

START = pd.Timestamp("2026-01-01T00:00:00Z")


def _matrix(
    *,
    regime_means: Sequence[float],
    rows_per_regime: int,
    sigma: float,
    seed: int,
    quality: Optional[Mapping[int, float]] = None,
) -> Tuple[pd.DataFrame, Tuple[str, ...]]:
    """A T×N per-period return matrix with a planted regime and quality profile."""
    quality = dict(quality or QUALITY)
    rng = np.random.default_rng(seed)
    n_rows = rows_per_regime * len(regime_means)
    index = pd.date_range(START, periods=n_rows, freq="h", tz="UTC")

    mu = np.repeat(np.asarray(regime_means, dtype=float), rows_per_regime)
    common = rng.normal(0.0, 1.0, size=n_rows)
    idio = rng.normal(0.0, 1.0, size=(n_rows, len(LOOKBACKS)))
    noise = (
        COMMON_NOISE_SHARE * common[:, None] + (1.0 - COMMON_NOISE_SHARE) * idio
    ) * sigma

    columns = {}
    for j, lookback in enumerate(LOOKBACKS):
        columns[lookback] = mu * quality[lookback] + noise[:, j]

    labels = tuple(
        regime for regime in REGIMES[: len(regime_means)] for _ in range(rows_per_regime)
    )
    return pd.DataFrame(columns, index=index), labels


def _param_grid() -> List[Dict[str, float]]:
    return [{"lookback": float(lookback)} for lookback in LOOKBACKS]


@dataclass(frozen=True)
class RehearsalSweep:
    """A ready-to-run synthetic sweep plus the facts a dossier needs."""

    returns_matrix: pd.DataFrame
    regime_labels: Tuple[str, ...]
    n_trades: int
    total_return_pct: float
    label_horizon_bars: int = 4
    embargo_bars: int = 4

    def runner(
        self,
        *,
        registry: TrialRegistry,
        tribute_id: str,
        family: str = "carry",
        district: str = "D1",
        git_sha: str = "rehearsal",
        source: str = "synthetic rehearsal returns matrix",
    ) -> MatrixSweepRunner:
        return MatrixSweepRunner(
            returns_matrix=self.returns_matrix,
            param_grid=_param_grid(),
            registry=registry,
            tribute_id=tribute_id,
            family=family,
            district=district,
            git_sha=git_sha,
            n_trades=self.n_trades,
            total_return_pct=self.total_return_pct,
            label_horizon_bars=self.label_horizon_bars,
            embargo_bars=self.embargo_bars,
            regime_labels=self.regime_labels,
            source=source,
        )


def honest_sweep(seed: int = 11, rows_per_regime: int = 160) -> RehearsalSweep:
    """NOTHING PLANTED: a tribute that should survive every gate it is given.

    Positive expected return in all three regimes, a broad parameter ridge, and
    an in-sample ranking that holds out of sample. The control for every kill
    test in this module — if the funnel also kills this one, "it found the
    defect" means nothing.

    Expected funnel outcome: **judged**, ``holdout: not run``, and SPEC §8
    steps 1, 7 and 8 still listed as graduation blockers. Judged is the
    ceiling: the locked holdout is what stands between judged and victor, and
    the funnel cannot read it.
    """
    matrix, labels = _matrix(
        regime_means=(0.0016, 0.0011, 0.0013),
        rows_per_regime=rows_per_regime,
        sigma=0.004,
        seed=seed,
    )
    return RehearsalSweep(
        returns_matrix=matrix,
        regime_labels=labels,
        n_trades=812,
        total_return_pct=float(matrix[20].sum()) * 100.0,
    )


def regime_failure_sweep(seed: int = 12, rows_per_regime: int = 160) -> RehearsalSweep:
    """THE PLANTED DEFECT: one regime in which the strategy is the wrong side.

    Two profitable regimes and a deleveraging regime with a mean return large
    and negative enough that its Sharpe t-statistic clears the catastrophic
    floor by a wide margin. Everything else is deliberately impeccable — the
    aggregate DSR is strong, PBO is near zero, the parameter surface is a
    ridge — so a funnel that only fires when the headline statistics already
    look bad will pass this tribute and be caught doing it.

    Expected funnel outcome: **cryo, reason ``wrong_regime``** (SPEC §8 step 5,
    SPEC §9 conditional death). Not the Graveyard: a strategy that works in
    two regimes out of three is frozen with a regime predicate, not buried.
    """
    matrix, labels = _matrix(
        regime_means=(0.0030, -0.0016, 0.0028),
        rows_per_regime=rows_per_regime,
        sigma=0.004,
        seed=seed,
    )
    return RehearsalSweep(
        returns_matrix=matrix,
        regime_labels=labels,
        n_trades=760,
        total_return_pct=float(matrix[20].sum()) * 100.0,
    )


def overfit_sweep(seed: int = 13, rows_per_regime: int = 160) -> RehearsalSweep:
    """THE PLANTED DEFECT: the in-sample winner is the out-of-sample loser.

    The second half of the sample is the exact negative of the first half, so
    whichever configuration looks best on any stretch of data looks worst on
    its mirror image. That is not a subtle overfit — it is the definition of
    backtest overfitting written directly into the returns, and CSCV (SPEC §8
    step 4) is the statistic built to see it.

    Regime labels are still supplied, the columns still share most of their
    noise, and a small constant drift is added to every cell so the tribute is
    *profitable overall* — the planted structure is purely the mirror, and the
    fixture must not be killable on a headline number alone. That is the whole
    point: the sweep looks like it found something, and CSCV is what shows it
    found the sample.

    Expected funnel outcome: **graveyard, cause ``pbo``** — SPEC §9's one
    named permanent statistical death ("PBO > 0.5"), which takes precedence
    over any other gate this fixture happens to fail, exactly as §9 intends.
    """
    rng = np.random.default_rng(seed)
    n_rows = rows_per_regime * len(REGIMES)
    half = n_rows // 2
    index = pd.date_range(START, periods=2 * half, freq="h", tz="UTC")

    common = rng.normal(0.0, 1.0, size=half)
    idio = rng.normal(0.0, 1.0, size=(half, len(LOOKBACKS)))
    base = (
        COMMON_NOISE_SHARE * common[:, None] + (1.0 - COMMON_NOISE_SHARE) * idio
    ) * 0.004
    # A per-configuration tilt that reverses with the mirror: this is what makes
    # the ranking flip, rather than merely making every column mean-zero.
    tilt = np.linspace(-1.0, 1.0, len(LOOKBACKS)) * 0.0022
    first = base + tilt[None, :]
    mirrored = -first
    values = np.vstack([first, mirrored]) + OVERFIT_DRIFT

    matrix = pd.DataFrame(
        {lookback: values[:, j] for j, lookback in enumerate(LOOKBACKS)}, index=index
    )
    labels = tuple(
        REGIMES[min(i * len(REGIMES) // len(index), len(REGIMES) - 1)]
        for i in range(len(index))
    )
    return RehearsalSweep(
        returns_matrix=matrix,
        regime_labels=labels,
        n_trades=430,
        total_return_pct=float(matrix[20].sum()) * 100.0,
    )


# ---------------------------------------------------------------------------
# The cost basis a rehearsal run declares
# ---------------------------------------------------------------------------

#: A fully-reported cost basis: net of costs, recorded-L2 fills (RULES §3 bans
#: a flat assumption for D1 outright), and capacity above the intended size.
#: Supplied so the rehearsal exercises the funnel rather than the Prosecutor's
#: absence detectors — a run that omits this draws four material charges for
#: things that were simply never filled in, which is a different test.
REHEARSAL_COSTS = CostReport(
    net_of_costs=True,
    slippage_model="recorded_l2",
    gross_edge_bps=40.0,
    cost_bps=6.0,
    capacity_estimate_usd=8_000_000.0,
    intended_size_usd=2_000_000.0,
)

REHEARSAL_BENCHMARK_SHARPE = 0.42
REHEARSAL_BETA = 0.08


__all__ = [
    "COMMON_NOISE_SHARE",
    "HOLLOW_MECHANISM",
    "LOOKBACKS",
    "QUALITY",
    "REGIMES",
    "REHEARSAL_BENCHMARK_SHARPE",
    "REHEARSAL_BETA",
    "REHEARSAL_COSTS",
    "RehearsalSweep",
    "SOUND_MECHANISM",
    "ScriptedAuditClient",
    "audit_response",
    "clean_frames",
    "honest_sweep",
    "leaked_frames",
    "manifest_text",
    "overfit_sweep",
    "regime_failure_sweep",
    "write_manifest",
]
