"""Learning curve: how forecast error changes with the number of training houses.

usage (from khazzan/): python ml/learning_curve.py [--train data/sim_train] [--test data/sim_test]

Trains on 25, 50, 100, 150, 200 training houses, 3 random house subsets each (seeds 1, 2, 3),
and scores every model on the SAME test houses. The 200-house run with the best VALIDATION
score (never the test score) is kept as models/forecast_lgbm_best.pkl.

Note: at 200 houses every seed uses all houses; only the 15% validation split differs.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate import check_no_overlap, error_metrics, predict  # noqa: E402
from features import build_dataset, check_training_path, list_households  # noqa: E402
from train_forecast import save_model, train_model  # noqa: E402

SIZES = (25, 50, 100, 150, 200)
SEEDS = (1, 2, 3)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--train", default="data/sim_train")
    p.add_argument("--test", default="data/sim_test")
    p.add_argument("--models", default="models")
    p.add_argument("--results", default="results")
    a = p.parse_args(argv)

    train_dir = check_training_path(a.train)
    train_df = build_dataset(train_dir)
    test_df = build_dataset(a.test)
    all_ids = [h.name for h in list_households(train_dir)]

    rows, best = [], None
    t_all = time.time()
    for size in SIZES:
        for seed in SEEDS:
            booster, cfg = train_model(train_df, size, seed, all_ids=all_ids, verbose=False)
            cfg["train_path"] = str(train_dir)
            path = save_model(booster, cfg, a.models)
            obj = {"model": booster, "features": cfg["features"], "config": cfg}
            check_no_overlap(obj, test_df.household_id.unique())
            m = error_metrics(predict(obj, test_df))
            lgb = m[m.method == "lightgbm"].set_index("segment")
            row = {"size": size, "seed": seed, "n_train_rows": cfg["n_train_rows"],
                   "best_iteration": cfg["best_iteration"], "val_mae_h": cfg["val_mae_h"],
                   "train_seconds": cfg["train_seconds"]}
            for seg in lgb.index:
                row[f"mae_{seg}"] = lgb.loc[seg, "mae_h"]
            rows.append(row)
            print(f"size={size:3d} seed={seed}  test MAE={row['mae_overall']:.2f} h  "
                  f"(0-24 {row['mae_0-24h']:.2f} | 24-72 {row['mae_24-72h']:.2f} | 72-168 {row['mae_72-168h']:.2f})  "
                  f"val={cfg['val_mae_h']:.2f}  iters={cfg['best_iteration']}  {cfg['train_seconds']}s")
            if size == max(SIZES) and (best is None or cfg["val_mae_h"] < best[0]):
                best = (cfg["val_mae_h"], path)
    base = m[m.method == "naive_baseline"].set_index("segment")   # same test rows for every model

    lc = pd.DataFrame(rows)
    out = Path(a.results); out.mkdir(parents=True, exist_ok=True)
    lc.to_csv(out / "learning_curve.csv", index=False, float_format="%.4f")

    summ = lc.groupby("size")["mae_overall"].agg(["mean", "std"])
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.errorbar(summ.index, summ["mean"], yerr=summ["std"], marker="o", capsize=4, label="LightGBM (mean ± std, 3 subsets)")
    ax.axhline(base.loc["overall", "mae_h"], ls="--", color="gray", label=f"naive baseline ({base.loc['overall', 'mae_h']:.1f} h)")
    ax.set_xlabel("number of training houses"); ax.set_ylabel("test MAE (hours)")
    ax.set_title(f"Learning curve: hours_to_empty on {test_df.household_id.nunique()} test houses")
    ax.set_ylim(0, None); ax.set_xticks(list(SIZES)); ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(out / "learning_curve.png", dpi=130); plt.close(fig)

    shutil.copy(best[1], Path(a.models) / "forecast_lgbm_best.pkl")
    shutil.copy(best[1].with_suffix(".json"), Path(a.models) / "forecast_lgbm_best.json")
    print("\nmean +/- std test MAE by size:")
    print(lc.groupby("size")[[c for c in lc.columns if c.startswith("mae_")]].agg(["mean", "std"]).round(2).to_string())
    print(f"\nbaseline overall MAE {base.loc['overall', 'mae_h']:.2f} h")
    print(f"best 200-house model (by validation MAE): {best[1].name} -> forecast_lgbm_best.pkl")
    print(f"total {time.time() - t_all:.0f}s")


if __name__ == "__main__":
    main()
