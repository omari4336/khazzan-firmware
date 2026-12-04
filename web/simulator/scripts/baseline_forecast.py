"""Naive baseline for RQ1: hours until the tank is empty.

Prediction = current volume / average use rate over the last 24 h, computed
ONLY from sensor readings (what the real system will see). This is the number
LightGBM / LSTM must beat.

usage (from khazzan/): python simulator/scripts/baseline_forecast.py data/sim [--link wifi] [--max-hours 168]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # run from anywhere without installing
from khazzan_sim.io import load_readings, load_truth


def baseline_for_household(folder: Path, link: str, max_hours: float):
    truth = load_truth(folder)
    reads = load_readings(folder, link)
    tanks = json.loads((folder / "meta.json").read_text())["household"]["tanks"]

    level = tanks["sensor_gap_mm"] + tanks["height_mm"] - reads["distance_mm"]
    vol = (level.clip(0, tanks["height_mm"]) * tanks["litres_per_mm"])
    s = pd.Series(vol.values, index=reads["timestamp"]).interpolate(limit=12)
    s = s.rolling("30min").median()                     # remove noise / bad echoes

    drop = (s.shift(freq="24h").reindex(s.index) - s)   # litres used in the last 24 h
    rate = (drop / 24.0).where(lambda r: r > 1.0)       # litres/hour, ignore refills
    pred = s / rate

    df = truth.set_index("timestamp")[["hours_to_empty", "supply_on", "tanker_on"]].copy()
    df["pred"] = pred.reindex(df.index)
    df = df[(~df.supply_on) & (~df.tanker_on) & df.hours_to_empty.notna() & df.pred.notna()]
    df = df[df.hours_to_empty <= max_hours]
    return df


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data")
    p.add_argument("--link", default="wifi")
    p.add_argument("--max-hours", type=float, default=168.0)
    a = p.parse_args()

    parts = []
    for d in sorted(m.parent for m in Path(a.data).glob("*/meta.json")):
        df = baseline_for_household(d, a.link, a.max_hours)
        if len(df):
            err = (df.pred - df.hours_to_empty).abs()
            parts.append(df)
            print(f"{d.name}: n={len(df):5d}  MAE={err.mean():6.1f} h  median AE={err.median():6.1f} h")
    allv = pd.concat(parts)
    err = (allv.pred - allv.hours_to_empty).abs()
    print(f"\nALL: n={len(allv)}  MAE={err.mean():.1f} h  median AE={err.median():.1f} h")
    for lo, hi in [(0, 24), (24, 72), (72, 168)]:
        m = (allv.hours_to_empty >= lo) & (allv.hours_to_empty < hi)
        if m.any():
            print(f"  true {lo:>3}-{hi:<3} h ahead: MAE={err[m].mean():6.1f} h  (n={m.sum()})")


if __name__ == "__main__":
    main()
