"""Shared data access and feature engineering for the ML code.

Loads households written by the simulator through khazzan_sim.io, so the
parquet/csv handling lives in one place.

Data rule: training reads data/sim_train only. data/sim_test and data/real are
for ml/evaluate.py. Training scripts call check_training_path() to enforce it.

Leakage rule for features:
- inputs are ONLY the sensor readings (timestamp, distance_mm) and the tank setup
  the real app knows (capacity_l, height_mm, sensor_gap_mm, litres_per_mm);
- every feature at hour t uses readings with timestamp <= t (trailing windows only);
- truth columns are joined afterwards, only as the target and as evaluation context.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from khazzan_sim.io import load_readings, load_truth

FORBIDDEN_FOR_TRAINING = ("sim_test", "real")

USE_WINDOWS_H = (1, 3, 6, 12, 24, 48, 72, 168)
WARMUP_H = 72            # drop the first 3 days of each house (not enough history)
MAX_TARGET_H = 168.0     # keep targets up to one week
REFILL_FRAC = 0.03       # a rise > 3% of capacity within 1 h counts as a refill hour

FEATURE_COLUMNS = (
    ["volume_now", "fill_frac_now", "capacity_l"]
    + [f"used_{w}h" for w in USE_WINDOWS_H]
    + ["rate_24h", "rate_72h", "rate_ratio_24_72", "night_use_l",
       "hours_since_refill", "last_refill_len_h", "last_refill_size_l",
       "refills_14d", "avg_hours_between_refills",
       "hour", "dayofweek", "is_friday", "naive_baseline"]
)
TARGET = "hours_to_empty"
# truth columns kept ONLY for row filtering and evaluation, never as features
EVAL_COLUMNS = ["supply_on", "tanker_on", "is_empty", "hours_to_next_supply", "runs_out_before_supply"]


def check_training_path(path) -> Path:
    """Raise if `path` points at held-out data (any folder name containing sim_test or real)."""
    p = Path(path).resolve()
    for part in p.parts:
        low = part.lower()
        for bad in FORBIDDEN_FOR_TRAINING:
            if bad in low:
                raise ValueError(f"refusing to train on held-out data: {p} (folder '{part}' contains '{bad}'). "
                                 "Only evaluation scripts may read test or real data.")
        # any held-out dataset folder such as sim_leak_test, test, xyz_test_2
        if re.search(r"(^|[_\-])test($|[_\-])", low):
            raise ValueError(f"refusing to train on held-out data: {p} (folder '{part}' is a test set). "
                             "Only evaluation scripts may read test or real data.")
    return p


def list_households(data_dir) -> list:
    """Every sub-folder of data_dir that holds a simulated household (has meta.json)."""
    return sorted(m.parent for m in Path(data_dir).glob("*/meta.json"))


def load_meta(folder) -> dict:
    return json.loads((Path(folder) / "meta.json").read_text())


def load_household(folder, link: str = "wifi"):
    """(truth, readings, meta) for one household folder."""
    folder = Path(folder)
    return load_truth(folder), load_readings(folder, link), load_meta(folder)


def tank_setup(meta: dict) -> dict:
    """The only house information a real installation would know."""
    t = meta["household"]["tanks"]
    return {k: float(t[k]) for k in ("capacity_l", "height_mm", "sensor_gap_mm", "litres_per_mm")}


# ----------------------------------------------------------------------------- sensor -> features

def _refill_features(rise: pd.Series, threshold_l: float) -> pd.DataFrame:
    """Causal refill bookkeeping on the hourly series.

    A refill = a run of consecutive hours whose rise > threshold. Every value at hour t
    only looks at hours <= t (a refill still in progress counts up to t).
    """
    idx = rise.index
    flag = (rise > threshold_l).to_numpy()
    r = rise.to_numpy()
    n = len(flag)
    out = {k: np.full(n, np.nan) for k in
           ("hours_since_refill", "last_refill_len_h", "last_refill_size_l",
            "refills_14d", "avg_hours_between_refills")}
    starts = []                       # hour positions where refills started
    last_end = None
    cur_len = cur_size = np.nan
    for i in range(n):
        if flag[i]:
            if i == 0 or not flag[i - 1]:
                starts.append(i)
                cur_len, cur_size = 0.0, 0.0
            cur_len += 1.0
            cur_size += r[i]
            last_end = i
        if last_end is not None:
            out["hours_since_refill"][i] = float(i - last_end)
            out["last_refill_len_h"][i] = cur_len
            out["last_refill_size_l"][i] = cur_size
        out["refills_14d"][i] = sum(1 for s in starts if s > i - 14 * 24)
        out["avg_hours_between_refills"][i] = (
            float(np.mean(np.diff(starts))) if len(starts) >= 2 else -1.0)
    # unknown before the first refill: -1 like the spec for avg_hours_between_refills
    for k in ("hours_since_refill", "last_refill_len_h", "last_refill_size_l"):
        out[k] = np.where(np.isnan(out[k]), -1.0, out[k])
    return pd.DataFrame(out, index=idx)


def readings_grid(readings: pd.DataFrame, until=None):
    """distance_mm on a regular grid (lost samples = NaN), plus the grid step.

    until: extend the grid to this time with NaN (live mode: no newer reading has arrived yet).
    """
    r = readings[["timestamp", "distance_mm"]].copy()
    if "received_at" in readings:                  # empty received_at = sample never arrived
        r.loc[readings["received_at"].isna(), "distance_mm"] = np.nan
    r = r.drop_duplicates("timestamp").set_index("timestamp").sort_index()
    step = r.index.to_series().diff().median()
    end = r.index[-1] if until is None else max(r.index[-1], pd.Timestamp(until).floor(step))
    grid = pd.date_range(r.index[0], end, freq=step)
    return r["distance_mm"].reindex(grid), step


def features_from_readings(readings: pd.DataFrame, setup: dict, until=None) -> pd.DataFrame:
    """Hourly feature rows (index = hour timestamp t) from raw readings of one link.

    Uses only `timestamp` and `distance_mm`. A row at t uses readings with timestamp <= t.
    until: build rows up to this time even if the last reading is older (live mode).
    """
    cap, height = setup["capacity_l"], setup["height_mm"]
    # regular 5-min grid so time windows are row windows; missing samples become NaN
    dist, step = readings_grid(readings, until)
    grid = dist.index

    level = (setup["sensor_gap_mm"] + height - dist).clip(0, height)
    vol = level * setup["litres_per_mm"]
    win = max(1, int(pd.Timedelta("30min") / step))
    clean = vol.rolling(win, min_periods=1).median()          # trailing 30-min median, skips NaN

    # hourly series: row t summarises the hour (t-1h, t]
    hourly = clean.resample("1h", label="right", closed="right").median()
    hourly = hourly[hourly.index <= grid[-1]]                # no partial bucket past the data
    hourly = hourly.ffill()                                  # carry last known value over gaps
    vol_now = clean.ffill().reindex(hourly.index)            # latest cleaned value at t

    diff = hourly.diff()
    drop = (-diff).clip(lower=0)                             # water used (rises ignored)
    f = pd.DataFrame(index=hourly.index)
    f["volume_now"] = vol_now
    f["fill_frac_now"] = vol_now / cap
    f["capacity_l"] = cap
    for w in USE_WINDOWS_H:
        f[f"used_{w}h"] = drop.rolling(w, min_periods=w).sum()
    f["rate_24h"] = f["used_24h"] / 24.0
    f["rate_72h"] = f["used_72h"] / 72.0
    f["rate_ratio_24_72"] = f["rate_24h"] / f["rate_72h"].where(f["rate_72h"] > 0.1)

    # night use: drops in hours ending 02:00..05:00 (= 01:00-05:00) of the most recent finished night
    h = drop.index.hour
    night = drop[(h >= 2) & (h <= 5)]
    night_by_day = night.groupby(night.index.normalize()).sum(min_count=4)
    night_key = (f.index - pd.Timedelta(hours=5)).normalize()
    f["night_use_l"] = night_by_day.reindex(night_key).to_numpy()

    f = f.join(_refill_features(diff.fillna(0.0), REFILL_FRAC * cap))

    f["hour"] = f.index.hour
    f["dayofweek"] = f.index.dayofweek
    f["is_friday"] = (f.index.dayofweek == 4).astype(int)
    f["naive_baseline"] = f["volume_now"] / f["rate_24h"].clip(lower=1.0)   # >= 1 L/h avoids /0
    f.index.name = "timestamp"
    return f[FEATURE_COLUMNS]


def pending_hours(readings: pd.DataFrame, hours: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Hourly times t at which some reading with timestamp <= t has not arrived yet (received_at > t)."""
    d = readings[readings["received_at"].notna() & (readings["received_at"] > readings["timestamp"])]
    out = set()
    for ts, ra in zip(d["timestamp"], d["received_at"]):
        lo, hi = hours.searchsorted(ts), hours.searchsorted(ra)   # hours t with ts <= t < ra
        out.update(hours[lo:hi])
    return pd.DatetimeIndex(sorted(out))


