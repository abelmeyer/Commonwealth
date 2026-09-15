"""T-0007 through ``funnel.assembly.plan``: a District 2 tribute, end to end, offline.

What D-161 left unbound was the universe; this file is the proof that a
binding whose symbols are resolved at run time goes through the same plan the
D1 tribute does, and that the three District-2-specific facts are threaded
rather than assumed:

* the universe is read from a point-in-time membership table AS OF the run's
  data end, and printed as a count with a preview, never as a name dump;
* the loader validates ``d2_daily_bars`` against District 2's own registry,
  not the recorder's (D-161);
* the store is the one the binding names, and on a machine without the
  panel or the table the plan refuses as NO DATA, naming the loader command.

Nothing here reaches WRDS or ``data/``: the membership table is written to a
temporary directory in the loader's own format, and the bars are synthetic.
"""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

import funnel.run as run_module
from cornucopia.loaders import Listing
from cornucopia.loaders.store import MemoryStore
from districts.d2 import schemas as D2S
from districts.d2.universe_loader import write_table
from holdout import crystallize
from intake.registrar import snapshot_into_manifest_text
from tests.funnel.gauntlet_rig import REPO_ROOT, fake_registry

from funnel.assembly import plan
from funnel.bindings import BINDINGS, d2_universe_symbols
from funnel.data import DataUnavailable

T0007_MANIFEST = REPO_ROOT / "tributes" / "reversal" / "T-0007-short-term-reversal.md"
UTC = "UTC"
DATA_END = pd.Timestamp("2010-01-04", tz=UTC)
SESSIONS = 120


def _ts(s):
    return pd.Timestamp(s, tz=UTC)


@pytest.fixture
def universe_table(tmp_path):
    """Three names; LEH is delisted before ``DATA_END`` so it must not be traded."""
    listings = [
        Listing(venue="ALPACA", symbol="ZZZZ", listed_ts=_ts("1990-01-01"), delisted_ts=None),
        Listing(venue="ALPACA", symbol="AAPL", listed_ts=_ts("1980-12-12"), delisted_ts=None),
        Listing(venue="ALPACA", symbol="LEH", listed_ts=_ts("1994-05-31"), delisted_ts=_ts("2008-09-18")),
    ]
    path, _ = write_table(listings, tmp_path / "d2" / "universe.csv.gz")
    return path


def _bars(symbol: str, seed: int) -> pd.DataFrame:
    """``SESSIONS`` synthetic daily bars ending just before ``DATA_END``."""
    rng = np.random.default_rng(seed)
    sessions = pd.bdate_range(end=DATA_END - pd.Timedelta(days=1), periods=SESSIONS, tz=UTC)
    close = 100.0 * np.exp(np.cumsum(rng.normal(0, 0.02, SESSIONS)))
    event_ts = sessions + pd.Timedelta(hours=21)  # the close
    return pd.DataFrame(
        {
            D2S.SYMBOL: symbol,
            D2S.VENUE: "ALPACA",
            D2S.EVENT_TS: event_ts,
            D2S.KNOWN_TS: event_ts + pd.Timedelta(hours=1),  # publication lag
            D2S.OPEN: close,
            D2S.HIGH: close * 1.01,
            D2S.LOW: close * 0.99,
            D2S.CLOSE: close,
            D2S.VOLUME: rng.uniform(1_000, 2_000, SESSIONS),
        }
    )


@pytest.fixture
def d2_store():
    store = MemoryStore(D2S.SCHEMAS)
    for i, symbol in enumerate(("AAPL", "ZZZZ", "LEH")):
        store.ingest(D2S.CHANNEL_D2_BARS, _bars(symbol, seed=i))
    return store


@pytest.fixture
def registered_t0007(tmp_path):
    """The real T-0007 manifest with a crystallized D2 (locked-interval) snapshot."""
    boundary = crystallize("D2", _ts("2026-09-14"))
    text = T0007_MANIFEST.read_text(encoding="utf-8")
    path = tmp_path / T0007_MANIFEST.name
    path.write_text(snapshot_into_manifest_text(text, boundary.to_snapshot()), encoding="utf-8")
    return path


@pytest.fixture
def t0007_over(monkeypatch, universe_table, d2_store):
    """T-0007's binding pointed at the temporary table and the synthetic panel.

    Only the two run-time seams are replaced — where the table is and where
    the panel is. Grid, parameters, channels and registry are the shipped ones.
    """
    real = BINDINGS["T-0007"]
    binding = dataclasses.replace(
        real,
        symbol_resolver=lambda asof: d2_universe_symbols(asof, path=universe_table),
        store_factory=lambda: d2_store,
    )
    monkeypatch.setitem(BINDINGS, "T-0007", binding)
    return binding


def _plan(manifest, **kwargs):
    kwargs.setdefault("registry", fake_registry()[0])
    kwargs.setdefault("data_end", DATA_END)
    return plan(manifest, **kwargs)


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------


