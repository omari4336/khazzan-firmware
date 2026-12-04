"""Connectivity -> forecast quality: score the forecast model with what the server would
really have at time t.

usage (from khazzan/): python ml/evaluate_live.py [--model models/forecast_lgbm_best.pkl] [--test data/sim_test]

Conditions
  ideal      readings_wifi, every reading with timestamp <= t (late uploads already present)
  live_wifi  readings_wifi, only readings with received_at <= t (late uploads not there yet)
  ideal_4g   readings_lte,  every reading with timestamp <= t (separates link from delay effects)
  live_4g    readings_lte,  only readings with received_at <= t
Lost readings (empty received_at) are missing in every condition.
The Wi-Fi / 4G link parameters are simulator PLACEHOLDERS until real measurements exist.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate import BUCKETS, check_no_overlap, evaluate, load_model  # noqa: E402
from features import FEATURE_COLUMNS, build_dataset  # noqa: E402

CONDITIONS = {"ideal": ("wifi", False), "live_wifi": ("wifi", True),
              "ideal_4g": ("lte", False), "live_4g": ("lte", True)}
REFERENCE = {"ideal": "ideal", "live_wifi": "ideal", "ideal_4g": "ideal_4g", "live_4g": "ideal_4g"}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/forecast_lgbm_best.pkl")
    p.add_argument("--test", default="data/sim_test")
    p.add_argument("--results", default="results")
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args(argv)

    model_obj = load_model(a.model)
    data = {}
    for cond, (link, live) in CONDITIONS.items():
        t0 = time.time()
        data[cond] = build_dataset(a.test, link, live=live, workers=a.workers).set_index(["household_id", "timestamp"])
        check_no_overlap(model_obj, data[cond].index.get_level_values(0).unique())
        print(f"{cond}: {len(data[cond]):,} rows ({time.time() - t0:.0f}s)")

    # compare on exactly the same (house, hour) rows
    common = data["ideal"].index
    for d in data.values():
        common = common.intersection(d.index)

    tables = []
    for cond, d in data.items():
        d = d.loc[common]
        ref = data[REFERENCE[cond]].loc[common, FEATURE_COLUMNS].fillna(-999)
        stale = (d[FEATURE_COLUMNS].fillna(-999) != ref).any(axis=1).mean()   # rows hit by late data
        m, _ = evaluate(model_obj, d.reset_index())
        m.insert(0, "condition", cond)
        m["pct_rows_with_delayed_data"] = 100 * stale
        tables.append(m)
    res = pd.concat(tables, ignore_index=True)
    out = Path(a.results); out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "forecast_live_vs_ideal.csv", index=False, float_format="%.4f")

    # grouped bar chart: model MAE per bucket per condition, plus alert F1
    segs = ["overall"] + [f"{lo}-{hi}h" for lo, hi in BUCKETS]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), gridspec_kw={"width_ratios": [3, 1]})
    x = np.arange(len(segs)); w = 0.2
    for i, cond in enumerate(CONDITIONS):
        m = res[(res.condition == cond) & (res["rows"] == "all") & (res.method == "lightgbm")].set_index("segment")
        bars = axes[0].bar(x + (i - 1.5) * w, [m.loc[s, "mae_h"] for s in segs], w, label=cond)
        axes[0].bar_label(bars, fmt="%.2f", fontsize=7)
        axes[1].bar(i, m.loc["alert", "f1"], 0.6, label=cond)
        axes[1].text(i, m.loc["alert", "f1"], f"{m.loc['alert', 'f1']:.3f}", ha="center", va="bottom", fontsize=8)
    axes[0].set_xticks(x, segs); axes[0].set_ylabel("LightGBM MAE (hours)"); axes[0].legend()
    axes[0].set_title("Forecast error: ideal vs live connectivity (link settings are placeholders)")
    axes[1].set_xticks(range(len(CONDITIONS)), list(CONDITIONS)); axes[1].set_ylim(0.8, 1.0)
    axes[1].set_title("alert F1")
    fig.tight_layout(); fig.savefig(out / "forecast_live_vs_ideal.png", dpi=130); plt.close(fig)

    show = res[(res.method == "lightgbm")]
    piv = show[show.segment != "alert"].pivot_table(index=["rows", "segment"], columns="condition", values="mae_h")
    print(piv[list(CONDITIONS)].round(3).to_string())
    print(show[show.segment == "alert"][["condition", "rows", "precision", "recall", "f1"]].round(4).to_string(index=False))
    print(res.groupby("condition").pct_rows_with_delayed_data.first().round(2).to_string())


if __name__ == "__main__":
    main()
