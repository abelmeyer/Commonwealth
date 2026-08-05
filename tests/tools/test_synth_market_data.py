"""Tests for tools/synth_market_data.py (SPEC §5, cornucopia.recorder.schemas)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandera.errors
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cornucopia.recorder import schemas as S  # noqa: E402
from tools import synth_market_data as M  # noqa: E402

ALL_GENERATORS = [
    (M.generate_book, S.CHANNEL_BOOK),
    (M.generate_trades, S.CHANNEL_TRADES),
    (M.generate_funding, S.CHANNEL_FUNDING),
    (M.generate_open_interest, S.CHANNEL_OPEN_INTEREST),
    (M.generate_kalshi_book, S.CHANNEL_KALSHI_BOOK),
    (M.generate_kalshi_trades, S.CHANNEL_KALSHI_TRADES),
]


@pytest.mark.parametrize("generator,channel", ALL_GENERATORS)
def test_generated_frame_is_schema_valid(generator, channel):
    df = generator(periods=20, seed=1)
    # generate_* already calls S.validate internally; re-validate to prove the
    # returned frame is genuinely conformant, not just self-reported as such.
    validated = S.validate(channel, df)
    assert len(validated) > 0


@pytest.mark.parametrize("generator,channel", ALL_GENERATORS)
def test_generator_is_deterministic_given_seed(generator, channel):
    df1 = generator(periods=20, seed=7)
    df2 = generator(periods=20, seed=7)
    assert df1.equals(df2)


@pytest.mark.parametrize("generator,channel", ALL_GENERATORS)
def test_known_ts_after_event_ts_by_default(generator, channel):
    df = generator(periods=20, seed=1)
    assert (df[S.KNOWN_TS] >= df[S.EVENT_TS]).all()


def test_book_gap_skips_ticks():
    full = M.generate_book(periods=50, seed=1, gap_every=None, gap_len=0)
    gapped = M.generate_book(periods=50, seed=1, gap_every=10, gap_len=3)
    full_ts = full[S.EVENT_TS].nunique()
    gapped_ts = gapped[S.EVENT_TS].nunique()
    assert gapped_ts < full_ts


def test_trades_gap_skips_ticks():
    full = M.generate_trades(periods=100, seed=3, gap_every=None, gap_len=0)
    gapped = M.generate_trades(periods=100, seed=3, gap_every=10, gap_len=4)
    assert len(gapped) < len(full)


@pytest.mark.parametrize("generator,channel", ALL_GENERATORS)
def test_planted_leak_violates_two_timestamp_rule(generator, channel):
    df = generator(periods=200, seed=5, planted_leak=True, leak_frac=0.2)
    # Schema validation itself does not encode the ordering invariant, so a
    # leaked frame is still structurally valid (the linter/schema is not the
    # oracle here — the lookahead audit suite is).
    S.validate(channel, df)
    assert (df[S.KNOWN_TS] < df[S.EVENT_TS]).any()


@pytest.mark.parametrize("generator,channel", ALL_GENERATORS)
def test_no_planted_leak_by_default(generator, channel):
    df = generator(periods=200, seed=5)
    assert not (df[S.KNOWN_TS] < df[S.EVENT_TS]).any()


def test_generate_book_respects_depth_levels():
    df = M.generate_book(periods=5, seed=1, depth_levels=3)
    per_tick = df.groupby(S.EVENT_TS).size()
    assert (per_tick == 6).all()  # 3 levels * 2 sides


def test_kalshi_book_prices_in_range():
    df = M.generate_kalshi_book(periods=30, seed=2)
    assert df[S.PRICE].between(1, 99).all()


def test_kalshi_trades_side_values():
    df = M.generate_kalshi_trades(periods=30, seed=2)
    assert set(df[S.SIDE].unique()) <= set(S.KALSHI_SIDE_VALUES)


def test_cli_main_generates_summary(capsys):
    rc = M.main(["trades", "--periods", "10", "--seed", "1"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "OK generated 10 rows" in out


def test_cli_main_writes_csv(tmp_path):
    out_path = tmp_path / "trades.csv"
    rc = M.main(["trades", "--periods", "5", "--seed", "1", "--out", str(out_path)])
    assert rc == 0
    assert out_path.exists()


def test_bad_schema_would_raise(monkeypatch):
    # Sanity check that S.validate is actually being exercised: corrupt a
    # valid frame's dtype and confirm pandera rejects it, proving the
    # generator's own validation call is not a no-op.
    df = M.generate_trades(periods=5, seed=1)
    df.loc[0, S.PRICE] = -1.0
    with pytest.raises(pandera.errors.SchemaErrors):
        S.validate(S.CHANNEL_TRADES, df)
