"""Score a trained forecast model on held-out houses. The only ML script (besides the
learning curve) allowed to read data/sim_test or data/real.

usage (from khazzan/):
    python ml/evaluate.py --model models/forecast_lgbm_best.pkl [--test data/sim_test] [--results results]

Reports, for the LightGBM model and the naive baseline (volume_now / use rate over 24 h):
- MAE and median absolute error overall and per true-horizon bucket (0-24, 24-72, 72-168 h)
- alert accuracy: predicted "runs out before next supply" (prediction < hours_to_next_supply)
  vs truth runs_out_before_supply. hours_to_next_supply is evaluation context only, never a feature.
"""
from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import MAX_TARGET_H, TARGET, build_dataset  # noqa: E402

BUCKETS = [(0, 24), (24, 72), (72, 168)]
METHODS = {"lightgbm": "pred_model", "naive_baseline": "pred_baseline"}
EMPTY_TARGET_H = 1.0     # strict table: drop rows where the tank is already (almost) empty


def row_subsets(df):
    """{'all': every row, 'excl_empty': rows where the tank is not already empty}.

    Empty = truth is_empty, or target < 1 h. Those rows are easy (predict ~0) and flatter the score.
    """
    empty = df["is_empty"].fillna(False).astype(bool) | (df[TARGET] < EMPTY_TARGET_H)
    return {"all": df, "excl_empty": df[~empty]}


def load_model(path):
    with open(path, "rb") as fh:
        return pickle.load(fh)


def check_no_overlap(model_obj, test_ids):
    """Raise if any test house was used for training or validation."""
    cfg = model_obj["config"]
    used = set(cfg["train_houses"]) | set(cfg["val_houses"])
    clash = used & set(test_ids)
    if clash:
        raise ValueError(f"{len(clash)} test houses were used in training, e.g. {sorted(clash)[:5]}")


def predict(model_obj, df):
    """Adds pred_model and pred_baseline, both clipped to the valid target range [0, 168] h."""
    out = df.copy()
    out["pred_model"] = np.clip(model_obj["model"].predict(df[model_obj["features"]],
                                                           num_iteration=model_obj["model"].best_iteration),
                                0, MAX_TARGET_H)
    out["pred_baseline"] = df["naive_baseline"].clip(0, MAX_TARGET_H)
    return out


def bucket_mask(df, lo, hi):
    hi_ok = df[TARGET] <= hi if hi == BUCKETS[-1][1] else df[TARGET] < hi
    return (df[TARGET] >= lo) & hi_ok


def error_metrics(df):
    """Rows: method x segment (overall + buckets) with n, MAE, median AE."""
    rows = []
    for name, col in METHODS.items():
        err = (df[col] - df[TARGET]).abs()
        segs = [("overall", np.ones(len(df), bool))] + [(f"{lo}-{hi}h", bucket_mask(df, lo, hi)) for lo, hi in BUCKETS]
        for seg, m in segs:
            e = err[np.asarray(m)]
            rows.append({"method": name, "segment": seg, "n": int(len(e)),
                         "mae_h": e.mean(), "median_ae_h": e.median()})
    return pd.DataFrame(rows)


def alert_metrics(df):
    """Precision / recall / F1 for 'runs out before next supply' (rows with a known next supply)."""
    d = df[df["hours_to_next_supply"].notna()]
    truth = d["runs_out_before_supply"].astype(bool).to_numpy()
    rows = []
    for name, col in METHODS.items():
        pred = (d[col] < d["hours_to_next_supply"]).to_numpy()
        tp = int((pred & truth).sum()); fp = int((pred & ~truth).sum()); fn = int((~pred & truth).sum())
        prec = tp / (tp + fp) if tp + fp else np.nan
        rec = tp / (tp + fn) if tp + fn else np.nan
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else np.nan
        rows.append({"method": name, "segment": "alert", "n": int(len(d)),
                     "precision": prec, "recall": rec, "f1": f1,
                     "accuracy": float((pred == truth).mean()), "positive_rate_true": float(truth.mean())})
    return pd.DataFrame(rows)


def evaluate(model_obj, df):
    """Metrics for one model: error + alert tables for all rows and for rows excluding an empty tank."""
    p = predict(model_obj, df)
    parts = []
    for rows, sub in row_subsets(p).items():
        t = pd.concat([error_metrics(sub), alert_metrics(sub)], ignore_index=True)
        t.insert(0, "rows", rows)
        parts.append(t)
    return pd.concat(parts, ignore_index=True), p


