"""T-0008 (District 3, H8's 15-minute favourite) is wired into the funnel.

Three claims:

* the binding is wiring, not authorship — its registered parameters and
  universe key are the manifest's own words, and its universe is resolved
  from the store rather than declared (the D2 pattern, applied to D3);
* :func:`funnel.bindings.resolve_t0008_markets` reads exactly the tracked
  series out of ``kalshi_resolutions_hist``, over a plain ``MemoryStore`` —
  no ArcticDB import, no network, nothing this container cannot do;
* the funnel's ``--dry-run`` over T-0008's real (still unregistered) manifest
  reaches the holdout refusal (exit 4) — the only funnel-execution claim this
  track makes about a district whose sweep runner is not yet built (see
  ``funnel.bindings._t0008``'s docstring and the PR body for why).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from cornucopia.kalshi.backfill_schemas import (
    BACKFILL_SCHEMAS,
    CHANNEL_KALSHI_CANDLES,
    CHANNEL_KALSHI_RESOLUTIONS_HIST,
)
from cornucopia.loaders.store import MemoryStore
from cornucopia.recorder import schemas as S
from tools import lint_manifests as linter

from funnel.bindings import (
    BINDINGS,
    T0008_SERIES,
    UNBOUND,
    binding_for,
    resolve_t0008_markets,
    t0008_symbols,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
T0008_MANIFEST = REPO_ROOT / "tributes" / "calibration" / "T-0008-kalshi-15m-favourite.md"


@pytest.fixture
def t0008_frontmatter():
    return linter.parse_frontmatter(T0008_MANIFEST.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# The binding agrees with the document
# ---------------------------------------------------------------------------


def test_t0008_is_bound_and_no_longer_unbound(t0008_frontmatter):
    binding = binding_for(t0008_frontmatter)
    assert binding.tribute_id == "T-0008"
    assert "T-0008" not in UNBOUND
    assert BINDINGS["T-0008"] is binding


def test_the_registered_parameters_still_appear_in_the_manifest(t0008_frontmatter):
    binding = binding_for(t0008_frontmatter)
    rules = t0008_frontmatter["entry_rules"]
    assert "lead_minutes (8)" in rules
    assert "band_lo (85)" in rules
    assert "band_hi (93)" in rules
    assert binding.registered_params == {
        "lead_minutes": 8.0,
        "band_lo": 85.0,
        "band_hi": 93.0,
    }
    assert set(binding.integer_params) == {"lead_minutes", "band_lo", "band_hi"}


def test_the_binding_matches_the_declared_universe_key_and_implementation(t0008_frontmatter):
    binding = binding_for(t0008_frontmatter)
    assert binding.universe_key == t0008_frontmatter["universe"] == "kalshi_15m_crypto_series"
    assert binding.implementation == (
        "tributes.calibration.kalshi_15m_favourite.KalshiFavouriteStrategy"
    )
    assert binding.resolves_at_runtime
    assert binding.symbol_resolver is t0008_symbols
    assert binding.signal_channels == (CHANNEL_KALSHI_CANDLES,)
    assert CHANNEL_KALSHI_RESOLUTIONS_HIST in binding.pricing_channels
    assert binding.schemas is BACKFILL_SCHEMAS


def test_cost_basis_names_amendment_7_explicitly(t0008_frontmatter):
    binding = binding_for(t0008_frontmatter)
    assert "Amendment 7" in binding.cost_basis
    assert "D-179" in binding.cost_basis
    # District 3's fill model is not the bps AssetCostParams shape the other
    # districts use — no cost_params, so RunPlan never prints a wrongly-typed
    # cost-basis line for it.
    assert binding.cost_params is None


def test_the_grid_perturbs_all_three_integer_axes(t0008_frontmatter):
    binding = binding_for(t0008_frontmatter)
    cells = binding.cells()
    assert len(cells) == 3**3
    for cell in cells:
        assert isinstance(cell["lead_minutes"], int)
        assert isinstance(cell["band_lo"], int)
        assert isinstance(cell["band_hi"], int)


# ---------------------------------------------------------------------------
# The universe resolves from the store — no ArcticDB required for the test
# ---------------------------------------------------------------------------


def _resolution_row(symbol: str, known_ts: pd.Timestamp, result: str = "yes"):
    return {
        S.VENUE: "KALSHI",
        S.SYMBOL: symbol,
        S.EVENT_TS: known_ts,
        S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: False,
        S.RESULT: result,
        S.SETTLEMENT_PRICE: 100.0 if result == "yes" else 0.0,
    }


def test_resolve_t0008_markets_reads_only_the_tracked_series_from_a_memory_store():
    store = MemoryStore(schemas=BACKFILL_SCHEMAS)
    t0 = pd.Timestamp("2026-09-15T00:00:00Z")
    rows = [
        _resolution_row("KXBTC15M-26SEP15-1200", t0),
        _resolution_row("KXETH15M-26SEP15-1200", t0),
        _resolution_row("KXSOL15M-26SEP15-1200", t0),
        # Not one of the three tracked series: must be excluded.
        _resolution_row("KXFED-26SEP-T4.50", t0, result="no"),
    ]
    store.ingest(CHANNEL_KALSHI_RESOLUTIONS_HIST, pd.DataFrame(rows))

    markets = resolve_t0008_markets(store)
    assert markets == (
        "KXBTC15M-26SEP15-1200",
        "KXETH15M-26SEP15-1200",
        "KXSOL15M-26SEP15-1200",
    )
    assert set(T0008_SERIES) == {"KXBTC15M", "KXETH15M", "KXSOL15M"}


def test_resolve_t0008_markets_on_an_empty_store_is_an_empty_universe():
    assert resolve_t0008_markets(MemoryStore(schemas=BACKFILL_SCHEMAS)) == ()


# ---------------------------------------------------------------------------
# --dry-run over the real, still-unregistered manifest
# ---------------------------------------------------------------------------


def test_dry_run_over_the_real_manifest_reaches_the_holdout_refusal(capsys):
    """T-0008 is bound but never registered in this repository: the holdout
    guard must fire before the (not-yet-built) D3 sweep runner is ever
    touched, and before any store is read."""
    import funnel.run as run_module
    from tests.funnel.gauntlet_rig import fake_registry

    registry, mlflow = fake_registry()
    store = MemoryStore(schemas=BACKFILL_SCHEMAS)  # never read; asserted below
    code = run_module.main(
        [str(T0008_MANIFEST), "--dry-run"], store=store, registry=registry
    )
    assert code == run_module.EXIT_HOLDOUT
    assert mlflow.runs == []
    err = capsys.readouterr().err
    assert "REFUSED AT THE HOLDOUT BOUNDARY" in err
    assert "python -m intake.register" in err
