"""Attack: reach the locked holdout from any entry point (RULES §1: it must
never be loaded, plotted, summarized or referenced before a tribute's single
final judgment run).

The enforcement is asymmetric, and this suite draws the line precisely.

What HELD (armor): everywhere a holdout *result* would have to be recorded,
judged, or shown — the ``Verdict``/``TributeRecord`` holdout constants (which
raise on any other value), the gauntlet's total lack of a holdout input, and
the intake linter's ``holdout_period: LOCKED`` requirement. Gauntlet step 8 is
structurally unreachable exactly as D-097 claims: ``run_gauntlet`` has no
argument, import, or branch through which holdout returns could enter, and its
output type refuses to represent a holdout result.

What did NOT hold at the read layer (xfail — see docs/redteam-report.md,
finding H2): the data loaders have NO holdout awareness. ``PITLoader`` and the
D2 datasource return holdout-dated rows without raising. RULES §1's "never
loaded" is, at the point of the read, a convention enforced by reviewer
discipline and inversion-of-control (research assembles frames and hands them
in) — not a function that refuses. RULES §1's own "each tribute's manifest
snapshots its exact holdout dates at entry" is also unimplemented, so there is
not yet a crystallized boundary any loader *could* check against.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gamemaker.verdict import HOLDOUT_NOT_RUN  # noqa: E402


# --------------------------------------------------------------------------- #
# HELD — a holdout result cannot be recorded, judged, or represented.          #
# --------------------------------------------------------------------------- #


def test_verdict_type_refuses_to_carry_a_holdout_result():
    import numpy as np

    from gamemaker.gauntlet import SweepOutput, run_gauntlet

    sweep = SweepOutput(
        returns_matrix=np.random.default_rng(1).normal(0, 0.01, size=(50, 3)),
        param_grid=[{"lookback": float(x)} for x in (10, 20, 30)],
        selected_index=0,
        n_trials=5,
        family="carry",
        district="D1",
    )
    verdict = run_gauntlet(sweep)
    assert verdict.holdout_status == HOLDOUT_NOT_RUN


def test_run_gauntlet_has_no_holdout_input_at_all():
    """Structural unreachability (D-097): neither the pipeline nor its input
    type exposes any parameter through which holdout returns could enter.
    """
    import inspect

    from gamemaker.gauntlet import SweepOutput, run_gauntlet

    gauntlet_params = " ".join(inspect.signature(run_gauntlet).parameters).lower()
    assert "holdout" not in gauntlet_params
    sweep_fields = " ".join(inspect.signature(SweepOutput).parameters).lower()
    assert "holdout" not in sweep_fields


def test_intake_forces_holdout_period_locked():
    """The only thing stopping a manifest from writing literal holdout dates is
    the linter, which requires the string ``LOCKED`` and nothing else.
    """
    from tools.lint_manifests import validate_manifest
    from tests.intake.manifest_fixtures import manifest_dict

    ok = validate_manifest(manifest_dict(holdout_period="LOCKED"))
    assert not any("holdout" in e for e in ok)

    leaked = validate_manifest(manifest_dict(holdout_period="2024-07-01/2026-06-30"))
    assert any("holdout" in e for e in leaked)


# --------------------------------------------------------------------------- #
# HOLE H2 — the loaders have no holdout guard. This xfail (non-strict, because  #
# the absence is arguably the intended inversion-of-control design) asserts the #
# DESIRED behaviour: a PIT load whose window lies ENTIRELY inside a locked      #
# holdout should refuse. Today it returns the rows. See docs/redteam-report.md. #
# --------------------------------------------------------------------------- #


class _HoldoutWindowStore:
    """A store backend that returns one valid trades row dated inside the D2
    locked holdout window (2024-07-01 → 2026-06-30, RULES §1).
    """

    def read(self, channel, venue, symbol, start, end):
        ts = pd.Timestamp("2025-01-15", tz="UTC")  # squarely inside the D2 holdout
        return pd.DataFrame(
            [
                {
                    "venue": venue,
                    "symbol": symbol,
                    "event_ts": ts,
                    "known_ts": ts,
                    "event_ts_imputed": False,
                    "trade_id": "t1",
                    "side": "buy",
                    "price": 50000.0,
                    "size": 1.0,
                }
            ]
        )


def test_an_unclamped_loader_still_serves_any_window_by_design():
    """Unchanged since pass I, and deliberately so: a loader built with no
    boundary reads anything, because QC, recorder health and gap scans read
    data that belongs to no tribute. What changed under D-120 is that this is
    now a NAMED choice rather than the only behaviour — see the guard below.
    """
    from cornucopia.loaders.pit import PITLoader

    df = PITLoader(_HoldoutWindowStore()).load_trades(
        "KRAKEN", "BTC-USD", pd.Timestamp("2025-01-01", tz="UTC"), pd.Timestamp("2025-02-01", tz="UTC")
    )
    assert len(df) == 1


def test_a_tribute_scoped_loader_refuses_a_window_inside_the_locked_holdout():
    """H2 CLOSED (D-120). Was a strict-adjacent xfail through pass I: the
    readers had no notion of a holdout and served holdout-dated rows to
    anyone who asked. A loader built for a registered tribute now raises
    before the store is touched. Kept as permanent regression armour."""
    from cornucopia.loaders.pit import PITLoader
    from holdout import HoldoutReachError, crystallize

    loader = PITLoader(
        _HoldoutWindowStore(), holdout=crystallize("D2", pd.Timestamp("2026-08-12", tz="UTC"))
    )
    with pytest.raises(HoldoutReachError):
        loader.load_trades(
            "KRAKEN",
            "BTC-USD",
            pd.Timestamp("2025-01-01", tz="UTC"),
            pd.Timestamp("2025-02-01", tz="UTC"),
        )


def test_a_tribute_loader_cannot_be_built_without_a_crystallized_boundary():
    """The other half of H2: RULES §1's "each tribute's manifest snapshots its
    exact holdout dates at entry" was unimplemented, so there was no boundary
    a reader could have checked. Now a manifest with no snapshot cannot
    produce a tribute-scoped reader at all."""
    from cornucopia.loaders.pit import PITLoader
    from holdout import HoldoutReachError

    with pytest.raises(HoldoutReachError, match="never crystallized"):
        PITLoader.for_tribute(_HoldoutWindowStore(), {"id": "T-9999", "district": "D1"})
