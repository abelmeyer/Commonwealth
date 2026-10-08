"""D-203: T-0008's hold-to-settlement sweep runner, against known answers.

Synthetic ``kalshi_candles`` + ``kalshi_resolutions_hist`` in the channels'
own schemas, real tickers (``SERIES-YYMONDDHHMM-MM``, US Eastern), the real
T-0008 binding, strategy and grid, and the real Amendment 7 settlement math.
Only the MLflow client under the trial counter is faked.
"""
from __future__ import annotations

import pandas as pd
import pytest

import funnel.d3_sweep as d3_sweep_module
from cornucopia.kalshi.backfill_schemas import (
    BACKFILL_SCHEMAS,
    CHANNEL_KALSHI_CANDLES,
    CHANNEL_KALSHI_RESOLUTIONS_HIST,
)
from cornucopia.recorder import schemas as S
from costs.fees import kalshi_trade_fee_usd
from funnel.bindings import BINDINGS
from funnel.d3_sweep import D3_LABEL_HORIZON_ROWS, D3SettlementSweepRunner
from sweep.grid import ParameterGrid
from tests.funnel.fakes import build_rig, make_registry
from tributes.calibration.kalshi_15m_favourite import parse_settlement_time

BINDING = BINDINGS["T-0008"]
#: The registered point and one neighbour (a sweep needs >= 2 configurations);
#: both trade identically on every market below.
REGISTERED = ParameterGrid([
    {"lead_minutes": 8, "band_lo": 85, "band_hi": 93},
    {"lead_minutes": 8, "band_lo": 88, "band_hi": 93},
])
#: A market that trades and wins on 09-17, so a sweep whose markets under
#: test do not trade still has a defined Sharpe to select on.
CONTROL_SETTLE = "2026-09-17T16:00:00Z"


def ticker(series: str, settle_utc: str) -> str:
    """The real Kalshi ticker for a market settling at ``settle_utc``."""
    et = pd.Timestamp(settle_utc).tz_convert("America/New_York")
    name = f"{series}-{et.strftime('%y%b%d%H%M').upper()}-{et.strftime('%M')}"
    assert parse_settlement_time(name) == pd.Timestamp(settle_utc)
    return name


def _candle(market, known_ts, bid, ask):
    return {
        S.VENUE: "KALSHI", S.SYMBOL: market, S.EVENT_TS: known_ts, S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: False, S.YES_BID_CLOSE: float(bid), S.YES_ASK_CLOSE: float(ask),
        S.PRICE_CLOSE: float("nan"), S.VOLUME: 1.0, S.OPEN_INTEREST: 1.0,
    }


def _resolution(market, known_ts, result):
    price = {"yes": 100.0, "no": 0.0, "void": float("nan")}[result]
    return {
        S.VENUE: "KALSHI", S.SYMBOL: market, S.EVENT_TS: known_ts, S.KNOWN_TS: known_ts,
        S.EVENT_TS_IMPUTED: False, S.RESULT: result, S.SETTLEMENT_PRICE: price,
    }


def market_rows(settle_utc, *, bid=86, ask=90, result="yes", settle_after_s=30, lead=8):
    """Candles every minute from T-12 to T-1 (ask at T-lead as given; elsewhere
    a 50/50 book), plus a resolution ``settle_after_s`` after T (or None)."""
    settle = pd.Timestamp(settle_utc)
    market = ticker("KXBTC15M", settle_utc)
    candles = []
    for minutes_before in range(12, 0, -1):
        ts = settle - pd.Timedelta(minutes=minutes_before)
        if minutes_before == lead:
            candles.append(_candle(market, ts, bid, ask))
        else:
            candles.append(_candle(market, ts, 48, 52))
    res = None
    if result is not None:
        res = _resolution(market, settle + pd.Timedelta(seconds=settle_after_s), result)
    return market, candles, res


#: A quiet 50/50 market on another day, so every frame spans two UTC days
#: (the runner refuses one — a single row cannot be judged).
FILLER_SETTLE = "2026-09-16T16:00:00Z"


def frames_for(*markets):
    markets = markets + (market_rows(FILLER_SETTLE, bid=48, ask=52),)
    candles, resolutions, names = [], [], []
    for market, rows, res in markets:
        names.append(market)
        candles.extend(rows)
        if res is not None:
            resolutions.append(res)
    frames = {CHANNEL_KALSHI_CANDLES: pd.DataFrame(candles)}
    frames[CHANNEL_KALSHI_CANDLES] = BACKFILL_SCHEMAS[CHANNEL_KALSHI_CANDLES].validate(
        frames[CHANNEL_KALSHI_CANDLES]
    )
    if resolutions:
        frames[CHANNEL_KALSHI_RESOLUTIONS_HIST] = BACKFILL_SCHEMAS[
            CHANNEL_KALSHI_RESOLUTIONS_HIST
        ].validate(pd.DataFrame(resolutions))
    return frames, names