def live_hourly(readings: pd.DataFrame, setup: dict, fn, lookback_h=None) -> pd.DataFrame:
    """Live version of an hourly feature function: row t only uses readings with received_at <= t.

    fn(readings, setup, until=None) -> hourly DataFrame. Rows where nothing is in flight equal the
    timestamp-based result, so only hours with delayed readings are recomputed.
    lookback_h: recompute from the last lookback_h hours of readings only (valid when no feature
    looks further back than that).
    """
    full = fn(readings, setup)
    for t in pending_hours(readings, full.index):
        sub = readings[readings["received_at"].notna() & (readings["received_at"] <= t)]
        if lookback_h is not None:
            sub = sub[sub["timestamp"] > t - pd.Timedelta(hours=lookback_h)]
        if sub.empty:
            full.loc[t] = np.nan
            continue
        row = fn(sub, setup, until=t)
        full.loc[t] = row.loc[t] if t in row.index else np.nan
    return full


def build_features(house_folder, link: str = "wifi", filter_rows: bool = True, live: bool = False) -> pd.DataFrame:
    """One row per hour for one house: features + target + evaluation-only truth columns.

    live=False: row t uses readings with timestamp <= t (every reading that eventually arrives).
    live=True:  row t uses only readings that had reached the server by t (received_at <= t).
    """
    house_folder = Path(house_folder)
    meta = load_meta(house_folder)
    reads, setup = load_readings(house_folder, link), tank_setup(meta)
    f = live_hourly(reads, setup, features_from_readings) if live else features_from_readings(reads, setup)

    truth = load_truth(house_folder).set_index("timestamp")
    t = truth[[TARGET] + EVAL_COLUMNS].reindex(f.index)       # truth AT t (target / context only)
    df = f.join(t)
    df["household_id"] = meta["household"]["household_id"]

    if filter_rows:
        start = f.index[0]
        keep = (
            (df.index >= start + pd.Timedelta(hours=WARMUP_H))
            & ~df["supply_on"].fillna(True).astype(bool)
            & ~df["tanker_on"].fillna(True).astype(bool)
            & df[TARGET].notna()
            & (df[TARGET] <= MAX_TARGET_H)
        )
        df = df[keep]
    return df.reset_index()


