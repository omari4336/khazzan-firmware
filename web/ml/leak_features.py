"""Hourly leak-detection features from LEVEL READINGS ONLY (RQ2).

Same rules as features.py:
- inputs: readings (timestamp, distance_mm[, received_at]) + tank setup (height_mm, sensor_gap_mm,
  litres_per_mm, capacity_l);
- every value at hour t uses only readings with timestamp <= t (trailing windows only);
- truth is joined afterwards: leak_active = label, leak_rate_lph / is_empty = evaluation only,
  supply_on / tanker_on = row exclusion only.

Idea: household use comes in bursts, a leak is a constant drain. So the key signals are the
"floor" of the drop rate (the quietest 30 minutes never stays flat during a leak), the night
drop rate, and how long the level has been falling without a break. Rates are given in mm/h
(what the sensor sees) and in L/h (= mm/h x litres_per_mm).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from khazzan_sim.io import load_readings, load_truth
from features import (cache_path, list_households, live_hourly, load_meta, readings_grid,  # noqa: F401
                      run_per_house, tank_setup)

STEP = pd.Timedelta("5min")
REFILL_RISE_MM = 10.0        # clean level rising > 10 mm within 30 min = water coming in
MASK_AFTER_STEPS = 12        # mask the refill and the 1 h after it
WINDOWS_H = (3, 6, 12, 24)
RUN_CAP_H = 168              # cap for "hours the level kept falling" (keeps live mode exact)
LIVE_LOOKBACK_H = 8 * 24     # no feature looks back further than RUN_CAP_H + 1 day
WARMUP_H = 48
LABEL = "leak_active"
EVAL_COLUMNS = ["leak_rate_lph", "is_empty", "supply_on", "tanker_on"]


def _rolling_slope(y: pd.Series, w: int) -> pd.Series:
    """Least-squares slope (per step) over the last w steps, ignoring NaN; NaN if < w/2 points."""
    valid = y.notna().astype(float)
    i = np.arange(len(y), dtype=float)
    yv = y.fillna(0.0)
    r = lambda s: s.rolling(w, min_periods=1).sum()  # noqa: E731
    n, sx, sy = r(valid), r(pd.Series(i * valid, index=y.index)), r(yv)
    sxy, sxx = r(pd.Series(i * yv, index=y.index)), r(pd.Series(i * i * valid, index=y.index))
    den = n * sxx - sx * sx
    slope = (n * sxy - sx * sy) / den.where(den > 0)
    return slope.where(n >= w / 2)


def _run_length(flag: pd.Series, cap: int) -> pd.Series:
    """Consecutive True values ending at each row (NaN counts as a break), capped."""
    f = flag.fillna(False).astype(bool).to_numpy()
    out = np.zeros(len(f))
    c = 0
    for k, v in enumerate(f):
        c = min(c + 1, cap) if v else 0
        out[k] = c
    return pd.Series(out, index=flag.index)


def leak_features_from_readings(readings: pd.DataFrame, setup: dict, until=None) -> pd.DataFrame:
    """Hourly leak features (index = hour t, row summarises (t-1h, t])."""
    lpm, height = setup["litres_per_mm"], setup["height_mm"]
    dist, step = readings_grid(readings, until)
    if step < STEP:      # faster sensors (e.g. the 1-min scenario): keep the 5-min samples only
        g = pd.date_range(dist.index[0].ceil(STEP), dist.index[-1], freq=STEP)
        dist = dist.reindex(g)
    elif step > STEP:
        raise ValueError(f"leak features need 5-min (or faster) readings, got {step}")

    level = (setup["sensor_gap_mm"] + height - dist).clip(0, height)
    clean = level.rolling(6, min_periods=3).median()                     # trailing 30-min median
    resid = level - clean
    noise = (resid.abs().rolling(288, min_periods=48).median() * 1.4826)  # robust std, last 24 h
    outlier = resid.abs() > np.maximum(4 * noise.fillna(4.0), 20.0)

    rise30 = clean - clean.shift(6)
    refill = (rise30 > REFILL_RISE_MM).astype(float)
    masked = refill.rolling(MASK_AFTER_STEPS, min_periods=1).max().fillna(0).astype(bool)

    d = (clean.shift(1) - clean).where(~masked)                         # mm dropped per 5-min step
    m30 = masked.rolling(7, min_periods=1).max().astype(bool)
    drop30 = ((clean.shift(6) - clean) * 2.0).where(~m30)               # mm/h over the last 30 min
    lvl_fit = level.where(~masked & ~outlier)

    H = dict(label="right", closed="right")
    hr = pd.DataFrame({
        "dropped_mm": d.clip(lower=0).resample("1h", **H).sum(min_count=1),
        "min_drop30_mmph": drop30.resample("1h", **H).min(),
        "drop_frac": (d > 0).astype(float).where(d.notna()).resample("1h", **H).mean(),
        "valid_frac": d.notna().resample("1h", **H).mean(),
    })
    hr = hr[hr.index <= dist.index[-1]]
    at = lambda s: s.reindex(hr.index)  # noqa: E731  (value of a 5-min series at hour t)

    f = pd.DataFrame(index=hr.index)
    f["litres_per_mm"] = lpm
    f["level_mm_now"] = at(clean.ffill())
    f["fill_frac_now"] = f["level_mm_now"] / height
    f["noise_mm"] = at(noise.ffill())
    f["valid_frac_1h"] = hr["valid_frac"]
    f["dropped_mm_1h"] = hr["dropped_mm"]
    f["min_drop30_mmph_1h"] = hr["min_drop30_mmph"]
    f["drop_frac_1h"] = hr["drop_frac"]
    f["slope_drop_mmph_1h"] = at(-_rolling_slope(lvl_fit, 12) * 12)
    for w in WINDOWS_H:
        f[f"dropped_mm_{w}h"] = hr["dropped_mm"].rolling(w, min_periods=1).sum()
        f[f"min_drop30_mmph_{w}h"] = hr["min_drop30_mmph"].rolling(w, min_periods=1).min()
        f[f"med_min_drop30_mmph_{w}h"] = hr["min_drop30_mmph"].rolling(w, min_periods=1).median()
        f[f"drop_frac_{w}h"] = hr["drop_frac"].rolling(w, min_periods=1).mean()
        f[f"slope_drop_mmph_{w}h"] = at(-_rolling_slope(lvl_fit, 12 * w) * 12)
        f[f"p10_drop30_mmph_{w}h"] = at(drop30.rolling(12 * w, min_periods=6 * w).quantile(0.10))

    # quietest hours of the most recent finished night (01:00-05:00)
    night_slope = -_rolling_slope(lvl_fit, 48) * 12                     # value at 05:00 = 01:00-05:00 fit
    h = hr.index.hour
    nmask = (h >= 2) & (h <= 5)
    day = lambda idx: (idx - pd.Timedelta(hours=5)).normalize()  # noqa: E731
    at5 = night_slope[(night_slope.index.hour == 5) & (night_slope.index.minute == 0)]
    key = day(f.index)
    f["night_slope_drop_mmph"] = at5.groupby(at5.index.normalize()).last().reindex(key).to_numpy()
    nm = hr["min_drop30_mmph"][nmask]
    f["night_min_drop30_mmph"] = nm.groupby(nm.index.normalize()).min().reindex(key).to_numpy()
    nd = hr["dropped_mm"][nmask]
    f["night_dropped_mm"] = nd.groupby(nd.index.normalize()).sum(min_count=2).reindex(key).to_numpy()

    f["hours_falling"] = _run_length(hr["min_drop30_mmph"] > 0, RUN_CAP_H)
    f["hours_since_refill"] = _run_length(~at(masked).fillna(True).astype(bool), RUN_CAP_H)
    f["hour"] = f.index.hour

    # the same rates in litres per hour
    for c in [c for c in f.columns if c.endswith("_mmph") or "_mmph_" in c or c.startswith("dropped_mm")
              or c == "night_dropped_mm"]:
        f[c.replace("_mmph", "_lph").replace("dropped_mm", "dropped_l")] = f[c] * lpm
    f.index.name = "timestamp"
    return f


LEAK_FEATURE_COLUMNS = None   # filled on first use (depends only on code, not data)


def leak_feature_columns() -> list:
    global LEAK_FEATURE_COLUMNS
    if LEAK_FEATURE_COLUMNS is None:
        t = pd.date_range("2026-01-01", periods=12 * 24 * 3, freq="5min")
        r = pd.DataFrame({"timestamp": t, "distance_mm": 500.0 + np.arange(len(t)) * 0.01})
        LEAK_FEATURE_COLUMNS = list(leak_features_from_readings(
            r, {"litres_per_mm": 3.0, "height_mm": 1300.0, "sensor_gap_mm": 60.0, "capacity_l": 3900.0}).columns)
    return LEAK_FEATURE_COLUMNS


def build_leak_features(house_folder, link: str = "wifi", live: bool = False, filter_rows: bool = True):
    """Hourly leak features + label + evaluation-only truth columns for one house."""
    house_folder = Path(house_folder)
    meta = load_meta(house_folder)
    reads, setup = load_readings(house_folder, link), tank_setup(meta)
    fn = leak_features_from_readings
    f = live_hourly(reads, setup, fn, lookback_h=LIVE_LOOKBACK_H) if live else fn(reads, setup)

    truth = load_truth(house_folder).set_index("timestamp")
    at_t = truth[[LABEL, "leak_rate_lph", "is_empty"]].reindex(f.index)
    # supply / tanker: excluded if active at any moment of the hour
    busy = truth[["supply_on", "tanker_on"]].astype(float).resample("1h", label="right", closed="right").max()
    df = f.join(at_t).join(busy.reindex(f.index).fillna(1.0).astype(bool))
    df["household_id"] = meta["household"]["household_id"]
    feat_cols = [c for c in f.columns]
    df[feat_cols] = df[feat_cols].astype(float)
    df["excluded"] = df["supply_on"] | df["tanker_on"] | (df.index < f.index[0] + pd.Timedelta(hours=WARMUP_H))
    if filter_rows:
        # keep excluded rows (needed to break alarm runs) but drop the warm-up
        df = df[df.index >= f.index[0] + pd.Timedelta(hours=WARMUP_H)]
    return df.reset_index()


def build_leak_dataset(data_dir, link="wifi", live=False, rebuild=False, workers=8, verbose=True):
    """Leak features for every house in data_dir, cached to data/features/<dataset>_leak[...].parquet."""
    cache = cache_path(data_dir, link, live, kind="_leak")
    if cache.exists() and not rebuild:
        if verbose:
            print(f"loading cached leak features {cache}")
        return pd.read_parquet(cache)
    houses = list_households(data_dir)
    if not houses:
        raise SystemExit(f"no households found in {data_dir}")
    df = run_per_house(build_leak_features, houses, dict(link=link, live=live), workers, verbose)
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache, index=False)
    if verbose:
        print(f"saved {len(df):,} rows from {len(houses)} houses -> {cache}")
    return df
