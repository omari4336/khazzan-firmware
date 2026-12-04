"""Which test houses does the forecast model get wrong, and what do they have in common?

usage (from khazzan/): python ml/forecast_per_house.py [--model models/forecast_lgbm_best.pkl] [--test data/sim_test]

Per-house MAE of the model on the test houses, joined with each house's setup and
simulation summary (meta.json + dataset_index.csv). These properties are used ONLY to
explain errors, never as model features. Spearman correlation of MAE with each property.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate import check_no_overlap, load_model, predict, row_subsets  # noqa: E402
from features import TARGET, build_dataset, list_households, load_meta  # noqa: E402

N_WORST = 10


def house_properties(data_dir) -> pd.DataFrame:
    idx = pd.read_csv(Path(data_dir) / "dataset_index.csv").set_index("household_id")
    rows = []
    for h in list_households(data_dir):
        hh = load_meta(h)["household"]
        rows.append({
            "household_id": hh["household_id"],
            "n_tanks": hh["tanks"]["n_tanks"],
            "litres_per_mm": hh["tanks"]["litres_per_mm"],
            "inflow_lpm": hh["supply"]["inflow_lpm"],
            "supply_start_hour": hh["supply"]["start_hour"],
            "consumption_scale": hh["consumption_scale"],
            "tanker_enabled": int(hh["tanker_enabled"]),
        })
    props = pd.DataFrame(rows).set_index("household_id").join(idx)
    props["has_float_fault"] = props["has_float_fault"].astype(int)
    props["has_no_fill_fault"] = props["has_no_fill_fault"].astype(int)
    # days of water a full tank holds at the house's average use
    props["days_of_storage"] = props["capacity_l"] / props["use_l_per_day"]
    return props


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/forecast_lgbm_best.pkl")
    p.add_argument("--test", default="data/sim_test")
    p.add_argument("--results", default="results")
    a = p.parse_args(argv)

    model_obj = load_model(a.model)
    df = build_dataset(a.test)
    check_no_overlap(model_obj, df.household_id.unique())
    pr = predict(model_obj, df)
    pr["err"] = (pr.pred_model - pr[TARGET]).abs()
    pr["err_base"] = (pr.pred_baseline - pr[TARGET]).abs()
    strict = row_subsets(pr)["excl_empty"]

    ph = pr.groupby("household_id").agg(n_rows=("err", "size"), mae_h=("err", "mean"),
                                         baseline_mae_h=("err_base", "mean"),
                                         mean_target_h=(TARGET, "mean"),
                                         bias_h=("err", lambda s: 0))
    ph["bias_h"] = (pr.pred_model - pr[TARGET]).groupby(pr.household_id).mean()
    ph["mae_excl_empty_h"] = strict.groupby("household_id")["err"].mean()
    ph["pct_rows_empty"] = 100 * (1 - strict.groupby("household_id").size() / ph["n_rows"]).fillna(1)
    props = house_properties(a.test)
    ph = ph.join(props, how="left").sort_values("mae_h", ascending=False)
    ph["worst10"] = 0
    ph.iloc[:N_WORST, ph.columns.get_loc("worst10")] = 1

    out = Path(a.results); out.mkdir(parents=True, exist_ok=True)
    ph.reset_index().to_csv(out / "forecast_per_house.csv", index=False, float_format="%.4f")

    prop_cols = ["people", "capacity_l", "n_tanks", "litres_per_mm", "supply_days_per_week", "supply_duration_h",
                 "inflow_lpm", "n_leaks", "has_float_fault", "has_no_fill_fault", "tanker_orders",
                 "pct_time_empty", "use_l_per_day", "use_l_per_person_day", "days_of_storage",
                 "mean_target_h", "pct_rows_empty", "n_rows"]
    corr = ph[prop_cols + ["mae_h"]].corr(method="spearman")["mae_h"].drop("mae_h")
    corr = corr.reindex(corr.abs().sort_values(ascending=False).index)
    comp = pd.DataFrame({"worst10_median": ph[ph.worst10 == 1][prop_cols].median(),
                         "others_median": ph[ph.worst10 == 0][prop_cols].median(),
                         "spearman_vs_mae": corr})
    comp = comp.reindex(corr.index)
    comp.reset_index(names="property").to_csv(out / "forecast_per_house_correlations.csv", index=False,
                                               float_format="%.4f")

    # figure: sorted per-house MAE + MAE vs the 2 most correlated setup properties
    top = [c for c in corr.index if c not in ("mean_target_h", "pct_rows_empty", "n_rows")][:2]
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8), gridspec_kw={"width_ratios": [2.2, 1, 1]})
    colors = np.where(ph.worst10 == 1, "tab:red", "tab:blue")
    axes[0].bar(range(len(ph)), ph.mae_h, color=colors)
    axes[0].scatter(range(len(ph)), ph.baseline_mae_h, marker="_", color="k", s=60, label="naive baseline MAE")
    axes[0].set_xticks(range(len(ph)), ph.index, rotation=90, fontsize=7)
    axes[0].set_ylabel("test MAE (hours)"); axes[0].legend()
    axes[0].set_title(f"Per-house forecast MAE (red = worst {N_WORST})")
    for ax, c in zip(axes[1:], top):
        ax.scatter(ph[c], ph.mae_h, c=colors, s=25)
        ax.set_xlabel(c); ax.set_ylabel("MAE (h)")
        ax.set_title(f"Spearman rho = {corr[c]:.2f}")
    fig.tight_layout(); fig.savefig(out / "forecast_worst_houses.png", dpi=130); plt.close(fig)

    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(ph.head(N_WORST)[["n_rows", "mae_h", "baseline_mae_h", "bias_h", "mae_excl_empty_h", "people",
                                "capacity_l", "use_l_per_day", "days_of_storage", "supply_days_per_week",
                                "supply_duration_h", "n_leaks", "has_float_fault", "has_no_fill_fault",
                                "tanker_orders", "pct_time_empty"]].round(2).to_string())
        print("\n", comp.round(3).to_string())


if __name__ == "__main__":
    main()