def runner(frames, symbols, *, grid=REGISTERED, registry=None):
    registry = registry if registry is not None else make_registry()[0]
    return D3SettlementSweepRunner(
        grid=grid, strategy_factory=BINDING.strategy_factory, symbols=symbols,
        frames=frames, registry=registry, tribute_id="T-0008", family="calibration",
        district="D3", git_sha="abc1234",
    ), registry


def _cost(entry_cents):
    return entry_cents / 100.0 + kalshi_trade_fee_usd(contracts=1, yes_price_cents=int(entry_cents))


# -- known answers --------------------------------------------------------------


def test_a_yes_favourite_that_settles_yes_earns_the_known_amount():
    frames, names = frames_for(market_rows("2026-09-15T16:00:00Z", bid=86, ask=90, result="yes"))
    outcome = runner(frames, names)[0].run()

    entry = 91.0  # ask close 90 + Amendment 7's 1 cent
    pnl = (100.0 - entry) / 100.0 - kalshi_trade_fee_usd(contracts=1, yes_price_cents=91)
    cell = outcome.detail["selected_cell"]
    assert cell["settled"] == 1 and cell["wins"] == 1
    assert cell["pnl_usd"] == pytest.approx(pnl)
    matrix = outcome.sweep_output.matrix
    assert matrix.shape == (2, 2)  # 09-15 and the filler's 09-16; two cells
    assert matrix[0, 0] == pytest.approx(pnl / _cost(entry))
    assert matrix[1, 0] == 0.0
    assert outcome.n_trades == 1


def test_a_no_favourite_that_settles_yes_loses_its_stake_and_fee():
    # YES bid 8 / ask 12 -> NO ask = 100 - 8 = 92, inside [85, 93]: buy NO.
    frames, names = frames_for(market_rows("2026-09-15T16:00:00Z", bid=8, ask=12, result="yes"))
    cell = runner(frames, names)[0].run().detail["selected_cell"]
    entry = 93.0
    assert cell["settled"] == 1 and cell["wins"] == 0
    assert cell["pnl_usd"] == pytest.approx(-entry / 100.0 - kalshi_trade_fee_usd(contracts=1, yes_price_cents=93))


def test_out_of_band_markets_do_not_trade():
    frames, names = frames_for(
        market_rows("2026-09-15T16:00:00Z", bid=70, ask=74, result="yes"),
        market_rows(CONTROL_SETTLE),
    )
    outcome = runner(frames, names)[0].run()
    assert outcome.detail["selected_cell"]["orders"] == 1  # the control only
    assert outcome.sweep_output.matrix[0, 0] == 0.0


def test_unresolved_and_void_are_counted_and_never_returned():
    frames, names = frames_for(
        market_rows("2026-09-15T16:00:00Z", result=None),
        market_rows("2026-09-15T16:15:00Z", result="void"),
        market_rows(CONTROL_SETTLE),
    )
    outcome = runner(frames, names)[0].run()
    cell = outcome.detail["selected_cell"]
    assert (cell["unresolved"], cell["void"], cell["settled"]) == (1, 1, 1)
    assert (outcome.sweep_output.matrix[0, :] == 0.0).all()  # 09-15 returns nothing


def test_a_resolution_known_before_the_entry_is_refused_not_credited():
    frames, names = frames_for(
        market_rows("2026-09-15T16:00:00Z", result="yes", settle_after_s=-9 * 60),
        market_rows(CONTROL_SETTLE, result="no"),
    )
    outcome = runner(frames, names)[0].run()
    cell = outcome.detail["selected_cell"]
    assert cell["refused_settled_before_entry"] == 1
    assert cell["settled"] == 1 and cell["pnl_usd"] < 0  # only the control, a loss
    assert outcome.sweep_output.matrix[0, 0] == 0.0


# -- the clock ------------------------------------------------------------------


