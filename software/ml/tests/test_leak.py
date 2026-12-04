"""Leakage and split checks for the leak detector.

run (from khazzan/): python -m pytest -q ml/tests
"""
from __future__ import annotations

import json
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

from features import list_households, live_hourly, load_meta, tank_setup  # noqa: E402
from leak_detectors import alarm_state  # noqa: E402
from leak_features import (LABEL, LIVE_LOOKBACK_H, build_leak_features,  # noqa: E402
                           leak_feature_columns, leak_features_from_readings)


@pytest.fixture(scope="module")
def tiny_house(tmp_path_factory):
    out = tmp_path_factory.mktemp("sim_leak_tiny")
    generate_dataset(str(out), n_households=1, days=12, seed=5, link_names=("wifi",),
                     id_prefix="lt", fmt="parquet")
    return list_households(out)[0]


# no look-ahead -------------------------------------------------------------------------

@pytest.mark.parametrize("cutoff_h", [60, 131, 200])
def test_leak_features_do_not_use_future_readings(tiny_house, cutoff_h):
    reads = load_readings(tiny_house, "wifi")
    setup = tank_setup(load_meta(tiny_house))
    full = leak_features_from_readings(reads, setup)
    cutoff = reads["timestamp"].iloc[0] + pd.Timedelta(hours=cutoff_h)
    cut = leak_features_from_readings(reads[reads["timestamp"] <= cutoff], setup)
    common = full.index[full.index <= cutoff]
    pd.testing.assert_frame_equal(full.loc[common], cut.loc[common], check_freq=False)


def test_scrambled_future_does_not_change_past(tiny_house):
    reads = load_readings(tiny_house, "wifi")
    setup = tank_setup(load_meta(tiny_house))
    cutoff = reads["timestamp"].iloc[0] + pd.Timedelta(hours=150)
    bad = reads.copy()
    after = bad["timestamp"] > cutoff
    bad.loc[after, "distance_mm"] = np.random.default_rng(1).uniform(0, 2000, after.sum())
    a, b = leak_features_from_readings(reads, setup), leak_features_from_readings(bad, setup)
    keep = a.index <= cutoff
    pd.testing.assert_frame_equal(a[keep], b[keep], check_freq=False)


def test_live_lookback_window_is_exact(tiny_house):
    """Recomputing from only the last LIVE_LOOKBACK_H hours gives the same row t."""
    reads = load_readings(tiny_house, "wifi")
    setup = tank_setup(load_meta(tiny_house))
    full = leak_features_from_readings(reads, setup)
    t = full.index[-5]
    sub = reads[(reads.timestamp <= t) & (reads.timestamp > t - pd.Timedelta(hours=LIVE_LOOKBACK_H))]
    row = leak_features_from_readings(sub, setup, until=t).loc[t]
    pd.testing.assert_series_equal(full.loc[t], row, check_names=False)


# no truth columns as features --------------------------------------------------------

def test_no_truth_column_in_leak_features(tiny_house):
    truth_cols = set(load_truth(tiny_house).columns) - {"timestamp"}
    feats = set(leak_feature_columns())
    assert not truth_cols & feats, truth_cols & feats
    for c in ("leak_rate_lph", "leak_active", "excluded", "household_id", "supply_on", "tanker_on", "is_empty"):
        assert c not in feats
    df = build_leak_features(tiny_house)
    assert set(leak_feature_columns()) <= set(df.columns)
    for name in ("cusum", "iforest", "lightgbm"):
        cfg = ROOT / "models" / f"leak_{name}.json"
        if cfg.exists():
            used = set(json.loads(cfg.read_text())["features"])
            assert not used & (truth_cols | {LABEL, "excluded"})


# house splits / tuning -----------------------------------------------------------------

def _ids(folder):
    return {load_meta(h)["household"]["household_id"] for h in list_households(folder)}


def test_leak_train_and_test_houses_do_not_overlap():
    tr, te = ROOT / "data" / "sim_leak_train", ROOT / "data" / "sim_leak_test"
    if not (tr.exists() and te.exists()):
        pytest.skip("leak sweep datasets not generated")
    a, b = _ids(tr), _ids(te)
    assert a and b and not a & b


def test_thresholds_not_tuned_on_test_houses():
    te = ROOT / "data" / "sim_leak_test"
    cfgs = [ROOT / "models" / f"leak_{n}.json" for n in ("cusum", "iforest", "lightgbm")]
    if not te.exists() or not all(c.exists() for c in cfgs):
        pytest.skip("leak models or test data missing")
    test_ids = _ids(te)
    for c in cfgs:
        cfg = json.loads(c.read_text())
        assert cfg["val_houses"], "thresholds must be tuned on validation houses"
        assert not set(cfg["val_houses"]) & test_ids
        assert not set(cfg["train_houses"]) & test_ids
        assert not set(cfg["train_houses"]) & set(cfg["val_houses"])
        assert "sim_leak_test" not in cfg["train_path"]


def test_train_leak_refuses_test_path(tmp_path):
    import train_leak
    with pytest.raises(ValueError, match="refusing to train"):
        train_leak.main(["--train", "data/sim_leak_test", "--out", str(tmp_path)])


# alarm logic -------------------------------------------------------------------------------

def test_alarm_needs_k_consecutive_hours_within_one_house():
    df = pd.DataFrame({"household_id": ["a"] * 6 + ["b"] * 3})
    score = np.array([1, 1, 0, 1, 1, 1, 1, 1, 1], float)
    on = alarm_state(df, score, 0.5, 2)
    assert on.tolist() == [False, True, False, False, True, True, False, True, True]
    on3 = alarm_state(df, score, 0.5, 3)
    assert on3.tolist() == [False, False, False, False, False, True, False, False, True]
