"""Leak detectors, alarm logic and event-level scoring (shared by train_leak.py and evaluate_leak.py).

Every detector gives a score per hour (higher = more leak-like). An ALARM starts when the score
is above the threshold for K consecutive usable hours and lasts while it stays above.
Excluded hours (supply / tanker / warm-up) have no score and break a run: the detector is paused
while water is coming in.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from leak_features import LABEL

DETECTORS = ("cusum", "iforest", "lightgbm")
DETECT_GRACE_H = 2.0          # an alarm up to 2 h after the leak ended still counts
MAX_FA_PER_HOUSE_WEEK = 1.0
K_GRID = (1, 2, 3, 4, 6)


# ----------------------------------------------------------------------------- scores

def cusum_scores(df: pd.DataFrame, k: float, col: str = "min_drop30_mmph_1h") -> np.ndarray:
    """One-sided CUSUM per house on the hourly minimum 30-min drop rate (mm/h).

    S_t = max(0, S_{t-1} + x_t - k). A leak keeps x above its normal (negative) level even in
    the quietest half hour, so S grows. S resets at excluded hours (refills); NaN x leaves S unchanged.
    """
    out = np.full(len(df), np.nan)
    x = df[col].to_numpy(float)
    exc = df["excluded"].to_numpy(bool)
    hid = df["household_id"].to_numpy()
    s = 0.0
    for i in range(len(df)):
        if i == 0 or hid[i] != hid[i - 1] or exc[i]:
            s = 0.0
            if exc[i]:
                continue
        if not np.isnan(x[i]):
            s = max(0.0, s + x[i] - k)
        out[i] = s
    return out


def detector_scores(model: dict, df: pd.DataFrame) -> np.ndarray:
    """Score per row for a saved detector dict; NaN on excluded rows."""
    kind = model["detector"]
    if kind == "cusum":
        s = cusum_scores(df, model["cusum_k"], model["cusum_col"])
    else:
        X = df[model["features"]]
        if kind == "iforest":
            X = X.fillna(pd.Series(model["fill_values"])).to_numpy(np.float32)
            s = -model["model"].score_samples(X)
        else:
            s = model["model"].predict(X, num_iteration=model["model"].best_iteration)
        s = np.asarray(s, float)
    s = s.copy()
    s[df["excluded"].to_numpy(bool)] = np.nan
    return s


# ----------------------------------------------------------------------------- alarms

def alarm_state(df: pd.DataFrame, score: np.ndarray, thr: float, K: int) -> np.ndarray:
    """Boolean per row: alarm on. Rows must be sorted by house, then time."""
    above = np.nan_to_num(score, nan=-np.inf) > thr
    hid = df["household_id"].to_numpy()
    n = len(above)
    pos = np.arange(n)
    new_house = np.r_[True, hid[1:] != hid[:-1]]
    last_below = np.maximum.accumulate(np.where(~above, pos, -1))
    house_start = np.maximum.accumulate(np.where(new_house, pos, 0))
    # consecutive above-threshold rows ending at each row, within the same house
    run = np.where(above, pos - np.maximum(last_below, house_start - 1), 0)
    return above & (run >= K)


def alarm_episodes(df: pd.DataFrame, on: np.ndarray) -> pd.DataFrame:
    """One row per alarm: household_id, start (time it was raised), end (last hour on)."""
    hid = df["household_id"].to_numpy()
    ts = df["timestamp"].to_numpy()
    prev = np.r_[False, on[:-1]] & np.r_[False, hid[1:] == hid[:-1]]
    nxt = np.r_[on[1:], False] & np.r_[hid[1:] == hid[:-1], False]
    starts, ends = np.where(on & ~prev)[0], np.where(on & ~nxt)[0]
    return pd.DataFrame({"household_id": hid[starts], "start": ts[starts], "end": ts[ends]})


def leak_events(data_dir, df: pd.DataFrame) -> pd.DataFrame:
    """Injected leaks (from meta.json, evaluation only) + whether they were observable.

    Observable = at least one usable (non-excluded) hour with the leak on and the tank not empty.
    """
    rows = []
    for m in sorted(Path(data_dir).glob("*/meta.json")):
        meta = json.loads(m.read_text())
        hh = meta["household"]
        t0 = pd.Timestamp(meta["start"])
        for f in hh["faults"]:
            if f["kind"] != "leak":
                continue
            rows.append({"household_id": hh["household_id"], "rate_lph": f["rate_lph"],
                         "duration_h": f["duration_min"] / 60, "litres_per_mm": hh["tanks"]["litres_per_mm"],
                         "start": t0 + pd.Timedelta(minutes=f["start_min"]),
                         "end": t0 + pd.Timedelta(minutes=f["start_min"] + f["duration_min"])})
    ev = pd.DataFrame(rows)
    ev["rate_mmph"] = ev["rate_lph"] / ev["litres_per_mm"]
    use = df[~df["excluded"] & df[LABEL].astype(bool) & ~df["is_empty"].fillna(False).astype(bool)]
    obs = []
    for r in ev.itertuples():
        u = use[(use.household_id == r.household_id) & (use.timestamp > r.start)
                & (use.timestamp <= r.end + pd.Timedelta(hours=1))]
        obs.append(len(u) > 0)
    ev["observable"] = obs
    return ev[ev.household_id.isin(df.household_id.unique())].reset_index(drop=True)


def event_metrics(df, on, events) -> tuple[dict, pd.DataFrame]:
    """Detection rate, median delay and false alarms per house-week for one alarm series."""
    eps = alarm_episodes(df, on)
    ev = events.copy()
    grace = pd.Timedelta(hours=DETECT_GRACE_H)
    det, delay = [], []
    ep_by_house = {h: g for h, g in eps.groupby("household_id")}
    fa_flags = np.ones(len(eps), bool)
    for r in ev.itertuples():
        g = ep_by_house.get(r.household_id)
        if g is None:
            det.append(False); delay.append(np.nan); continue
        hit = g[(g.start >= r.start) & (g.start <= r.end + grace)]
        det.append(len(hit) > 0)
        delay.append((hit.start.min() - r.start).total_seconds() / 3600 if len(hit) else np.nan)
        overl = (g.start <= r.end + grace) & (g.end >= r.start)
        fa_flags[g.index[overl.to_numpy()]] = False
    ev["detected"], ev["delay_h"] = det, delay
    house_weeks = (~df["excluded"]).sum() / 168.0
    o = ev[ev.observable]
    m = {
        "n_leaks": int(len(ev)), "n_observable": int(len(o)),
        "detection_rate": float(o.detected.mean()) if len(o) else np.nan,
        "median_delay_h": float(o.delay_h.median()) if o.detected.any() else np.nan,
        "n_alarms": int(len(eps)), "n_false_alarms": int(fa_flags.sum()),
        "false_alarms_per_house_week": float(fa_flags.sum() / house_weeks),
    }
    return m, ev


def hour_metrics(df, on, score) -> dict:
    u = ~df["excluded"].to_numpy(bool)
    y = df[LABEL].to_numpy(bool)[u]
    p = on[u]
    tp, fp, fn = (p & y).sum(), (p & ~y).sum(), (~p & y).sum()
    prec = tp / (tp + fp) if tp + fp else np.nan
    rec = tp / (tp + fn) if tp + fn else np.nan
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else np.nan
    s = np.nan_to_num(score[u], nan=np.nanmin(score[u]) if np.isfinite(score[u]).any() else 0)
    return {"hour_precision": prec, "hour_recall": rec, "hour_f1": f1,
            "pr_auc": float(average_precision_score(y, s)) if y.any() else np.nan,
            "hour_positive_rate": float(y.mean())}


def tune_threshold(df, score, events, k_grid=K_GRID, max_fa=MAX_FA_PER_HOUSE_WEEK, n_thr=60):
    """Pick (threshold, K) on VALIDATION houses: best detection rate with FA/house-week <= max_fa
    (ties: shorter median delay). Returns (best dict, full grid DataFrame)."""
    u = ~df["excluded"].to_numpy(bool) & np.isfinite(score)
    qs = np.unique(np.quantile(score[u], np.r_[np.linspace(0.5, 0.99, 40), 1 - np.logspace(-2, -4.5, n_thr - 40)]))
    rows = []
    for K in k_grid:
        for thr in qs:
            m, _ = event_metrics(df, alarm_state(df, score, thr, K), events)
            rows.append({"K": K, "threshold": float(thr), **m})
    grid = pd.DataFrame(rows)
    ok = grid[grid.false_alarms_per_house_week <= max_fa]
    if ok.empty:                       # nothing meets the FA budget: take the quietest setting
        best = grid.sort_values(["false_alarms_per_house_week", "detection_rate"], ascending=[True, False]).iloc[0]
    else:
        best = ok.sort_values(["detection_rate", "median_delay_h"], ascending=[False, True]).iloc[0]
    return best.to_dict(), grid
