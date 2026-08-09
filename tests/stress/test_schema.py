"""The tidy-frame contract, including the column that is deliberately absent.

CLAUDE.md requires a pandera schema on every table. The one design decision
worth a test of its own is the **absence of a timestamp**: a synthetic path has
a step index and no clock, so it structurally cannot be joined to, appended to,
or mistaken for recorded market data (which carries ``event_ts``/``known_ts``
and the two-timestamp rule, SPEC §5). ``strict=True`` turns that from a
convention into an error.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import pandera.errors

from stress.paths import generate_paths
from stress.scenarios import CALM, CRASH, PLAIN_DIFFUSION
from stress.schema import STRESS_PATH_SCHEMA

# pandera raises SchemaError for a failed check and SchemaErrors (plural) for a
# structural violation like an unexpected or missing column. Both are contract
# breaches here, so both are accepted.
SCHEMA_VIOLATION = (pandera.errors.SchemaError, pandera.errors.SchemaErrors)

SEED = 8

EXPECTED_COLUMNS = {
    "scenario",
    "path_id",
    "step",
    "asset",
    "regime",
    "log_return",
    "price",
    "funding_rate",
}


def test_generated_paths_validate_against_the_schema():
    frame = generate_paths(CRASH, 4, 6, SEED).to_frame()
    assert set(frame.columns) == EXPECTED_COLUMNS
    assert len(frame) == 4 * 6 * 3
    STRESS_PATH_SCHEMA.validate(frame)


def test_the_frame_carries_no_timestamp_column():
    frame = generate_paths(CALM, 2, 3, SEED).to_frame()
    assert not [c for c in frame.columns if "ts" in c or "time" in c or "date" in c]
    with_a_clock = frame.assign(event_ts=pd.Timestamp("2026-01-01", tz="UTC"))
    with pytest.raises(SCHEMA_VIOLATION):
        STRESS_PATH_SCHEMA.validate(with_a_clock)


def test_the_frame_round_trips_the_generated_arrays():
    paths = generate_paths(CRASH, 3, 5, SEED)
    frame = paths.to_frame()
    ordered = frame.sort_values(["path_id", "step", "asset"])
    reshaped = ordered["log_return"].to_numpy().reshape(3, 5, 3)
    # to_frame lays assets out in generation order, which is already sorted for
    # BTC/ETH/SOL; assert that rather than assume it.
    assert list(paths.assets) == sorted(paths.assets)
    np.testing.assert_allclose(reshaped, paths.log_returns)


def test_regime_labels_are_names_not_indices():
    frame = generate_paths(CRASH, 5, 40, SEED).to_frame()
    assert set(frame["regime"]) <= {"calm", "stress"}


def test_funding_is_zero_for_a_scenario_without_a_funding_leg():
    frame = generate_paths(PLAIN_DIFFUSION, 2, 3, SEED).to_frame()
    assert (frame["funding_rate"] == 0.0).all()


def test_path_ids_select_a_subset():
    paths = generate_paths(CALM, 10, 4, SEED)
    frame = paths.to_frame(path_ids=[2, 7])
    assert sorted(frame["path_id"].unique()) == [2, 7]
    assert len(frame) == 2 * 4 * 3


def test_out_of_range_path_ids_are_rejected():
    paths = generate_paths(CALM, 3, 4, SEED)
    with pytest.raises(IndexError, match="out of range"):
        paths.to_frame(path_ids=[0, 9])


def test_a_non_positive_price_fails_the_schema():
    frame = generate_paths(CALM, 2, 3, SEED).to_frame()
    frame.loc[0, "price"] = 0.0
    with pytest.raises(SCHEMA_VIOLATION):
        STRESS_PATH_SCHEMA.validate(frame)


@pytest.mark.parametrize("column", ["log_return", "price", "funding_rate"])
def test_a_non_finite_value_fails_the_schema(column):
    frame = generate_paths(CALM, 2, 3, SEED).to_frame()
    frame.loc[0, column] = np.inf
    with pytest.raises(SCHEMA_VIOLATION):
        STRESS_PATH_SCHEMA.validate(frame)


def test_a_missing_column_fails_the_schema():
    frame = generate_paths(CALM, 2, 3, SEED).to_frame().drop(columns=["regime"])
    with pytest.raises(SCHEMA_VIOLATION):
        STRESS_PATH_SCHEMA.validate(frame)


def test_duplicate_path_step_asset_rows_fail_the_schema():
    frame = generate_paths(CALM, 2, 3, SEED).to_frame()
    doubled = pd.concat([frame, frame.head(1)], ignore_index=True)
    with pytest.raises(SCHEMA_VIOLATION):
        STRESS_PATH_SCHEMA.validate(doubled)
