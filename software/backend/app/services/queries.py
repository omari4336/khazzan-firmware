"""Read helpers shared by the API, the background jobs and the chat tools."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Alert, Device, Prediction, SupplyEvent, TankGroup

RAW_MAX_RANGE = timedelta(hours=24)
WEEK = timedelta(days=7)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------------------- readings

def readings_series(db: Session, group: TankGroup, start: datetime, end: datetime,
                    resolution: str | None = None) -> tuple[str, list[dict]]:
    """Level history of a tank group: raw readings for ranges up to 24 h, hourly averages beyond."""
    if resolution is None:
        resolution = "raw" if end - start <= RAW_MAX_RANGE else "hourly"
    params = {"g": group.id, "start": start, "end": end}
    if resolution == "raw":
        sql = """SELECT r.ts, AVG(r.level_mm) AS level_mm, AVG(r.volume_l) AS volume_l
                 FROM readings r JOIN devices d ON d.id = r.device_id
                 WHERE d.tank_group_id = :g AND r.ts >= :start AND r.ts <= :end
                 GROUP BY r.ts ORDER BY r.ts"""
    else:
        sql = """SELECT date_trunc('hour', r.ts) AS ts, AVG(r.level_mm) AS level_mm, AVG(r.volume_l) AS volume_l
                 FROM readings r JOIN devices d ON d.id = r.device_id
                 WHERE d.tank_group_id = :g AND r.ts >= :start AND r.ts <= :end
                 GROUP BY 1 ORDER BY 1"""
    rows = db.execute(text(sql), params).all()
    cap = group.total_capacity_l
    return resolution, [{"ts": r.ts, "level_mm": float(r.level_mm), "volume_l": float(r.volume_l),
                         "fill_pct": 100.0 * float(r.volume_l) / cap} for r in rows]


def latest_reading(db: Session, group: TankGroup, now: datetime | None = None) -> dict | None:
    """Latest stored timestamp, without temporal filtering or relabelling a median as latest."""
    row = db.execute(text("""
        SELECT r.ts, AVG(r.level_mm) AS level_mm, AVG(r.volume_l) AS volume_l
        FROM readings r JOIN devices d ON d.id = r.device_id
        WHERE d.tank_group_id = :g AND r.ts <= :now
        GROUP BY r.ts ORDER BY r.ts DESC LIMIT 1
        """), {"g": group.id, "now": now or utcnow()}).first()
    if row is None:
        return None
    return {"ts": row.ts, "level_mm": float(row.level_mm), "volume_l": float(row.volume_l),
            "fill_pct": 100.0 * float(row.volume_l) / group.total_capacity_l}


def readings_frame(db: Session, group: TankGroup, start: datetime, end: datetime,
                   received_by: datetime | None = None) -> pd.DataFrame:
    """Raw readings of a group as a DataFrame (timestamp UTC, distance_mm, level_mm, volume_l, received_at).

    received_by: only readings that had reached the server by then (used when replaying history).
    """
    sql = """SELECT r.ts, r.received_at, r.distance_mm, r.level_mm, r.volume_l, r.battery_mv, r.rssi
             FROM readings r JOIN devices d ON d.id = r.device_id
             WHERE d.tank_group_id = :g AND r.ts > :start AND r.ts <= :end"""
    params = {"g": group.id, "start": start, "end": end}
    if received_by is not None:
        sql += " AND r.received_at <= :rb"
        params["rb"] = received_by
    rows = db.execute(text(sql + " ORDER BY r.ts"), params).all()
    df = pd.DataFrame(rows, columns=["ts", "received_at", "distance_mm", "level_mm", "volume_l", "battery_mv",
                                     "rssi"])
    if not df.empty:
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        df["received_at"] = pd.to_datetime(df["received_at"], utc=True)
    return df


# ----------------------------------------------------------------------------- supply

def supply_events(db: Session, group_id: int, since: datetime | None = None,
                  until: datetime | None = None) -> list[SupplyEvent]:
    q = select(SupplyEvent).where(SupplyEvent.tank_group_id == group_id)
    if since is not None:
        q = q.where((SupplyEvent.end_ts.is_(None)) | (SupplyEvent.end_ts >= since))
    if until is not None:
        q = q.where(SupplyEvent.start_ts <= until)
    return list(db.execute(q.order_by(SupplyEvent.start_ts)).scalars())


def supply_ongoing(db: Session, group_id: int, now: datetime | None = None) -> bool:
    now = now or utcnow()
    evs = supply_events(db, group_id, since=now - timedelta(hours=2), until=now)
    return any(e.end_ts is None or e.end_ts >= now - timedelta(hours=1) for e in evs)


def next_supply_estimate(db: Session, group_id: int, now: datetime | None = None) -> datetime | None:
    """Next water day, assuming the weekly schedule repeats.

    Every supply start in the last 4 weeks is projected forward in steps of 7 days. Starts at a
    weekday/hour seen in 2+ weeks are trusted first (a one-off tanker delivery does not repeat).
    """
    now = now or utcnow()
    evs = [e for e in supply_events(db, group_id, since=now - 4 * WEEK, until=now)
           if e.start_ts >= now - 4 * WEEK]
    if not evs:
        return None
    slot = lambda t: (t.weekday(), round(t.hour / 3))  # noqa: E731  (weekday, 3-hour slot)
    counts = Counter(slot(e.start_ts) for e in evs)
    repeating = [e for e in evs if counts[slot(e.start_ts)] >= 2]
    base = repeating or evs
    cands = []
    for e in base:
        k = max(1, -(-(now - e.start_ts) // WEEK))       # ceil, at least one week ahead
        cands.append(e.start_ts + k * WEEK)
    return min(cands)


# ----------------------------------------------------------------------------- predictions, alerts, devices

def latest_prediction(db: Session, group_id: int) -> Prediction | None:
    return db.execute(select(Prediction).where(Prediction.tank_group_id == group_id)
                      .order_by(Prediction.created_at.desc()).limit(1)).scalar_one_or_none()


def open_alerts(db: Session, group_ids: list[int]) -> list[Alert]:
    if not group_ids:
        return []
    return list(db.execute(select(Alert).where(Alert.tank_group_id.in_(group_ids), Alert.resolved_at.is_(None))
                           .order_by(Alert.created_at.desc())).scalars())


def offline_after() -> timedelta:
    """No contact for longer than this = offline (one wake interval plus grace). Also the offline-alert window."""
    s = get_settings()
    return timedelta(minutes=s.device_wake_interval_minutes + s.device_grace_minutes)


def device_status(d: Device, now: datetime | None = None) -> str:
    """online: contact in the last couple of minutes (awake); sleeping: within one wake interval plus grace
    (deep sleep between sends); offline: nothing for longer, or never seen. Based on last_seen_at, the last
    authenticated contact (a batch of readings, or an empty batch from a device that woke but had none)."""
    now = now or utcnow()
    if d.last_seen_at is None:
        return "offline"
    s = get_settings()
    age = now - d.last_seen_at
    if age <= timedelta(seconds=s.device_awake_seconds):
        return "online"
    if age <= offline_after():
        return "sleeping"
    return "offline"


def device_expected_by(d: Device) -> datetime | None:
    """Latest time the next contact is due before the device counts as offline."""
    return None if d.last_seen_at is None else d.last_seen_at + offline_after()


def device_online(d: Device, now: datetime | None = None) -> bool:
    """Reachable (awake or in deep sleep). Kept for clients that only know the old `online` field."""
    return device_status(d, now) != "offline"


def device_out(d: Device, now: datetime | None = None) -> dict:
    """DeviceStatus fields for one device."""
    now = now or utcnow()
    status = device_status(d, now)
    return {"status": status, "online": status != "offline", "expected_by": device_expected_by(d)}


# ----------------------------------------------------------------------------- usage

def usage_summary(db: Session, group: TankGroup, days: float, now: datetime | None = None,
                  people: int | None = None) -> dict:
    """Water used (level drops, refills ignored) over the last `days`, from hourly averages."""
    now = now or utcnow()
    start = now - timedelta(days=days)
    _, pts = readings_series(db, group, start - timedelta(hours=1), now, resolution="hourly")
    if len(pts) < 2:
        return {"days": days, "used_l": None, "per_day_l": None, "per_person_day_l": None, "hours_with_data": 0}
    s = pd.Series([p["volume_l"] for p in pts], index=pd.DatetimeIndex([p["ts"] for p in pts]))
    s = s.asfreq("1h").interpolate(limit=3)
    drop = (-s.diff()).clip(lower=0)
    drop = drop[drop.index >= start]
    used = float(drop.sum())
    hours = int(drop.notna().sum())
    span_days = max(hours / 24.0, 1 / 24)
    per_day = used / span_days
    return {"days": days, "used_l": round(used, 1), "per_day_l": round(per_day, 1),
            "per_person_day_l": round(per_day / people, 1) if people else None,
            "hours_with_data": hours, "from": start, "to": now}