def cache_path(data_dir, link="wifi", live=False, cache_dir="data/features", kind=""):
    """data/features/<dataset><kind>[_<link> unless wifi][_live].parquet"""
    name = Path(data_dir).name + kind + ("" if link == "wifi" else f"_{link}") + ("_live" if live else "")
    return Path(cache_dir) / f"{name}.parquet"


def build_dataset(data_dir, link: str = "wifi", cache_dir="data/features", rebuild: bool = False,
                  verbose: bool = True, live: bool = False, workers: int = 1) -> pd.DataFrame:
    """Forecast features for every house in data_dir, cached (see cache_path)."""
    data_dir = Path(data_dir)
    cache = cache_path(data_dir, link, live, cache_dir)
    if cache.exists() and not rebuild:
        df = pd.read_parquet(cache)
        if all(c in df for c in EVAL_COLUMNS):      # older caches lack newer evaluation columns
            if verbose:
                print(f"loading cached features {cache}")
            return df
        if verbose:
            print(f"cache {cache} is outdated, rebuilding")
    houses = list_households(data_dir)
    if not houses:
        raise SystemExit(f"no households found in {data_dir}")
    df = run_per_house(build_features, houses, dict(link=link, live=live), workers, verbose)
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache, index=False)
    if verbose:
        print(f"saved {len(df):,} rows from {len(houses)} houses -> {cache}")
    return df


def _call(args):
    fn, h, kw = args
    return fn(h, **kw)


def run_per_house(fn, houses, kwargs, workers=1, verbose=True) -> pd.DataFrame:
    """fn(house, **kwargs) for every house (optionally in parallel processes), concatenated."""
    jobs = [(fn, h, kwargs) for h in houses]
    parts = []
    if workers > 1:
        from multiprocessing import Pool
        with Pool(workers) as pool:
            for i, part in enumerate(pool.imap(_call, jobs), 1):
                parts.append(part)
                if verbose and (i % 25 == 0 or i == len(jobs)):
                    print(f"  features: {i}/{len(jobs)} houses", flush=True)
    else:
        for i, job in enumerate(jobs, 1):
            parts.append(_call(job))
            if verbose and (i % 25 == 0 or i == len(jobs)):
                print(f"  features: {i}/{len(jobs)} houses", flush=True)
    return pd.concat(parts, ignore_index=True)
