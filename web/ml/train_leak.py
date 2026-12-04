"""Train the 3 leak detectors and freeze their alarm thresholds (RQ2).

usage (from khazzan/): python ml/train_leak.py [--train data/sim_leak_train] [--out models]

Reads training data only (a sim_test / real path raises). 15% of the training houses are held
out as VALIDATION houses: LightGBM early-stops on them, and every detector's threshold and K
are tuned on them (best detection rate with <= 1 false alarm per house-week). Test houses are
never touched here.

Detectors
  cusum     CUSUM on the hourly minimum 30-min drop rate; reference k tuned on validation too
  iforest   Isolation Forest fit on leak-free usable hours of the training houses
  lightgbm  binary classifier on leak_active, class-weighted, early stopping on validation houses
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import check_training_path, list_households  # noqa: E402
from leak_detectors import DETECTORS, cusum_scores, detector_scores, leak_events, tune_threshold  # noqa: E402
from leak_features import LABEL, build_leak_dataset, leak_feature_columns  # noqa: E402
from train_forecast import split_houses  # noqa: E402

SEED = 1
IF_MAX_ROWS = 150_000
CUSUM_K_QUANTILES = (0.5, 0.6, 0.7, 0.8, 0.9)


def save_detector(obj: dict, out_dir) -> Path:
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    path = out / f"leak_{obj['detector']}.pkl"
    with open(path, "wb") as fh:
        pickle.dump(obj, fh)
    cfg = {k: v for k, v in obj.items() if k not in ("model", "tuning_grid")}
    (out / f"leak_{obj['detector']}.json").write_text(json.dumps(cfg, indent=2, default=float))
    return path


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--train", default="data/sim_leak_train")
    p.add_argument("--out", default="models")
    p.add_argument("--results", default="results")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--rebuild-features", action="store_true")
    a = p.parse_args(argv)

    train_dir = check_training_path(a.train)
    t0 = time.time()
    df = build_leak_dataset(train_dir, workers=a.workers, rebuild=a.rebuild_features)
    df = df.sort_values(["household_id", "timestamp"]).reset_index(drop=True)
    print(f"features: {len(df):,} rows ({time.time() - t0:.0f}s)")
    ids = [h.name for h in list_households(train_dir)]
    tr_ids, va_ids = split_houses(ids, None, SEED)
    tr = df[df.household_id.isin(tr_ids)].reset_index(drop=True)
    va = df[df.household_id.isin(va_ids)].reset_index(drop=True)
    va_events = leak_events(train_dir, va)
    feats = leak_feature_columns()
    use_tr = tr[~tr.excluded]
    print(f"{len(tr_ids)} train / {len(va_ids)} validation houses; "
          f"{len(use_tr):,} usable train hours, leak rate {use_tr[LABEL].mean():.3f}; "
          f"{va_events.observable.sum()}/{len(va_events)} validation leaks observable")

    common = {"features": feats, "train_houses": tr_ids, "val_houses": va_ids, "train_path": str(train_dir),
              "seed": SEED, "tuned_on": "validation houses (15% of training houses)"}
    summary = []
    for det in DETECTORS:
        t1 = time.time()
        obj = {"detector": det, **common}
        if det == "cusum":
            obj.update(features=["min_drop30_mmph_1h"], cusum_col="min_drop30_mmph_1h")
            free = use_tr.loc[~use_tr[LABEL].astype(bool), "min_drop30_mmph_1h"].dropna()
            best = None
            for q in CUSUM_K_QUANTILES:        # reference value k from leak-free TRAIN hours
                k = float(free.quantile(q))
                b, grid = tune_threshold(va, cusum_scores(va, k), va_events)
                if best is None or (b["false_alarms_per_house_week"] <= 1, b["detection_rate"]) > \
                        (best[0]["false_alarms_per_house_week"] <= 1, best[0]["detection_rate"]):
                    best = (b, grid, k, q)
            b, grid, k, q = best
            obj.update(cusum_k=k, cusum_k_quantile=q, model=None)
        elif det == "iforest":
            free = use_tr[~use_tr[LABEL].astype(bool)]
            free = free.sample(min(IF_MAX_ROWS, len(free)), random_state=SEED)
            fill = free[feats].median()
            m = IsolationForest(n_estimators=300, max_samples=4096, random_state=SEED, n_jobs=-1)
            m.fit(free[feats].fillna(fill).to_numpy(np.float32))
            obj.update(model=m, fill_values=fill.to_dict())
            b, grid = tune_threshold(va, detector_scores(obj, va), va_events)
        else:
            use_va = va[~va.excluded]
            pos = use_tr[LABEL].astype(bool)
            params = {"objective": "binary", "learning_rate": 0.05, "num_leaves": 63, "min_child_samples": 50,
                      "feature_fraction": 0.8, "scale_pos_weight": float((~pos).sum() / pos.sum()),
                      "metric": "average_precision", "verbosity": -1, "deterministic": True,
                      "force_col_wise": True, "seed": SEED}
            dtr = lgb.Dataset(use_tr[feats], pos.astype(int))
            dva = lgb.Dataset(use_va[feats], use_va[LABEL].astype(int), reference=dtr)
            m = lgb.train(params, dtr, 2000, valid_sets=[dva], valid_names=["val"],
                          callbacks=[lgb.early_stopping(100, verbose=False)])
            obj.update(model=m, params=params, best_iteration=int(m.best_iteration),
                       val_average_precision=float(m.best_score["val"]["average_precision"]))
            b, grid = tune_threshold(va, detector_scores(obj, va), va_events)
        obj.update(threshold=float(b["threshold"]), K=int(b["K"]),
                   val_detection_rate=float(b["detection_rate"]),
                   val_false_alarms_per_house_week=float(b["false_alarms_per_house_week"]),
                   val_median_delay_h=float(b["median_delay_h"]), train_seconds=round(time.time() - t1, 1))
        path = save_detector(obj, a.out)
        summary.append({k: obj[k] for k in ("detector", "threshold", "K", "val_detection_rate",
                                             "val_false_alarms_per_house_week", "val_median_delay_h",
                                             "train_seconds")})
        print(f"{det}: thr={obj['threshold']:.4g} K={obj['K']}  val detection={obj['val_detection_rate']:.3f}  "
              f"FA/house-week={obj['val_false_alarms_per_house_week']:.2f}  "
              f"delay={obj['val_median_delay_h']:.1f} h  ({obj['train_seconds']}s) -> {path}")
    s = pd.DataFrame(summary)
    s.to_csv(Path(a.results) / "leak_validation_tuning.csv", index=False, float_format="%.4f")
    print(f"total {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