def test_the_universe_is_resolved_as_of_the_data_end_and_the_d2_registry_is_used(
    registered_t0007, t0007_over
):
    run_plan = _plan(registered_t0007)
    # LEH was listed in the table but delisted before the data end.
    assert run_plan.binding.symbols == ("AAPL", "ZZZZ")
    assert run_plan.binding.universe_asof == DATA_END
    assert run_plan.data.loader._schemas is D2S.SCHEMAS
    assert set(run_plan.data.rows) == {
        (D2S.CHANNEL_D2_BARS, "ALPACA", "AAPL"),
        (D2S.CHANNEL_D2_BARS, "ALPACA", "ZZZZ"),
    }
    assert run_plan.data.n_events == 2 * SESSIONS
    assert run_plan.planned_cells == 243
    assert run_plan.label_horizon_bars is not None, "5d on daily bars is a purgeable horizon"


def test_the_binding_in_the_plan_is_pinned_and_the_shipped_one_is_untouched(
    registered_t0007, t0007_over
):
    run_plan = _plan(registered_t0007)
    assert run_plan.binding is not t0007_over
    assert t0007_over.universe_asof is None
    assert "symbols" not in t0007_over.__dict__, "resolving a run never resolves the template"


def test_describe_prints_the_universe_as_a_count_and_preview(registered_t0007, t0007_over):
    text = _plan(registered_t0007).describe()
    assert "universe          : 2 names, point-in-time as of 2010-01-04 — AAPL, ZZZZ" in text
    assert "d2_daily_bars" in text
    assert "243 cell(s)" in text
    assert "lookback     registered 5.0  ->  swept over [2, 5, 8]" in text
    # Bars price the run from their median close (RULES §3 D2); nothing is UNKNOWN.
    assert "reference price UNKNOWN" not in text
    assert "median close in window" in text


def test_a_long_universe_never_dumps_every_name_into_the_plan(
    monkeypatch, registered_t0007, t0007_over, universe_table, d2_store
):
    """Hundreds of names in the table and the store: the plan stays readable."""
    names = [f"S{i:04d}" for i in range(300)]
    listings = [Listing(venue="ALPACA", symbol=s, listed_ts=_ts("1990-01-01"), delisted_ts=None) for s in names]
    table, _ = write_table(listings, universe_table.parent / "wide.csv.gz")
    store = MemoryStore(D2S.SCHEMAS)
    for i, symbol in enumerate(names):
        store.ingest(D2S.CHANNEL_D2_BARS, _bars(symbol, seed=i).iloc[-12:])
    monkeypatch.setitem(
        BINDINGS,
        "T-0007",
        dataclasses.replace(
            t0007_over,
            symbol_resolver=lambda asof: d2_universe_symbols(asof, path=table),
            store_factory=lambda: store,
        ),
    )
    text = _plan(registered_t0007).describe()
    assert "universe          : 300 names, point-in-time as of 2010-01-04" in text
    assert "(+294 more)" in text
    assert "S0299" not in text
    assert "... and 294 more feed(s)" in text
    # Every name is priced from its bars (RULES §3 D2) and the list stays capped.
    assert "reference price UNKNOWN" not in text
    assert "... and 294 more with a reference price" in text
    assert "params (300 names): venue=ALPACA" in text
    assert len(text.splitlines()) < 80


def test_the_store_comes_from_the_binding_when_none_is_injected(registered_t0007, t0007_over, d2_store):
    run_plan = _plan(registered_t0007)
    assert run_plan.data.loader._store is d2_store
    injected = MemoryStore(D2S.SCHEMAS)
    for i, symbol in enumerate(("AAPL", "ZZZZ")):
        injected.ingest(D2S.CHANNEL_D2_BARS, _bars(symbol, seed=10 + i))
    assert _plan(registered_t0007, store=injected).data.loader._store is injected


def test_arctic_uri_does_not_apply_to_a_tribute_with_its_own_store(registered_t0007, t0007_over):
    with pytest.raises(DataUnavailable, match="--arctic-uri"):
        _plan(registered_t0007, arctic_uri="lmdb:///nowhere")


def test_a_d2_run_must_name_its_data_end(registered_t0007, t0007_over):
    """D2's holdout is a locked interval, so there is no 'everything readable' default."""
    with pytest.raises(ValueError, match="--data-end"):
        _plan(registered_t0007, data_end=None)


def test_a_data_end_inside_the_locked_interval_is_refused_before_anything_resolves(
    registered_t0007, t0007_over
):
    from holdout import HoldoutReachError

    with pytest.raises(HoldoutReachError):
        _plan(registered_t0007, data_end=_ts("2025-01-01"))
    assert "symbols" not in t0007_over.__dict__


# ---------------------------------------------------------------------------
# Refusals on a machine without the data
# ---------------------------------------------------------------------------


