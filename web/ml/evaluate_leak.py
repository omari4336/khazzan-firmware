"""Score the frozen leak detectors on held-out houses (RQ2).

usage (from khazzan/): python ml/evaluate_leak.py [--test data/sim_leak_test] [--models models]

- event level: detection rate (alarm raised during the leak or up to 2 h after), median delay,
  false alarms per house-week (alarms that overlap no leak; house-weeks = usable hours / 168)
- hour level: precision, recall, F1 of the alarm state, PR-AUC of the raw score
- detection rate vs leak size (L/h and mm/h) and vs duration
- minimum detectable leak: smallest size with >= 80% detection for it AND every larger size
- the detector with the best VALIDATION detection rate is also run in live Wi-Fi / 4G mode and on
  data/scenarios/my_house_leak_test
Thresholds come from models/leak_<detector>.json and are NOT changed here.
"""
from __future__ import annotations

import argparse
import pickle
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from leak_detectors import (DETECTORS, alarm_episodes, alarm_state, detector_scores,  # noqa: E402
                            event_metrics, hour_metrics, leak_events)
from leak_features import build_leak_dataset, build_leak_features  # noqa: E402

TARGET_DETECTION = 0.80
MMPH_EDGES = [0.0, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 100]
SCENARIO = "data/scenarios/my_house_leak_test"


def load_detector(models_dir, name):
    with open(Path(models_dir) / f"leak_{name}.pkl", "rb") as fh:
        return pickle.load(fh)


def check_not_tuned_on(det, test_ids):
    used = set(det["train_houses"]) | set(det["val_houses"])
    clash = used & set(test_ids)
    if clash:
        raise ValueError(f"{det['detector']}: {len(clash)} test houses were used for training/tuning")


def run_detector(det, df, events):
    score = detector_scores(det, df)
    on = alarm_state(df, score, det["threshold"], det["K"])
    m, ev = event_metrics(df, on, events)
    m.update(hour_metrics(df, on, score))
    return m, ev


def min_detectable(rate_by_group: pd.Series):
    """Smallest group value whose detection rate and that of every larger group is >= 80%."""
    ok = rate_by_group >= TARGET_DETECTION
    good = None
    for v in sorted(rate_by_group.index, reverse=True):
        if ok[v]:
            good = v
        else:
            break
    return good


