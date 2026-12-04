"""Leakage and data-split checks for the forecast pipeline.

run (from khazzan/): python -m pytest -q ml/tests
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ML = Path(__file__).resolve().parents[1]
ROOT = ML.parent
sys.path.insert(0, str(ML))

from khazzan_sim.generate import generate_dataset  # noqa: E402
from khazzan_sim.io import load_readings, load_truth  # noqa: E402

import train_forecast  # noqa: E402
from evaluate import check_no_overlap  # noqa: E402
from features import (FEATURE_COLUMNS, build_features, check_training_path,  # noqa: E402
                      features_from_readings, list_households, load_meta, tank_setup)


@pytest.fixture(scope="module")
def tiny_house(tmp_path_factory):
    """One simulated house (12 days), so the tests do not depend on data/ existing."""
    out = tmp_path_factory.mktemp("sim_tiny")
    generate_dataset(str(out), n_households=1, days=12, seed=3, link_names=("wifi",),
                     id_prefix="tt", fmt="parquet")
    return list_households(out)[0]


# (a) no look-ahead -----------------------------------------------------------------

@pytest.mark.parametrize("cutoff_h", [80, 150, 201])
def test_features_do_not_use_future_readings(tiny_house, cutoff_h):
    reads = load_readings(tiny_house, "wifi")
    setup = tank_setup(load_meta(tiny_house))
    full = features_from_readings(reads, setup)

    cutoff = reads["timestamp"].iloc[0] + pd.Timedelta(hours=cutoff_h)
    cut = features_from_readings(reads[reads["timestamp"] <= cutoff], setup)

    common = full.index[full.index <= cutoff]
    assert len(common) == len(cut) and len(common) > 0
    pd.testing.assert_frame_equal(full.loc[common], cut.loc[common], check_freq=False)


def test_corrupting_future_readings_changes_nothing_before_t(tiny_house):
    """Stronger version: scramble every reading after t and check rows <= t are identical."""
    reads = load_readings(tiny_house, "wifi")
    setup = tank_setup(load_meta(tiny_house))
    cutoff = reads["timestamp"].iloc[0] + pd.Timedelta(hours=120)
    bad = reads.copy()
    after = bad["timestamp"] > cutoff
    bad.loc[after, "distance_mm"] = np.random.default_rng(0).uniform(0, 2000, after.sum())
    a = features_from_readings(reads, setup)
    b = features_from_readings(bad, setup)
    keep = a.index <= cutoff
    pd.testing.assert_frame_equal(a[keep], b[keep], check_freq=False)
    assert not a[~keep].equals(b[~keep])        # sanity: the scrambling did change later rows


# (b) no truth columns as features ---------------------------------------------------

def test_no_truth_column_in_feature_list(tiny_house):
    truth_cols = set(load_truth(tiny_house).columns) - {"timestamp"}
    assert not truth_cols & set(FEATURE_COLUMNS), truth_cols & set(FEATURE_COLUMNS)
    for extra in ("household_id", "hours_to_empty", "supply_on", "tanker_on",
                  "hours_to_next_supply", "runs_out_before_supply"):
        assert extra not in FEATURE_COLUMNS


def test_built_features_match_feature_list(tiny_house):
    df = build_features(tiny_house, filter_rows=False)
    assert list(df[FEATURE_COLUMNS].columns) == FEATURE_COLUMNS
    saved = ROOT / "models" / "forecast_lgbm_best.json"
    if saved.exists():
        import json
        assert json.loads(saved.read_text())["features"] == FEATURE_COLUMNS


# (c) train / test houses never overlap ----------------------------------------------

def test_house_split_is_disjoint():
    ids = [f"tr_{i:03d}" for i in range(200)]
    for n in (25, 50, 100, 150, 200):
        for seed in (1, 2, 3):
            tr, va = train_forecast.split_houses(ids, n, seed)
            assert not set(tr) & set(va)
            assert len(tr) + len(va) == n
            assert set(tr) | set(va) <= set(ids)


def test_overlap_check_rejects_shared_house():
    obj = {"config": {"train_houses": ["a", "b"], "val_houses": ["c"]}}
    check_no_overlap(obj, ["x", "y"])
    with pytest.raises(ValueError):
        check_no_overlap(obj, ["x", "c"])


def test_real_train_and_test_folders_do_not_share_ids():
    tr, te = ROOT / "data" / "sim_train", ROOT / "data" / "sim_test"
    if not (tr.exists() and te.exists()):
        pytest.skip("data/sim_train or data/sim_test not generated")
    tr_ids = {load_meta(h)["household"]["household_id"] for h in list_households(tr)}
    te_ids = {load_meta(h)["household"]["household_id"] for h in list_households(te)}
    assert tr_ids and te_ids and not tr_ids & te_ids


# (d) the guard rejects held-out data ------------------------------------------------

@pytest.mark.parametrize("path", ["data/sim_test", "data/real", "data/sim_test/te_000",
                                  "data/sim_leak_test", "data/scenarios_test", "data/test"])
def test_guard_rejects_held_out_paths(path):
    with pytest.raises(ValueError, match="refusing to train"):
        check_training_path(path)


def test_train_script_refuses_sim_test(tmp_path):
    with pytest.raises(ValueError, match="refusing to train"):
        train_forecast.main(["--train", "data/sim_test", "--out", str(tmp_path)])
    assert not list(tmp_path.iterdir())        # nothing was trained or saved


@pytest.mark.parametrize("path", ["data/sim_train", "data/sim_leak_train"])
def test_guard_accepts_training_path(path):
    check_training_path(path)


# live mode (received_at <= t) ----------------------------------------------------------

def test_live_equals_ideal_without_delays(tiny_house):
    from features import live_hourly
    reads = load_readings(tiny_house, "wifi").copy()
    reads["received_at"] = reads["received_at"].where(reads["received_at"].isna(), reads["timestamp"])
    setup = tank_setup(load_meta(tiny_house))
    pd.testing.assert_frame_equal(live_hourly(reads, setup, features_from_readings),
                                  features_from_readings(reads, setup), check_freq=False)


def test_live_row_ignores_readings_that_arrive_later(tiny_house):
    """Delay every reading in a 3 h block by 5 h: live rows inside the block must not see them."""
    from features import live_hourly
    reads = load_readings(tiny_house, "wifi").copy()
    setup = tank_setup(load_meta(tiny_house))
    t0 = reads["timestamp"].iloc[0] + pd.Timedelta(hours=100)
    blk = (reads["timestamp"] > t0) & (reads["timestamp"] <= t0 + pd.Timedelta(hours=3))
    reads.loc[blk, "received_at"] = t0 + pd.Timedelta(hours=8)
    live = live_hourly(reads, setup, features_from_readings)
    t = t0 + pd.Timedelta(hours=2)
    expected = features_from_readings(reads[reads["timestamp"] <= t0], setup, until=t).loc[t]
    pd.testing.assert_series_equal(live.loc[t], expected, check_names=False)
