"""Plot one simulated household: true level, sensor readings, supply, leaks, faults.

usage (from khazzan/): python simulator/scripts/plot_household.py data/sim/hh_000 [--days 21] [--link wifi]
"""
import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # run from anywhere without installing
from khazzan_sim.io import load_readings, load_truth


def spans(ax, ts, mask, color, label, alpha=0.18):
    mask = mask.astype(bool).values
    first = True
    i = 0
    while i < len(mask):
        if mask[i]:
            j = i
            while j < len(mask) and mask[j]:
                j += 1
            ax.axvspan(ts.iloc[i], ts.iloc[min(j, len(ts) - 1)], color=color, alpha=alpha, lw=0,
                       label=label if first else None)
            first = False
            i = j
        else:
            i += 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder")
    p.add_argument("--days", type=float, default=None)
    p.add_argument("--link", default="wifi")
    p.add_argument("--out", default=None)
    a = p.parse_args()

    d = Path(a.folder)
    truth = load_truth(d)
    reads = load_readings(d, a.link)
    meta = json.loads((d / "meta.json").read_text())
    tanks = meta["household"]["tanks"]
    if a.days:
        end = truth["timestamp"].iloc[0] + pd.Timedelta(days=a.days)
        truth, reads = truth[truth.timestamp < end], reads[reads.timestamp < end]

    # convert the sensor distance back to a level, like the server will do
    level_from_sensor = tanks["sensor_gap_mm"] + tanks["height_mm"] - reads["distance_mm"]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 7), sharex=True,
                                   gridspec_kw={"height_ratios": [3, 1.3]})
    ts = truth["timestamp"]
    spans(ax1, ts, truth["supply_on"], "#1d6fb8", "supply on")
    spans(ax1, ts, truth["leak_active"], "#d62828", "leak (ground truth)", 0.15)
    spans(ax1, ts, truth["float_fault"], "#f08c00", "float valve stuck", 0.2)
    spans(ax1, ts, truth["no_fill_fault"], "#7b3fb0", "no-fill fault", 0.2)
    spans(ax1, ts, truth["tanker_on"], "#2a9d3c", "water tanker", 0.4)
    ax1.plot(reads["timestamp"], level_from_sensor, ".", ms=1.5, color="#888", label=f"sensor ({a.link})")
    ax1.plot(ts, truth["level_mm"], color="#1d2430", lw=1.2, label="true level")
    ax1.set_ylabel("water level (mm)")
    ax1.set_ylim(-50, tanks["height_mm"] + 80)
    hh = meta["household"]
    ax1.set_title(f"{hh['household_id']}: {hh['people']} people, {tanks['capacity_l']:.0f} L "
                  f"({tanks['n_tanks']} tank(s)), supply weekdays {hh['supply']['weekdays']}")
    ax1.legend(loc="upper right", fontsize=8, ncol=3)

    hourly = truth.set_index("timestamp")[["used_lpm", "leak_lpm"]].resample("1h").mean() * 60
    ax2.bar(hourly.index, hourly["used_lpm"], width=1 / 24, color="#1d6fb8", label="household use")
    ax2.bar(hourly.index, hourly["leak_lpm"], width=1 / 24, bottom=hourly["used_lpm"],
            color="#d62828", label="leak")
    ax2.set_ylabel("litres / hour")
    ax2.legend(loc="upper right", fontsize=8)
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    fig.tight_layout()
    out = a.out or str(d / "plot.png")
    fig.savefig(out, dpi=130)
    print("saved", out)


if __name__ == "__main__":
    main()