def plot_rates(tables, xcol, path, xlabel, title, logx=True):
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    for name, t in tables.items():
        ax.plot(t[xcol], t["detection_rate"], marker="o", label=name)
    ax.axhline(TARGET_DETECTION, ls="--", color="gray", lw=1, label="80% target")
    if logx:
        ax.set_xscale("log")
        ax.set_xticks(list(tables.values())[0][xcol])
        ax.get_xaxis().set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    ax.set_ylim(-0.02, 1.02); ax.set_xlabel(xlabel); ax.set_ylabel("detection rate (observable leaks)")
    ax.set_title(title); ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--test", default="data/sim_leak_test")
    p.add_argument("--models", default="models")
    p.add_argument("--results", default="results")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--rebuild-features", action="store_true")
    a = p.parse_args(argv)
    out = Path(a.results); out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    df = build_leak_dataset(a.test, workers=a.workers, rebuild=a.rebuild_features).sort_values(["household_id", "timestamp"]).reset_index(drop=True)
    events = leak_events(a.test, df)
    print(f"{df.household_id.nunique()} test houses, {(~df.excluded).sum():,} usable hours, "
          f"{events.observable.sum()}/{len(events)} leaks observable ({time.time() - t0:.0f}s)")

    dets = {n: load_detector(a.models, n) for n in DETECTORS}
    rows, evs = [], {}
    for name, det in dets.items():
        check_not_tuned_on(det, df.household_id.unique())
        m, ev = run_detector(det, df, events)
        rows.append({"detector": name, "condition": "ideal_wifi", "threshold": det["threshold"], "K": det["K"], **m})
        evs[name] = ev

    # detection vs size / mm/h / duration
    size_t, mm_t, dur_t, mdl = {}, {}, {}, []
    for name, ev in evs.items():
        o = ev[ev.observable].copy()
        o["size"] = o.rate_lph.round().astype(int)
        size_t[name] = o.groupby("size").detected.agg(detection_rate="mean", n="size").reset_index()
        o["mm_bin"] = pd.cut(o.rate_mmph, MMPH_EDGES)
        mt = o.groupby("mm_bin", observed=True).agg(detection_rate=("detected", "mean"), n=("detected", "size"),
                                                    mmph_mid=("rate_mmph", "median")).reset_index()
        mt["mm_lo"] = [iv.left for iv in mt.mm_bin]
        mt = mt[mt.n >= 5]
        mm_t[name] = mt
        dur_t[name] = o.groupby("duration_h").detected.agg(detection_rate="mean", n="size").reset_index()
        lph = min_detectable(size_t[name].set_index("size").detection_rate)
        mm = min_detectable(mt.set_index("mm_lo").detection_rate)
        fa = [r for r in rows if r["detector"] == name][0]["false_alarms_per_house_week"]
        mdl.append({"detector": name, "min_detectable_lph": lph, "min_detectable_mmph_bin_from": mm,
                    "test_false_alarms_per_house_week": fa, "fa_budget_met_on_test": fa <= 1.0})
    for r in rows:
        r.update({k: v for k, v in [m for m in mdl if m["detector"] == r["detector"]][0].items() if k != "detector"})

    plot_rates(size_t, "size", out / "leak_detection_vs_size.png", "leak size (L/h)",
               "Leak detection rate vs leak size (test houses, <= 1 FA/house-week on validation)")
    plot_rates({k: v.assign(x=v.mmph_mid.map(lambda z: float(f"{z:.2g}"))) for k, v in mm_t.items()}, "x", out / "leak_detection_vs_mmph.png",
               "leak size in level drop (mm/h, bin median)", "Leak detection rate vs level drop rate (mm/h)")
    plot_rates(dur_t, "duration_h", out / "leak_detection_vs_duration.png", "leak duration (h)",
               "Leak detection rate vs leak duration")
    by = []
    for name in DETECTORS:
        for kind, t, col in (("size_lph", size_t[name], "size"), ("mmph_bin_from", mm_t[name], "mm_lo"),
                             ("duration_h", dur_t[name], "duration_h")):
            by.append(pd.DataFrame({"detector": name, "group": kind, "value": t[col],
                                    "detection_rate": t.detection_rate, "n": t.n}))
    pd.concat(by).to_csv(out / "leak_detection_by_group.csv", index=False, float_format="%.4f")

    # best detector (chosen on VALIDATION detection rate within the FA budget) in live mode
    best = max(DETECTORS, key=lambda n: (dets[n]["val_false_alarms_per_house_week"] <= 1,
                                         dets[n]["val_detection_rate"]))
    print(f"best detector by validation: {best}")
    for cond, link, live in (("live_wifi", "wifi", True), ("ideal_4g", "lte", False), ("live_4g", "lte", True)):
        t1 = time.time()
        d2 = build_leak_dataset(a.test, link, live=live, workers=a.workers, rebuild=a.rebuild_features)
        d2 = d2.sort_values(["household_id", "timestamp"]).reset_index(drop=True)
        m, _ = run_detector(dets[best], d2, leak_events(a.test, d2))
        rows.append({"detector": best, "condition": cond, "threshold": dets[best]["threshold"],
                     "K": dets[best]["K"], **m})
        print(f"  {cond}: detection {m['detection_rate']:.3f}, FA/hw {m['false_alarms_per_house_week']:.2f} "
              f"({time.time() - t1:.0f}s)")

    res = pd.DataFrame(rows)
    res.to_csv(out / "leak_metrics.csv", index=False, float_format="%.4f")

    # replay of the planned real experiment
    sc_rows = []
    if Path(SCENARIO).exists():
        for name in DETECTORS:
            sdf = build_leak_features(SCENARIO).sort_values("timestamp").reset_index(drop=True)
            sev = leak_events(Path(SCENARIO).parent, sdf)
            m, ev = run_detector(dets[name], sdf, sev)
            on = alarm_state(sdf, detector_scores(dets[name], sdf), dets[name]["threshold"], dets[name]["K"])
            eps = alarm_episodes(sdf, on)
            for r in ev.itertuples():
                sc_rows.append({"detector": name, "leak_lph": r.rate_lph, "leak_mmph": round(r.rate_mmph, 3),
                                "start": r.start, "duration_h": r.duration_h, "observable": r.observable,
                                "detected": r.detected, "delay_h": r.delay_h,
                                "false_alarms_in_14_days": m["n_false_alarms"],
                                "alarm_starts": "; ".join(str(s) for s in eps.start)})
        sc = pd.DataFrame(sc_rows)
        sc.to_csv(out / "leak_scenario_my_house.csv", index=False)
    else:
        sc = pd.DataFrame()
        print(f"skipped scenario: {SCENARIO} not found")

    with pd.option_context("display.width", 220, "display.max_columns", 30, "display.float_format", "{:.3f}".format):
        print(res[["detector", "condition", "K", "detection_rate", "median_delay_h", "false_alarms_per_house_week",
                   "hour_precision", "hour_recall", "hour_f1", "pr_auc", "min_detectable_lph",
                   "min_detectable_mmph_bin_from"]].to_string(index=False))
        for name in DETECTORS:
            print(f"\n{name} by size:", size_t[name].set_index("size").detection_rate.round(2).to_dict())
            print(f"{name} by mm/h bin:", mm_t[name].set_index("mm_lo").detection_rate.round(2).to_dict())
            print(f"{name} by duration:", dur_t[name].set_index("duration_h").detection_rate.round(2).to_dict())
        if len(sc):
            print("\n", sc.drop(columns=["alarm_starts"]).to_string(index=False))
    print(f"total {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