# ----------------------------------------------------------------------------- plots

def plot_pred_vs_true(p, path, n=20000, seed=0):
    s = p.sample(min(n, len(p)), random_state=seed)
    fig, axes = plt.subplots(1, 2, figsize=(11, 5), sharex=True, sharey=True)
    for ax, (name, col) in zip(axes, METHODS.items()):
        ax.scatter(s[TARGET], s[col], s=2, alpha=0.15, rasterized=True)
        ax.plot([0, MAX_TARGET_H], [0, MAX_TARGET_H], "k--", lw=1)
        mae = (p[col] - p[TARGET]).abs().mean()
        ax.set_title(f"{name}  (MAE {mae:.1f} h)")
        ax.set_xlabel("true hours to empty")
        ax.set_xlim(0, MAX_TARGET_H); ax.set_ylim(0, MAX_TARGET_H)
    axes[0].set_ylabel("predicted hours to empty")
    fig.suptitle(f"Test houses: predicted vs true ({len(s):,} sampled points)")
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def plot_error_by_horizon(metrics, path):
    segs = ["overall"] + [f"{lo}-{hi}h" for lo, hi in BUCKETS]
    x = np.arange(len(segs)); w = 0.38
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
    titles = {"all": "all rows", "excl_empty": "excluding rows where the tank is already empty"}
    for ax, (rows, title) in zip(axes, titles.items()):
        m = metrics[(metrics.segment != "alert") & (metrics["rows"] == rows)]
        for i, name in enumerate(METHODS):
            vals = [m[(m.method == name) & (m.segment == s)].mae_h.iloc[0] for s in segs]
            bars = ax.bar(x + (i - 0.5) * w, vals, w, label=name)
            ax.bar_label(bars, fmt="%.1f", fontsize=8)
        ax.set_xticks(x, segs); ax.set_xlabel("true time until empty"); ax.set_title(title)
    axes[0].set_ylabel("MAE (hours)"); axes[0].legend()
    fig.suptitle("Forecast error by horizon (test houses)")
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def plot_feature_importance(model_obj, path, top=20):
    b = model_obj["model"]
    imp = pd.Series(b.feature_importance("gain"), index=b.feature_name()).sort_values(ascending=False)
    imp = imp.head(top)[::-1] / imp.sum() * 100
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.barh(imp.index, imp.values)
    ax.set_xlabel("share of total gain (%)"); ax.set_title(f"Top {len(imp)} features (gain)")
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def feature_importance_table(model_obj):
    b = model_obj["model"]
    imp = pd.Series(b.feature_importance("gain"), index=b.feature_name()).sort_values(ascending=False)
    return (imp / imp.sum() * 100).rename("gain_pct")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/forecast_lgbm_best.pkl")
    p.add_argument("--test", "--data", dest="test", default="data/sim_test", help="data/sim_test or data/real")
    p.add_argument("--link", default="wifi")
    p.add_argument("--results", default="results")
    p.add_argument("--rebuild-features", action="store_true")
    a = p.parse_args(argv)

    model_obj = load_model(a.model)
    df = build_dataset(a.test, a.link, rebuild=a.rebuild_features)
    check_no_overlap(model_obj, df["household_id"].unique())
    print(f"{df.household_id.nunique()} test houses with rows, {len(df):,} rows, model {a.model}")

    metrics, preds = evaluate(model_obj, df)
    out = Path(a.results); out.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(out / "forecast_metrics.csv", index=False, float_format="%.4f")
    plot_pred_vs_true(preds, out / "forecast_pred_vs_true.png")
    plot_error_by_horizon(metrics, out / "forecast_error_by_horizon.png")
    plot_feature_importance(model_obj, out / "feature_importance.png")

    with pd.option_context("display.width", 160, "display.max_columns", 20, "display.float_format", "{:.3f}".format):
        cols = ["rows", "method", "segment", "n", "mae_h", "median_ae_h", "precision", "recall", "f1"]
        print(metrics[cols].to_string(index=False))
        print("\ntop 10 features (gain %):")
        print(feature_importance_table(model_obj).head(10).to_string())
    print(f"\nwrote {out / 'forecast_metrics.csv'} and 3 plots")


if __name__ == "__main__":
    main()
