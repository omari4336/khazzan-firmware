"""Train the forecast model (RQ1: predict hours_to_empty from sensor readings only).

usage (from khazzan/):
    python ml/train_forecast.py [--train data/sim_train] [--houses N] [--seed 1] [--out models/]

Reads training data only. Passing a sim_test or real folder raises an error.
Inside the chosen training houses, 15% of houses are held out for early stopping.
"""
from __future__ import annotations

import argparse
import json
import pickle
import random
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import (FEATURE_COLUMNS, TARGET, build_dataset, check_training_path,  # noqa: E402
                      list_households)

VAL_FRAC = 0.15
LGB_PARAMS = {
    "objective": "l1",
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_child_samples": 50,
    "feature_fraction": 0.8,
    "verbosity": -1,
    "deterministic": True,
    "force_col_wise": True,
}
NUM_BOOST_ROUND = 2000
EARLY_STOPPING = 100


def split_houses(all_ids, n_houses, seed, val_frac=VAL_FRAC, has_rows=None):
    """Pick n_houses at random (by seed), then hold out val_frac of them. Returns (train, val) id lists.

    has_rows: optional set of ids with usable rows; validation houses are taken from these
    so early stopping always has data.
    """
    all_ids = sorted(all_ids)
    if n_houses is None or n_houses >= len(all_ids):
        n_houses = len(all_ids)
    rng = np.random.default_rng(seed)
    chosen = [str(x) for x in rng.choice(all_ids, size=n_houses, replace=False)]
    n_val = max(1, int(round(val_frac * n_houses)))
    pool = [h for h in chosen if has_rows is None or h in has_rows]
    val = sorted(pool[:n_val])
    train = sorted(h for h in chosen if h not in val)
    assert not set(train) & set(val)
    return train, val


def train_model(df, n_houses=None, seed=1, all_ids=None, verbose=True):
    """Fit LightGBM on a random subset of houses from a features DataFrame. Returns (booster, config).

    all_ids: every house in the dataset folder (some may have no usable rows); defaults to the ids in df.
    """
    random.seed(seed)
    np.random.seed(seed)
    if all_ids is None:
        all_ids = df["household_id"].unique()
    train_ids, val_ids = split_houses(all_ids, n_houses, seed, has_rows=set(df["household_id"].unique()))
    tr = df[df.household_id.isin(train_ids)]
    va = df[df.household_id.isin(val_ids)]

    params = dict(LGB_PARAMS, seed=seed, bagging_seed=seed, feature_fraction_seed=seed, data_random_seed=seed)
    dtr = lgb.Dataset(tr[FEATURE_COLUMNS], tr[TARGET], free_raw_data=False)
    dva = lgb.Dataset(va[FEATURE_COLUMNS], va[TARGET], reference=dtr)
    t0 = time.time()
    booster = lgb.train(
        params, dtr, num_boost_round=NUM_BOOST_ROUND, valid_sets=[dva], valid_names=["val"],
        callbacks=[lgb.early_stopping(EARLY_STOPPING, verbose=False),
                   lgb.log_evaluation(200 if verbose else 0)],
    )
    secs = time.time() - t0
    config = {
        "n_houses": len(train_ids) + len(val_ids),
        "n_houses_with_rows": int(df.loc[df.household_id.isin(train_ids + val_ids), "household_id"].nunique()),
        "seed": seed,
        "train_houses": train_ids,
        "val_houses": val_ids,
        "n_train_rows": int(len(tr)),
        "n_val_rows": int(len(va)),
        "features": list(FEATURE_COLUMNS),
        "target": TARGET,
        "params": params,
        "num_boost_round": NUM_BOOST_ROUND,
        "early_stopping_rounds": EARLY_STOPPING,
        "best_iteration": int(booster.best_iteration),
        "val_mae_h": float(booster.best_score["val"]["l1"]),
        "train_seconds": round(secs, 1),
    }
    if verbose:
        print(f"  {config['n_houses']} houses ({len(train_ids)} train / {len(val_ids)} val), "
              f"{len(tr):,} rows, best_iter={config['best_iteration']}, val MAE={config['val_mae_h']:.2f} h, "
              f"{secs:.1f}s")
    return booster, config


def save_model(booster, config, out_dir, name=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = name or f"forecast_lgbm_{config['n_houses']}houses_seed{config['seed']}"
    with open(out / f"{name}.pkl", "wb") as fh:
        pickle.dump({"model": booster, "features": config["features"], "config": config}, fh)
    (out / f"{name}.json").write_text(json.dumps(config, indent=2))
    return out / f"{name}.pkl"


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--train", "--data", dest="train", default="data/sim_train")
    p.add_argument("--houses", type=int, default=None, help="number of training houses (default: all)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", default="models")
    p.add_argument("--link", default="wifi")
    p.add_argument("--rebuild-features", action="store_true")
    a = p.parse_args(argv)

    data_dir = check_training_path(a.train)
    df = build_dataset(data_dir, a.link, rebuild=a.rebuild_features)
    all_ids = [h.name for h in list_households(data_dir)]
    booster, config = train_model(df, a.houses, a.seed, all_ids=all_ids)
    config["train_path"] = str(data_dir)
    path = save_model(booster, config, a.out)
    print(f"saved {path}")
    return path


if __name__ == "__main__":
    main()
