"""The analysis jobs, run every 15 minutes for each tank group.

Each job takes `now` and only uses readings that had reached the server by then
(received_at <= now), so the same code runs live and when replaying history (demo seed, tests).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ml_bridge as mlb
from ..config import get_settings
from ..models import Alert, Device, Prediction, Reading, SupplyEvent, TankGroup
from ..services import queries as q

log = logging.getLogger("khazzan.jobs")

SUPPLY_RISE_FRAC = 0.03            # rise > 3% of capacity within 1 h = water coming in
SUPPLY_LOOKBACK = timedelta(days=14)
FORECAST_LOOKBACK = timedelta(days=15)  # 7-day use windows + 14-day refill history (ml/features.py)
LEAK_LOOKBACK = timedelta(hours=8 * 24)  # ml/leak_features.LIVE_LOOKBACK_H
LEAK_WARMUP_H = 48
LEAK_AUTO_RESOLVE = timedelta(hours=24)
LEAK_CONFIRM_H = 3                 # see docs/decisions.md: 0.9 -> 0.25 false alarms per house-week (validation)
LEAK_FRESH = timedelta(hours=8)    # only episodes still on (or ended < 8 h ago) create alerts
LEAK_MERGE = timedelta(hours=6)
NIGHT_FLOOR_MMPH = 2.0             # fallback rule: level falls > 2 mm/h even in the quietest night half-hour
LOW_WATER_FRAC = 0.15
LOW_WATER_CLEAR_FRAC = 0.20
OVERFLOW_MIN = timedelta(hours=1)
OVERFLOW_LOOKBACK = timedelta(hours=48)
LOW_BATTERY_MV = 3400
LOW_BATTERY_CLEAR_MV = 3500
MIN_HISTORY = timedelta(hours=6)

_fallback_logged: set[str] = set()


def _log_once(key: str, msg: str):
    if key not in _fallback_logged:
        _fallback_logged.add(key)
        log.warning(msg)


# ----------------------------------------------------------------------------- helpers

def _frame(db: Session, group: TankGroup, now: datetime, lookback: timedelta) -> pd.DataFrame:
    return q.readings_frame(db, group, now - lookback, now, received_by=now)


def _hourly_volume(df: pd.DataFrame, group: TankGroup, tz: str) -> pd.Series:
    """Hourly cleaned volume (same smoothing as ml/features.py): 30-min trailing median, hourly median."""
    r = mlb.to_ml_readings(df, tz).set_index("timestamp")["distance_mm"]
    grid = pd.date_range(r.index[0], r.index[-1], freq=mlb.STEP)
    lvl = (group.sensor_gap_mm + group.height_mm - r.reindex(grid)).clip(0, group.height_mm)
    clean = (lvl * group.litres_per_mm).rolling(6, min_periods=1).median()
    hourly = clean.resample("1h", label="right", closed="right").median()
    return hourly[hourly.index <= grid[-1]].ffill()


def open_alert(db: Session, group_id: int, type_: str, key: str | None = None) -> Alert | None:
    alerts = db.execute(select(Alert).where(Alert.tank_group_id == group_id, Alert.type == type_,
                                            Alert.resolved_at.is_(None))).scalars().all()
    if key is not None:
        alerts = [a for a in alerts if (a.details or {}).get("key") == key]
    return alerts[0] if alerts else None


def ensure_alert(db: Session, group: TankGroup, type_: str, severity: str, ar: str, en: str, now: datetime,
                 details: dict | None = None, key: str | None = None, created_at: datetime | None = None) -> Alert:
    """Open alert of this type (and key) if there is one, else a new one. Never two open at once."""
    a = open_alert(db, group.id, type_, key)
    if a is not None:
        if a.severity != severity:
            a.severity = severity
            a.message_ar, a.message_en = ar, en
        if details:
            a.details = {**(a.details or {}), **details, **({"key": key} if key else {})}
        return a
    a = Alert(tank_group_id=group.id, type=type_, severity=severity, message_ar=ar, message_en=en,
              created_at=created_at or now, details={**(details or {}), **({"key": key} if key else {})})
    db.add(a)
    db.flush()
    log.info("alert %s for tank group %s", type_, group.id)
    return a


def resolve_alerts(db: Session, group_id: int, type_: str, now: datetime, key: str | None = None) -> int:
    n = 0
    for a in db.execute(select(Alert).where(Alert.tank_group_id == group_id, Alert.type == type_,
                                            Alert.resolved_at.is_(None))).scalars():
        if key is None or (a.details or {}).get("key") == key:
            a.resolved_at = now
            n += 1
    return n


# ----------------------------------------------------------------------------- 1) supply events

def detect_supply(db: Session, group: TankGroup, now: datetime) -> list[SupplyEvent]:
    """Supply event = consecutive hours where the level rose > 3% of capacity within the hour."""
    tz = get_settings().app_timezone
    df = _frame(db, group, now, SUPPLY_LOOKBACK)
    if len(df) < 12:
        return []
    hourly = _hourly_volume(df, group, tz)
    flag = (hourly.diff() > SUPPLY_RISE_FRAC * group.total_capacity_l).to_numpy()
    idx = hourly.index
    runs, i = [], 0
    while i < len(flag):
        if flag[i]:
            j = i
            while j + 1 < len(flag) and flag[j + 1]:
                j += 1
            runs.append((idx[i] - pd.Timedelta(hours=1), idx[j], j == len(flag) - 1))
            i = j + 1
        else:
            i += 1

    existing = list(db.execute(select(SupplyEvent).where(SupplyEvent.tank_group_id == group.id,
                                                         SupplyEvent.source == "detected",
                                                         SupplyEvent.start_ts >= now - SUPPLY_LOOKBACK
                                                         - timedelta(days=2))).scalars())
    out = []
    for s_loc, e_loc, ongoing in runs:
        s, e = mlb.to_utc(s_loc, tz), mlb.to_utc(e_loc, tz)
        ongoing = ongoing and now - e <= timedelta(hours=1, minutes=30)
        end = None if ongoing else e
        match = next((ev for ev in existing if ev.start_ts <= e + timedelta(hours=1)
                      and (ev.end_ts is None or ev.end_ts >= s - timedelta(hours=1))), None)
        if match:
            match.start_ts = min(match.start_ts, s)
            match.end_ts = None if ongoing else max(match.end_ts or e, e)
        else:
            match = SupplyEvent(tank_group_id=group.id, start_ts=s, end_ts=end, source="detected")
            db.add(match)
            existing.append(match)
        out.append(match)
    # an event still marked ongoing whose rise has stopped: close it at the last rising hour
    for ev in existing:
        if ev.end_ts is None and ev not in out and now - ev.start_ts > timedelta(hours=2):
            ev.end_ts = ev.start_ts + timedelta(hours=1)
    db.flush()
    return out


# ----------------------------------------------------------------------------- 2) forecast

def forecast(db: Session, group: TankGroup, now: datetime) -> Prediction | None:
    """hours_to_empty from the saved LightGBM model (ml/features.py features, sensor-only).
    Falls back to the naive baseline (volume now / use in the last 24 h) if the model is missing."""
    tz = get_settings().app_timezone
    df = _frame(db, group, now, FORECAST_LOOKBACK)
    if df.empty or df["ts"].max() - df["ts"].min() < MIN_HISTORY:
        return None
    features, _, _ = mlb.ml()
    now_local = mlb.to_local(now, tz)
    f = features.features_from_readings(mlb.to_ml_readings(df, tz), mlb.tank_setup(group), until=now_local)
    f = f[f.index <= now_local]
    if f.empty or pd.isna(f["volume_now"].iloc[-1]):
        return None
    row = f.iloc[[-1]]
    model = mlb.load_model(mlb.FORECAST_MODEL_FILE)
    if model is not None:
        booster = model["model"]
        hours = float(booster.predict(row[model["features"]], num_iteration=booster.best_iteration)[0])
        name = mlb.FORECAST_MODEL_FILE.rsplit(".", 1)[0]
    else:
        _log_once("forecast", f"forecast model {mlb.FORECAST_MODEL_FILE} not found in models/: "
                              "using the naive baseline (volume / use in the last 24 h)")
        hours = float(row["naive_baseline"].iloc[0])
        name = "naive_baseline"
    if not np.isfinite(hours):
        return None
    hours -= (now_local - row.index[-1]).total_seconds() / 3600      # the feature row is at the hour
    hours = max(0.0, hours)
    nxt = q.next_supply_estimate(db, group.id, now)
    ongoing = q.supply_ongoing(db, group.id, now)
    runs_out = None if nxt is None or ongoing else bool(now + timedelta(hours=hours) < nxt)
    p = Prediction(tank_group_id=group.id, created_at=now, hours_to_empty=round(hours, 2),
                   runs_out_before_supply=False if ongoing else runs_out, model_name=name, next_supply_at=nxt)
    db.add(p)
    db.flush()
    return p


# ----------------------------------------------------------------------------- 3) leak detection

def _leak_frame(db: Session, group: TankGroup, now: datetime) -> pd.DataFrame | None:
    """Hourly leak features (ml/leak_features.py) + `excluded` (supply hours, warm-up)."""
    tz = get_settings().app_timezone
    df = _frame(db, group, now, LEAK_LOOKBACK)
    if df.empty or df["ts"].max() - df["ts"].min() < timedelta(hours=LEAK_WARMUP_H + 6):
        return None
    _, leak_features, _ = mlb.ml()
    now_local = mlb.to_local(now, tz)
    f = leak_features.leak_features_from_readings(mlb.to_ml_readings(df, tz), mlb.tank_setup(group),
                                                  until=now_local)
    f = f[f.index <= now_local].copy()
    # exclude hours with water coming in (detected supply events) and the warm-up, as in training
    busy = np.zeros(len(f), bool)
    for ev in q.supply_events(db, group.id, since=now - LEAK_LOOKBACK, until=now):
        s = mlb.to_local(ev.start_ts, tz)
        e = mlb.to_local(ev.end_ts, tz) if ev.end_ts else now_local
        busy |= (f.index > s) & (f.index - pd.Timedelta(hours=1) < e + pd.Timedelta(hours=1))
    f["excluded"] = busy | (f.index < f.index[0] + pd.Timedelta(hours=LEAK_WARMUP_H))
    f["household_id"] = group.id
    return f.reset_index()


def detect_leak(db: Session, group: TankGroup, now: datetime) -> list[Alert]:
    """Run the saved leak detector (or the night-floor rule) and keep leak_suspected alerts in sync."""
    tz = get_settings().app_timezone
    f = _leak_frame(db, group, now)
    if f is None or (~f["excluded"]).sum() == 0:
        return []
    _, _, det = mlb.ml()
    model = mlb.load_model(mlb.LEAK_MODEL_FILE)
    if model is not None:
        score = det.detector_scores(model, f)
        # app-level confirmation: the score must stay above the tuned threshold for LEAK_CONFIRM_H hours
        on = det.alarm_state(f, score, model["threshold"], max(model["K"], LEAK_CONFIRM_H))
        method = f"leak_{model['detector']}"
    else:
        _log_once("leak", f"leak model {mlb.LEAK_MODEL_FILE} not found in models/: using the night-floor rule")
        score = f["night_min_drop30_mmph"].to_numpy(float).copy()
        score[f["excluded"].to_numpy(bool)] = np.nan
        on = det.alarm_state(f, score, NIGHT_FLOOR_MMPH, 1)
        method = "night_floor_rule"
    eps = det.alarm_episodes(f, on)
    created = []
    last_hour = f["timestamp"].iloc[-1]
    for ep in eps.itertuples():
        if pd.Timestamp(ep.end) < last_hour - LEAK_FRESH:
            continue                       # old episode: it was (or should have been) handled back then
        start_utc = mlb.to_utc(pd.Timestamp(ep.start), tz)
        end_utc = mlb.to_utc(pd.Timestamp(ep.end), tz)
        key = start_utc.isoformat()
        known = db.execute(select(Alert).where(Alert.tank_group_id == group.id, Alert.type == "leak_suspected")
                           ).scalars().all()
        if any((a.details or {}).get("episode_start") == key
               or (a.created_at <= end_utc + LEAK_MERGE
                   and (a.resolved_at is None or a.resolved_at >= start_utc - LEAK_MERGE)) for a in known):
            continue                       # an alert (open or resolved) already covers this time
        rows = f[(f["timestamp"] >= ep.start) & (f["timestamp"] <= ep.end)]
        est = float(np.nanmedian(rows["med_min_drop30_lph_6h"])) if len(rows) else float("nan")
        details = {"episode_start": key, "method": method,
                   "estimated_loss_lph": round(est, 1) if np.isfinite(est) and est > 0 else None,
                   "max_score": float(np.nanmax(score[f.index.isin(rows.index)])) if len(rows) else None}
        created.append(ensure_alert(
            db, group, "leak_suspected", "warning",
            "يبدو أن هناك تسريب: مستوى الماء ينزل باستمرار حتى في الأوقات التي لا يُستعمل فيها الماء (مثل الليل). "
            "افحص الحنفيات والسيفون والعوّامة والمواسير.",
            "Possible leak: the water level keeps falling even when no one is using water (e.g. at night). "
            "Check taps, toilet cisterns, the float valve and the pipes.",
            now, details=details, created_at=start_utc))
    # auto-resolve after 24 quiet hours in which a leak could have been seen (water in the tank,
    # no supply running); an empty tank says nothing about a leak
    a = open_alert(db, group.id, "leak_suspected")
    if a is not None:
        on_pos = np.flatnonzero(on)
        after = f.iloc[on_pos[-1] + 1:] if len(on_pos) else f
        usable = (~after["excluded"]) & (after["fill_frac_now"] > 0.05)
        if usable.sum() >= LEAK_AUTO_RESOLVE.total_seconds() / 3600:
            a.resolved_at = now
    db.flush()
    return created


# ----------------------------------------------------------------------------- 4) alert rules

def check_overflow(db: Session, group: TankGroup, now: datetime) -> list[Alert]:
    """Level at the maximum for more than 1 h while a supply is on (= the float valve may not be closing)."""
    tz = get_settings().app_timezone
    df = _frame(db, group, now, OVERFLOW_LOOKBACK)
    if len(df) < 12:
        return []
    r = mlb.to_ml_readings(df, tz).set_index("timestamp")["distance_mm"]
    grid = pd.date_range(r.index[0], r.index[-1], freq=mlb.STEP)
    lvl = (group.sensor_gap_mm + group.height_mm - r.reindex(grid)).clip(0, group.height_mm)
    clean = lvl.rolling(6, min_periods=3).median()
    tol = max(15.0, 0.015 * group.height_mm)
    at_max = (clean >= group.height_mm - tol).to_numpy()
    events = q.supply_events(db, group.id, since=now - OVERFLOW_LOOKBACK, until=now)
    created = []
    i = 0
    while i < len(at_max):
        if not at_max[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(at_max) and at_max[j + 1]:
            j += 1
        s, e = grid[i], grid[j]
        i = j + 1
        if e - s < OVERFLOW_MIN:
            continue
        s_utc, e_utc = mlb.to_utc(s, tz), mlb.to_utc(e, tz)
        during = [ev for ev in events if ev.start_ts <= s_utc + timedelta(hours=1)
                  and (ev.end_ts is None or ev.end_ts + timedelta(hours=2) >= s_utc)]
        if not during:
            continue
        key = f"supply-{during[0].id}"
        known = db.execute(select(Alert).where(Alert.tank_group_id == group.id, Alert.type == "overflow")
                           ).scalars().all()
        if any((a.details or {}).get("key") == key for a in known) or open_alert(db, group.id, "overflow"):
            continue
        hours = round((e - s).total_seconds() / 3600, 1)
        created.append(ensure_alert(
            db, group, "overflow", "warning",
            f"الخزان ممتلئ والمياه ما زالت واصلة منذ أكثر من ساعة ({hours} ساعة). إذا كانت العوّامة لا تُغلق، "
            "فالماء يضيع من فتحة الفائض. تأكّد أن ماسورة الفائض لا تنزل منها مياه.",
            f"The tank has been full for over an hour ({hours} h) while water is still arriving. If the float "
            "valve does not close, water is lost through the overflow. Check that the overflow pipe is not running.",
            now, details={"full_since": s_utc.isoformat(), "full_until": e_utc.isoformat(), "hours": hours},
            key=key, created_at=s_utc + OVERFLOW_MIN))
    # resolve once the level has left the maximum for 6 h
    a = open_alert(db, group.id, "overflow")
    if a is not None and not at_max[-max(1, int(6 * 12)):].any():
        a.resolved_at = now
    db.flush()
    return created


def check_low_water(db: Session, group: TankGroup, now: datetime, pred: Prediction | None) -> Alert | None:
    latest = q.latest_reading(db, group, now)
    if latest is None:
        return None
    frac = latest["fill_pct"] / 100
    runs_out = bool(pred and pred.runs_out_before_supply)
    if frac < LOW_WATER_FRAC or runs_out:
        pct = round(latest["fill_pct"])
        if frac < LOW_WATER_FRAC:
            ar = f"مستوى الماء منخفض: {pct}% فقط ({latest['volume_l']:.0f} لتر). خفّف الاستهلاك أو اطلب صهريج."
            en = f"Low water: only {pct}% left ({latest['volume_l']:.0f} L). Save water or order a tanker."
            sev = "critical"
        else:
            ar = (f"المياه قد تنفد قبل دور المياه القادم (متوقع خلال {pred.hours_to_empty:.0f} ساعة تقريباً). "
                  "خفّف الاستهلاك.")
            en = (f"Water may run out before the next supply (in about {pred.hours_to_empty:.0f} h). "
                  "Try to use less.")
            sev = "warning"
        return ensure_alert(db, group, "low_water", sev, ar, en, now,
                            details={"fill_pct": round(latest["fill_pct"], 1),
                                     "hours_to_empty": pred.hours_to_empty if pred else None})
    if frac >= LOW_WATER_CLEAR_FRAC and not runs_out:
        resolve_alerts(db, group.id, "low_water", now)
    return None


def check_devices(db: Session, group: TankGroup, now: datetime) -> None:
    for d in db.execute(select(Device).where(Device.tank_group_id == group.id)).scalars():
        key = f"device-{d.id}"
        last_rx = db.execute(select(Reading.received_at).where(Reading.device_id == d.id,
                                                               Reading.received_at <= now)
                             .order_by(Reading.received_at.desc()).limit(1)).scalar()
        if last_rx is None and d.last_seen_at is not None and d.last_seen_at <= now:
            last_rx = d.last_seen_at
        if last_rx is not None and now - last_rx > q.offline_after():  # same window as the offline status
            mins = int((now - last_rx).total_seconds() // 60)
            ensure_alert(db, group, "device_offline", "warning",
                         f"جهاز خزّان ({d.device_uid}) لم يرسل قراءات منذ {mins} دقيقة. تأكّد من الكهرباء والواي فاي.",
                         f"Khazzan device {d.device_uid} has not sent readings for {mins} minutes. "
                         "Check its power and Wi-Fi.", now, details={"last_seen": last_rx.isoformat()}, key=key)
        elif last_rx is not None:
            resolve_alerts(db, group.id, "device_offline", now, key=key)

        batt = db.execute(select(Reading.battery_mv).where(Reading.device_id == d.id, Reading.ts <= now,
                                                           Reading.received_at <= now,
                                                           Reading.battery_mv.is_not(None))
                          .order_by(Reading.ts.desc()).limit(1)).scalar()
        if batt is not None and batt < LOW_BATTERY_MV:
            ensure_alert(db, group, "low_battery", "info",
                         f"بطارية جهاز خزّان ({d.device_uid}) ضعيفة ({batt} ملي فولت). اشحنها أو بدّلها قريباً.",
                         f"Battery of Khazzan device {d.device_uid} is low ({batt} mV). Charge or replace it soon.",
                         now, details={"battery_mv": int(batt)}, key=key)
        elif batt is not None and batt >= LOW_BATTERY_CLEAR_MV:
            resolve_alerts(db, group.id, "low_battery", now, key=key)