def test_one_row_per_utc_day_booked_on_the_settlement_day():
    frames, names = frames_for(
        market_rows("2026-09-15T16:00:00Z", result="yes"),
        market_rows("2026-09-17T16:00:00Z", result="no"),
        # Enters 23:52 on the 18th, settles 00:00:30 on the 19th.
        market_rows("2026-09-19T00:00:00Z", result="yes"),
    )
    outcome = runner(frames, names)[0].run()
    days = [d.date().isoformat() for d in outcome.returns_index]
    assert days == ["2026-09-15", "2026-09-16", "2026-09-17", "2026-09-18", "2026-09-19"]
    col = outcome.sweep_output.matrix[:, 0]
    assert col[0] > 0 and col[1] == 0 and col[2] < 0 and col[3] == 0 and col[4] > 0
    assert outcome.label_horizon_bars == outcome.embargo_bars == D3_LABEL_HORIZON_ROWS
    assert (outcome.data_start, outcome.data_end) == ("2026-09-15", "2026-09-18")


# -- the counter and what the strategy may see ------------------------------------


def test_every_cell_is_a_registered_trial_before_any_order_is_priced(monkeypatch):
    frames, names = frames_for(market_rows("2026-09-15T16:00:00Z"))
    grid = BINDING.grid()
    sweep, registry = runner(frames, names, grid=grid)
    seen = []
    real = d3_sweep_module.settle_order

    def spy(order, candles, resolution):
        seen.append(registry.trial_count(family="calibration", district="D3"))
        return real(order, candles, resolution)

    monkeypatch.setattr(d3_sweep_module, "settle_order", spy)
    outcome = sweep.run()
    assert seen and all(n == len(grid) for n in seen)
    assert len(outcome.trials) == outcome.planned_cells == len(grid)


def test_cells_the_strategy_rejects_still_count_and_are_reported_failed():
    """The registered ±50% grid perturbs band_lo/band_hi past 1..99 — those
    cells cannot be built, and every one of them is still a spent trial."""
    frames, names = frames_for(market_rows("2026-09-15T16:00:00Z"))
    grid = BINDING.grid()
    outcome = runner(frames, names, grid=grid)[0].run()
    failed = [t for t in outcome.trials if t.status == "failed"]
    assert len(outcome.trials) == len(grid)
    assert failed, "the ±50% grid is expected to contain unbuildable cells"
    assert outcome.detail["n_failed_cells"] == len(failed)
    assert outcome.sweep_output.matrix.shape[1] == len(grid) - len(failed)
    for cell in outcome.detail["per_cell"]:
        if cell["status"] == "failed":
            assert "ValueError" in cell["error"]


def test_the_strategy_is_offered_candles_only():
    frames, names = frames_for(market_rows("2026-09-15T16:00:00Z"))
    channels = set()

    def factory(params, symbols):
        inner = BINDING.strategy_factory(params, symbols)

        def strategy(ctx):
            channels.add(ctx.event.channel)
            return inner(ctx)

        return strategy

    sweep = D3SettlementSweepRunner(
        grid=REGISTERED, strategy_factory=factory, symbols=names, frames=frames,
        registry=make_registry()[0], tribute_id="T-0008", family="calibration",
        district="D3", git_sha="abc1234",
    )
    sweep.run()
    assert channels == {CHANNEL_KALSHI_CANDLES}


def test_a_sweep_runs_once():
    frames, names = frames_for(market_rows("2026-09-15T16:00:00Z"))
    sweep = runner(frames, names)[0]
    sweep.run()
    with pytest.raises(RuntimeError, match="already run"):
        sweep.run()


def test_a_single_day_is_a_refusal_before_anything_is_registered():
    registry, _ = make_registry()
    market, rows, res = market_rows("2026-09-15T16:00:00Z")
    frames = {CHANNEL_KALSHI_CANDLES: pd.DataFrame(rows)}
    with pytest.raises(ValueError, match="two UTC days"):
        runner(frames, [market], registry=registry)
    assert registry.trial_count(family="calibration", district="D3") == 0


def test_no_candles_is_a_refusal_before_anything_is_registered():
    registry, fake = make_registry()
    with pytest.raises(ValueError, match="kalshi_candles"):
        D3SettlementSweepRunner(
            grid=REGISTERED, strategy_factory=BINDING.strategy_factory, symbols=[],
            frames={}, registry=registry, tribute_id="T-0008", family="calibration",
            district="D3", git_sha="abc1234",
        )
    assert registry.trial_count(family="calibration", district="D3") == 0


# -- wiring -----------------------------------------------------------------------


def test_only_t0008_is_a_settlement_sweep():
    assert BINDING.sweep_kind == "d3_settlement"
    assert BINDINGS["T-0002"].sweep_kind == "arena"
    assert BINDINGS["T-0007"].sweep_kind == "arena"


