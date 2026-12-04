"""Leak-sweep dataset for RQ2 (smallest detectable leak).

usage (from khazzan/):
    python ml/make_leak_sweep.py            # writes data/sim_leak_train (200) and data/sim_leak_test (50)

Houses are drawn with khazzan_sim's sample_household, then their faults are REPLACED by
controlled leaks only (no float_valve / no_fill):
- sizes 1, 2, 3, 5, 8, 12, 20, 30, 45, 60 L/h, balanced (every size equally often per dataset)
- 60 days per house, 4 leaks per house
- durations from {3, 6, 12, 24, 72} h (also balanced), start minute uniform over the day
- first leak starts after day 5, at least 3 leak-free days between leaks
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from khazzan_sim.config import LINK_PROFILES, Fault, SensorConfig, sample_household
from khazzan_sim.generate import write_household

LEAK_SIZES_LPH = (1, 2, 3, 5, 8, 12, 20, 30, 45, 60)
DURATIONS_H = (3, 6, 12, 24, 72)
DAYS = 60
LEAKS_PER_HOUSE = 4
FIRST_LEAK_MIN = 5 * 1440
MIN_GAP_MIN = 3 * 1440
START = "2026-11-01"


def balanced(values, n, rng):
    """n items with every value equally often (n must be a multiple of len(values)), shuffled."""
    assert n % len(values) == 0, (n, len(values))
    out = np.repeat(np.asarray(values), n // len(values))
    rng.shuffle(out)
    return out


def place_leaks(rng, durations_min, total_min=DAYS * 1440):
    """Start minutes for leaks (in the given order) with the spacing rules, by rejection sampling."""
    for _ in range(10000):
        starts = np.sort(rng.integers(FIRST_LEAK_MIN, total_min - 1440, size=len(durations_min)))
        ends = starts + durations_min
        if ends[-1] > total_min - 60:
            continue
        if np.all(starts[1:] - ends[:-1] >= MIN_GAP_MIN):
            return starts
    raise RuntimeError("could not place leaks")


def make_dataset(out_dir, n_houses, seed, id_prefix, fmt="parquet"):
    out = Path(out_dir)
    if list(out.glob("*/meta.json")):
        raise SystemExit(f"{out} already has houses; refusing to overwrite (delete it yourself to regenerate)")
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    n_leaks = n_houses * LEAKS_PER_HOUSE
    sizes = balanced(LEAK_SIZES_LPH, n_leaks, rng).reshape(n_houses, LEAKS_PER_HOUSE)
    durs = balanced(DURATIONS_H, n_leaks, rng).reshape(n_houses, LEAKS_PER_HOUSE)
    sensor = SensorConfig(sample_interval_min=5)
    links = [LINK_PROFILES["wifi"], LINK_PROFILES["lte"]]
    rows = []
    for i in range(n_houses):
        hh = sample_household(rng, f"{id_prefix}_{i:03d}", DAYS)
        dmin = durs[i] * 60
        # random time order so size/duration are not tied to position in the 60 days
        order = rng.permutation(LEAKS_PER_HOUSE)
        starts = place_leaks(rng, dmin[order])
        hh.faults = [Fault(kind="leak", start_min=int(s), duration_min=int(d), rate_lph=float(r))
                     for s, d, r in zip(starts, dmin[order], sizes[i][order])]
        row = write_household(out, hh, datetime.fromisoformat(START), DAYS, int(rng.integers(1 << 31)),
                              sensor, links, fmt)
        rows.append(row)
        if (i + 1) % 25 == 0:
            print(f"  {out.name}: {i + 1}/{n_houses} houses", flush=True)
    pd.DataFrame(rows).to_csv(out / "dataset_index.csv", index=False)


def leak_table(data_dir) -> pd.DataFrame:
    """One row per injected leak, from meta.json (ground truth for evaluation only)."""
    import json
    rows = []
    for m in sorted(Path(data_dir).glob("*/meta.json")):
        meta = json.loads(m.read_text())
        hh = meta["household"]
        for k, f in enumerate(x for x in hh["faults"] if x["kind"] == "leak"):
            rows.append({"household_id": hh["household_id"], "leak_no": k, "start_min": f["start_min"],
                         "duration_min": f["duration_min"], "rate_lph": f["rate_lph"],
                         "litres_per_mm": hh["tanks"]["litres_per_mm"], "start": meta["start"]})
    return pd.DataFrame(rows)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--train-out", default="data/sim_leak_train")
    p.add_argument("--test-out", default="data/sim_leak_test")
    p.add_argument("--train-houses", type=int, default=200)
    p.add_argument("--test-houses", type=int, default=50)
    a = p.parse_args(argv)

    make_dataset(a.train_out, a.train_houses, seed=11, id_prefix="lktr")
    make_dataset(a.test_out, a.test_houses, seed=1111, id_prefix="lkte")

    tr, te = leak_table(a.train_out), leak_table(a.test_out)
    overlap = set(tr.household_id) & set(te.household_id)
    assert not overlap, overlap
    print(f"no house ID overlap ({tr.household_id.nunique()} train, {te.household_id.nunique()} test)")
    for name, t in (("train", tr), ("test", te)):
        print(f"\n{name}: leaks per size (L/h)\n", t.rate_lph.round(0).astype(int).value_counts().sort_index().to_string())
        print(f"{name}: leaks per duration (h)\n", (t.duration_min // 60).value_counts().sort_index().to_string())


if __name__ == "__main__":
    main()