def test_a_missing_universe_table_is_no_data_naming_the_loader(monkeypatch, registered_t0007, t0007_over, tmp_path):
    missing = tmp_path / "absent" / "universe.csv.gz"
    monkeypatch.setitem(
        BINDINGS,
        "T-0007",
        dataclasses.replace(t0007_over, symbol_resolver=lambda asof: d2_universe_symbols(asof, path=missing)),
    )
    with pytest.raises(DataUnavailable) as exc:
        _plan(registered_t0007)
    assert "python -m districts.d2.universe_loader" in str(exc.value)
    assert "no trial was spent" in str(exc.value)


def test_a_missing_panel_is_no_data_naming_the_loader(monkeypatch, registered_t0007, t0007_over):
    from districts.d2.bars_loader import D2BarStore

    monkeypatch.setitem(
        BINDINGS,
        "T-0007",
        dataclasses.replace(t0007_over, store_factory=lambda: D2BarStore.from_file(REPO_ROOT / "data" / "nope.csv.gz")),
    )
    with pytest.raises(DataUnavailable) as exc:
        _plan(registered_t0007)
    assert "python -m districts.d2.bars_loader" in str(exc.value)


def test_a_name_listed_but_absent_from_the_panel_is_refused_not_skipped(
    monkeypatch, registered_t0007, t0007_over
):
    """The universe is applied as declared or the run does not happen."""
    store = MemoryStore(D2S.SCHEMAS)
    store.ingest(D2S.CHANNEL_D2_BARS, _bars("AAPL", seed=1))
    monkeypatch.setitem(BINDINGS, "T-0007", dataclasses.replace(t0007_over, store_factory=lambda: store))
    with pytest.raises(DataUnavailable, match="ZZZZ"):
        _plan(registered_t0007)


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------


def test_the_cli_dry_runs_t0007_and_spends_nothing(monkeypatch, registered_t0007, t0007_over, capsys):
    monkeypatch.delenv("LLMCLIENTS_LIVE_ENABLED", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    registry, mlflow = fake_registry()
    code = run_module.main(
        [str(registered_t0007), "--dry-run", "--data-end", "2010-01-04"], registry=registry
    )
    out = capsys.readouterr().out
    assert code == run_module.EXIT_NOT_READY  # the step-1 audit has no model; nothing else blocks
    assert "DRY RUN" in out
    assert "2 names, point-in-time as of 2010-01-04" in out
    assert "This run would add 243" in out
    assert not getattr(mlflow, "runs", None)


def test_the_cli_reports_no_data_without_the_table(monkeypatch, registered_t0007, t0007_over, tmp_path, capsys):
    missing = tmp_path / "absent" / "universe.csv.gz"
    monkeypatch.setitem(
        BINDINGS,
        "T-0007",
        dataclasses.replace(t0007_over, symbol_resolver=lambda asof: d2_universe_symbols(asof, path=missing)),
    )
    code = run_module.main(
        [str(registered_t0007), "--dry-run", "--data-end", "2010-01-04"], registry=fake_registry()[0]
    )
    assert code == run_module.EXIT_NO_DATA
    assert "python -m districts.d2.universe_loader" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Costs (RULES §3 D2: modelled, documented per run)
# ---------------------------------------------------------------------------


def test_the_d2_cost_model_prices_every_resolved_name_from_its_median_close(
    registered_t0007, t0007_over
):
    """The refusal that used to stop a T-0007 run at the cost model is gone —
    the binding names District 2's modelled parameters — and every resolved
    name has a reference price taken from its bars' median close."""
    p = _plan(registered_t0007)
    model = p.cost_model()
    assert p.binding.symbols, "the fixture universe resolves to names"
    for symbol in p.binding.symbols:
        assert p.reference_prices[symbol] > 0
        bps, std = model(symbol, 10.0, 1.0, 0.5)
        assert bps > 0 and std >= 0


def test_the_plan_documents_the_d2_cost_basis_and_never_claims_a_measured_one(
    registered_t0007, t0007_over
):
    p = _plan(registered_t0007)
    text = p.describe()
    assert "RULES §3 D2" in text and "DEFAULT_D2_PARAMS" in text
    assert "venue=ALPACA" in text and "spread 3.0±2.0 bps" in text and "fees maker 0.0 / taker 0.0" in text
    assert "median close in window" in text
    # District 1's sentence would be false here and must not be recorded.
    assert "recorded-L2-calibrated" not in text
    assert "recorded-L2-calibrated" not in p.slippage_model()
    assert "optimistic bound" in p.slippage_model()


def test_a_name_the_cost_hook_leaves_out_is_still_refused(registered_t0007, t0007_over, monkeypatch):
    real = BINDINGS["T-0007"]
    partial = dataclasses.replace(
        real, cost_params=lambda symbols: {symbols[0]: real.cost_params(symbols)[symbols[0]]}
    )
    monkeypatch.setitem(BINDINGS, "T-0007", partial)
    p = _plan(registered_t0007)
    with pytest.raises(KeyError, match="never measured or guessed"):
        p.cost_model()
