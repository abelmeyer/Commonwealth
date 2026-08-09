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


def test_pit_loader_returns_holdout_window_data_today():
    """Documents the current reality plainly (this PASSES): a windowed PIT load
    inside the locked holdout returns the rows, no raise. It is the premise the
    xfail below is about — kept as a non-xfail so the report's claim is anchored
    to observed behaviour rather than only to an expectation.
    """
    from cornucopia.loaders.pit import PITLoader

    df = PITLoader(_HoldoutWindowStore()).load_trades(
        "KRAKEN", "BTC-USD", pd.Timestamp("2025-01-01", tz="UTC"), pd.Timestamp("2025-02-01", tz="UTC")
    )
    assert len(df) == 1  # holdout-dated data, served without objection


@pytest.mark.xfail(
    reason="H2: no loader-level holdout guard exists. RULES §1 says the holdout "
    "must never be loaded, but PITLoader has no notion of a holdout boundary and "
    "returns holdout-window rows. Protection is convention + downstream structural "
    "absence, not a raising guard at the read. See docs/redteam-report.md.",
    strict=False,
)
def test_pit_loader_should_refuse_a_window_inside_the_locked_holdout():
    from cornucopia.loaders.pit import PITLoader

    with pytest.raises(Exception):
        PITLoader(_HoldoutWindowStore()).load_trades(
            "KRAKEN",
            "BTC-USD",
            pd.Timestamp("2025-01-01", tz="UTC"),
            pd.Timestamp("2025-02-01", tz="UTC"),
        )