def test_the_whole_funnel_judges_a_d3_sweep_without_touching_the_holdout(tmp_path):
    days = pd.date_range("2026-08-01T16:00:00Z", periods=40, freq="D")
    markets = []
    for i, day in enumerate(days):
        for k, minute in enumerate((0, 15, 30)):
            settle = (day + pd.Timedelta(minutes=minute)).isoformat()
            result = "yes" if (i + k) % 9 else "no"
            markets.append(market_rows(settle, result=result))
    frames, names = frames_for(*markets)

    def factory(registry, tribute_id):
        return D3SettlementSweepRunner(
            grid=ParameterGrid([
                {"lead_minutes": 8, "band_lo": 85, "band_hi": 93},
                {"lead_minutes": 8, "band_lo": 88, "band_hi": 93},
                {"lead_minutes": 8, "band_lo": 85, "band_hi": 90},
            ]),
            strategy_factory=BINDING.strategy_factory, symbols=names, frames=frames,
            registry=registry, tribute_id=tribute_id, family="carry", district="D1",
            git_sha="abc1234",
        )

    record = build_rig(tmp_path, runner_factory=factory, tribute_id="T-0981").run()
    assert record.n_trials_registered == 3
    assert record.holdout_status.startswith("not run")
    verdict = record.artifact("gamemaker.verdict").payload
    assert verdict["n_trials"] >= 3
    assert {g["gate"] for g in verdict["gates"]} >= {"dsr", "pbo", "purged_cv"}


# -- through funnel.assembly.plan, the path a real run takes ------------------------


@pytest.fixture
def t0008_plan(tmp_path, monkeypatch):
    import dataclasses

    from cornucopia.loaders.store import MemoryStore
    from funnel.assembly import plan
    from holdout import crystallize
    from intake.registrar import snapshot_into_manifest_text
    from tests.funnel.gauntlet_rig import REPO_ROOT, fake_registry

    # The universe resolver lists only markets with a resolution in the store
    # (funnel.bindings.resolve_t0008_markets); this one's lands after the
    # run's data end, so inside the window it is still open -> "unresolved".
    market, rows, res = market_rows("2026-09-18T16:00:00Z")
    res = {**res, S.EVENT_TS: pd.Timestamp("2026-09-21T00:00:00Z"),
           S.KNOWN_TS: pd.Timestamp("2026-09-21T00:00:00Z")}
    late = (market, rows, res)
    frames, names = frames_for(
        market_rows("2026-09-15T16:00:00Z"),
        market_rows(CONTROL_SETTLE, result="no"),
        late,
    )
    store = MemoryStore(BACKFILL_SCHEMAS)
    for channel, frame in frames.items():
        store.ingest(channel, frame)
    monkeypatch.setitem(
        BINDINGS, "T-0008",
        dataclasses.replace(
            BINDING, symbol_resolver=lambda asof: tuple(names), store_factory=lambda: store
        ),
    )
    manifest = REPO_ROOT / "tributes" / "calibration" / "T-0008-kalshi-15m-favourite.md"
    boundary = crystallize("D3", pd.Timestamp("2026-09-25", tz="UTC"))
    path = tmp_path / manifest.name
    path.write_text(
        snapshot_into_manifest_text(manifest.read_text(encoding="utf-8"), boundary.to_snapshot()),
        encoding="utf-8",
    )
    registry = fake_registry()[0]
    return plan(path, registry=registry, data_end=pd.Timestamp("2026-09-20", tz="UTC")), registry


def test_the_plan_builds_the_settlement_runner_and_never_the_arena_cost_model(t0008_plan):
    run_plan, registry = t0008_plan
    assert run_plan.label_horizon_bars == D3_LABEL_HORIZON_ROWS
    assert "one UTC day" in run_plan.horizon_note
    sweep = run_plan.sweep_runner()
    assert isinstance(sweep, D3SettlementSweepRunner)
    assert registry.trial_count(family="calibration", district="D3") == 0  # built, not run
    assert CHANNEL_KALSHI_RESOLUTIONS_HIST in run_plan.data.frames  # the credit source is loaded
    outcome = sweep.run()
    assert len(outcome.trials) == run_plan.planned_cells
    assert registry.trial_count(family="calibration", district="D3") == run_plan.planned_cells
    cell = outcome.detail["selected_cell"]
    assert cell["unresolved"] == 1 and cell["settled"] >= 2
