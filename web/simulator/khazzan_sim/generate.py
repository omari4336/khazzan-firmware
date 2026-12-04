"""Run one household or a whole virtual dataset and write it to disk."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd

from .config import LINK_PROFILES, Household, LinkConfig, SensorConfig, sample_household
from .consumption import generate_demand
from .labels import build_labels
from .sensor import apply_link, read_sensor
from .supply import build_supply_events, supply_arrays
from .tank import simulate_tank

FORMATS = ("csv", "parquet")

FLOW_COLS = ["inflow_lpm", "overflow_lpm", "used_lpm", "leak_lpm", "demand_lpm", "unmet_lpm"]


def simulate_household(hh: Household, start: datetime, days: int, seed: int,
                       sensor: Optional[SensorConfig] = None,
                       links: Iterable[LinkConfig] = (LINK_PROFILES["wifi"],)):
    """Simulate one household.

    Returns (truth DataFrame, {link_name: readings DataFrame}, supply_events, minute-level dict).
    """
    sensor = sensor or SensorConfig()
    rng = np.random.default_rng(seed)
    n = days * 1440

    demand = generate_demand(rng, start, n, hh.people, hh.consumption_scale)
    events = build_supply_events(rng, hh.supply, start, n)
    on, rate = supply_arrays(events, n)
    sim = simulate_tank(hh, demand, on, rate)
    labels = build_labels(sim["volume_l"], hh.tanks.capacity_l, events,
                          outflow_lpm=demand + sim["leak_rate_lph"] / 60.0)

    # ---- downsample to the sensor interval
    k = sensor.sample_interval_min
    idx = np.arange(0, n, k)
    ts = pd.date_range(start, periods=len(idx), freq=f"{k}min")
    level_mm = sim["volume_l"] / hh.tanks.litres_per_mm

    truth = pd.DataFrame({"timestamp": ts})
    truth["volume_l"] = sim["volume_l"][idx]
    truth["level_mm"] = level_mm[idx]
    truth["fill_frac"] = truth["volume_l"] / hh.tanks.capacity_l
    for c in FLOW_COLS:        # average flow over the interval that ENDS at this sample
        csum = np.concatenate([[0.0], np.cumsum(sim[c])])
        lo = np.maximum(idx - k + 1, 0)
        truth[c] = (csum[idx + 1] - csum[lo]) / (idx + 1 - lo)
    truth["supply_on"] = sim["supply_on"][idx]
    truth["leak_active"] = sim["leak_active"][idx]
    truth["leak_rate_lph"] = sim["leak_rate_lph"][idx]
    truth["float_fault"] = sim["float_fault"][idx]
    truth["no_fill_fault"] = sim["no_fill_fault"][idx]
    truth["tanker_on"] = sim["tanker_on"][idx]
    for key, arr in labels.items():
        truth[key] = arr[idx]

    filling = sim["inflow_lpm"][idx] > 0
    dist = read_sensor(rng, level_mm[idx], filling, hh.tanks, sensor)

    readings = {}
    for link in links:
        delivered, delay = apply_link(rng, len(idx), k, link)
        df = pd.DataFrame({
            "timestamp": ts,
            "device_id": f"{hh.household_id}-{link.name}",
            "distance_mm": dist,
            "received_at": ts + pd.to_timedelta(delay, unit="min"),
            "delivered": delivered,
        })
        df.loc[~df["delivered"], ["distance_mm", "received_at"]] = np.nan
        readings[link.name] = df
    return truth, readings, events, sim


def write_household(out_dir: Path, hh: Household, start: datetime, days: int, seed: int,
                    sensor: SensorConfig, links, fmt: str = "csv") -> dict:
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}, choose from {FORMATS}")
    truth, readings, events, sim = simulate_household(hh, start, days, seed, sensor, links)
    d = out_dir / hh.household_id
    d.mkdir(parents=True, exist_ok=True)
    if fmt == "parquet":
        truth.to_parquet(d / "truth.parquet", index=False, engine="pyarrow", compression="snappy")
    else:
        truth.to_csv(d / "truth.csv", index=False, float_format="%.4f")
    for name, df in readings.items():
        df = df.drop(columns="delivered")
        if fmt == "parquet":
            df.to_parquet(d / f"readings_{name}.parquet", index=False, engine="pyarrow", compression="snappy")
        else:
            df.to_csv(d / f"readings_{name}.csv", index=False, float_format="%.1f")
    meta = {
        "household": hh.to_dict(),
        "start": start.isoformat(),
        "days": days,
        "seed": seed,
        "sensor": sensor.__dict__,
        "links": [l.__dict__ for l in links],
        "supply_events": events,
    }
    (d / "meta.json").write_text(json.dumps(meta, indent=2, default=str))

    daily_use = sim["used_lpm"].sum() / days
    return {
        "household_id": hh.household_id,
        "people": hh.people,
        "capacity_l": hh.tanks.capacity_l,
        "supply_days_per_week": len(hh.supply.weekdays),
        "supply_duration_h": hh.supply.duration_h,
        "use_l_per_day": round(daily_use, 1),
        "use_l_per_person_day": round(daily_use / hh.people, 1),
        "n_leaks": sum(f.kind == "leak" for f in hh.faults),
        "has_float_fault": any(f.kind == "float_valve" for f in hh.faults),
        "has_no_fill_fault": any(f.kind == "no_fill" for f in hh.faults),
        "pct_time_empty": round(100 * truth["is_empty"].mean(), 2),
        "tanker_orders": int((np.diff(sim["tanker_on"].astype(int)) == 1).sum()),
        "leaked_l_total": round(sim["leak_lpm"].sum(), 1),
        "overflow_l_total": round(sim["overflow_lpm"].sum(), 1),
    }


def generate_dataset(out_dir: str, n_households: int = 20, days: int = 60, seed: int = 42,
                     start: str = "2026-11-01", sample_interval_min: int = 5,
                     link_names=("wifi", "lte"), id_prefix: str = "hh",
                     fmt: str = "csv") -> pd.DataFrame:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    start_dt = datetime.fromisoformat(start)
    sensor = SensorConfig(sample_interval_min=sample_interval_min)
    links = [LINK_PROFILES[n] for n in link_names]
    rows = []
    for i in range(n_households):
        hh = sample_household(rng, f"{id_prefix}_{i:03d}", days)
        rows.append(write_household(out, hh, start_dt, days, int(rng.integers(1 << 31)), sensor, links, fmt))
        print(f"  {hh.household_id}: {hh.people} people, {hh.tanks.capacity_l:.0f} L, "
              f"{rows[-1]['use_l_per_day']:.0f} L/day, leaks={rows[-1]['n_leaks']}")
    index = pd.DataFrame(rows)
    index.to_csv(out / "dataset_index.csv", index=False)
    return index
