"""The boundary enforced where data is actually read (red-team H2 closed).

Pass I of the red team found that RULES §1's "never loaded" was protected by
convention plus downstream structural absence: the judged/record/LLM layers
could not carry a holdout result, but the READERS had no notion of a holdout
and served holdout-dated rows to anyone who asked. These tests pin the guards
that changed that, at both readers, and — as importantly — pin that the
unclamped reader still works, because a guard that broke QC would have been
removed within a week.
"""
from __future__ import annotations

import pandas as pd
import pytest

from cornucopia.loaders.pit import PITLoader
from cornucopia.recorder import schemas as S
from holdout import HoldoutReachError, crystallize

UTC = "UTC"
REGISTERED = pd.Timestamp("2026-08-12 04:55:00", tz=UTC)


def ts(value: str) -> pd.Timestamp:
    return pd.Timestamp(value, tz=UTC)


class _LoudStore:
    """A store that records whether it was read at all.

    The guard must fire BEFORE the store is touched: if a refusal depended on
    rows coming back, an empty holdout window would quietly train a researcher
    that the request was acceptable, and the guard would first bite on the day
    the data existed — the worst possible day to discover it.
    """

    def __init__(self) -> None:
        self.reads = 0

    def read(self, channel, venue, symbol, start, end):  # noqa: ANN001 - test double
        self.reads += 1
        at = ts("2026-09-01")  # holdout-dated
        return pd.DataFrame(
            [
                {
                    "venue": venue,
                    "symbol": symbol,
                    "event_ts": at,
                    "known_ts": at,
                    "event_ts_imputed": False,
                    "trade_id": "t1",
                    "side": "buy",
                    "price": 50000.0,
                    "size": 1.0,
                }
            ]
        )


def _manifest(**over):
    base = {
        "id": "T-0002",
        "district": "D1",
        "holdout_snapshot": crystallize("D1", REGISTERED).to_snapshot(),
    }
    base.update(over)
    return base


# --- D1 reader: PITLoader


def test_a_clamped_loader_refuses_a_window_past_the_forward_boundary():
    store = _LoudStore()
    loader = PITLoader(store, holdout=crystallize("D1", REGISTERED))
    with pytest.raises(HoldoutReachError):
        loader.load_trades("KRAKEN", "BTC-USD", ts("2026-08-01"), ts("2026-09-01"))
    assert store.reads == 0, "the guard must fire before the store is touched"


def test_a_clamped_loader_still_serves_everything_up_to_the_boundary():
    """The guard must not be a blanket refusal — a boundary that blocked
    legitimate in-sample reads would be routed around, not obeyed."""
    store = _LoudStore()
    loader = PITLoader(store, holdout=crystallize("D1", REGISTERED))
    loader.load_trades("KRAKEN", "BTC-USD", ts("2026-08-01"), REGISTERED)
    assert store.reads == 1


def test_for_tribute_builds_the_clamp_from_the_manifest_snapshot():
    loader = PITLoader.for_tribute(_LoudStore(), _manifest())
    assert loader.holdout is not None
    assert loader.holdout.forward_boundary == REGISTERED
    with pytest.raises(HoldoutReachError):
        loader.load_trades("KRAKEN", "BTC-USD", ts("2026-08-01"), ts("2026-09-01"))


def test_for_tribute_refuses_a_manifest_that_was_never_registered():
    """No snapshot means no enforceable boundary. Refusing is the only honest
    answer; inventing one at read time is the exact move RULES §1 forbids."""
    with pytest.raises(HoldoutReachError, match="never crystallized"):
        PITLoader.for_tribute(_LoudStore(), {"id": "T-9999", "district": "D1"})


def test_an_unclamped_loader_is_unchanged_for_qc_and_ops():
    """QC, recorder health and gap scans read data that belongs to no tribute.
    Forcing them to supply a boundary would teach people to invent boundaries,
    so the unclamped constructor stays — as a named, visible choice."""
    loader = PITLoader(_LoudStore())
    assert loader.holdout is None
    df = loader.load_trades("KRAKEN", "BTC-USD", ts("2026-08-01"), ts("2026-09-01"))
    assert len(df) == 1


# --- D2 reader: the district


def test_the_d2_district_refuses_a_lookback_that_reaches_into_the_fixed_holdout():
    from districts.d2.district import D2District

    district = D2District(holdout=crystallize("D2", REGISTERED))
    with pytest.raises(HoldoutReachError):
        district.bars(ts("2025-03-01"), pd.Timedelta(days=30))


def test_the_d2_district_serves_windows_outside_the_fixed_holdout():
    from districts.d2.district import D2District

    district = D2District(holdout=crystallize("D2", REGISTERED))
    district.bars(ts("2023-06-01"), pd.Timedelta(days=30))  # before the window


def test_an_unclamped_d2_district_is_unchanged():
    from districts.d2.district import D2District

    assert D2District().holdout is None


# --- the linter half: an unreadable snapshot is a holdout nobody can enforce


@pytest.mark.parametrize(
    "broken",
    [
        {"district": "D1"},  # no registration instant
        {"district": "D9", "registered_at": "2026-08-12T04:55:00+00:00"},  # unknown district
        {"district": "D1", "registered_at": "2026-08-12"},  # naive, therefore ambiguous
        "a string, not a boundary",
    ],
)
def test_the_linter_rejects_a_snapshot_that_will_not_parse(broken):
    from tools import lint_manifests as linter

    errors = linter.validate_manifest({"id": "T-9999", "holdout_snapshot": broken})
    assert any("does not parse into an enforceable boundary" in e for e in errors)


def test_the_linter_accepts_a_well_formed_snapshot():
    from tools import lint_manifests as linter

    data = {"id": "T-0002", "holdout_snapshot": crystallize("D1", REGISTERED).to_snapshot()}
    assert not any("holdout_snapshot" in e for e in linter.validate_manifest(data))
