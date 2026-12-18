"""The one insert path for sensor readings (device API, demo seed and live replay all use it)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..conversion import MAX_DISTANCE_MM, MIN_DISTANCE_MM, convert
from ..models import Device, Reading, TankGroup

MAX_FUTURE = timedelta(minutes=10)
MAX_BATCH = 500
CHUNK = 1000          # rows per INSERT statement


@dataclass
class IngestResult:
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    inserted_ts: list[datetime] = field(default_factory=list)
    errors: list = field(default_factory=list)   # [{"index": i, "reason": "..."}], first 20 only


def _as_utc(ts: datetime) -> datetime:
    """Timestamps without a zone are taken as UTC."""
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


def ingest_readings(db: Session, device: Device, items: list[dict], received_at: datetime | None = None,
                    commit: bool = True) -> IngestResult:
    """Validate, convert and store readings for one device.

    items: dicts with ts (datetime), distance_mm, optional rssi, battery_mv, and optional received_at
    (only the demo replay sets it, to keep the simulated upload delay).
    Invalid readings are skipped and counted as `rejected`; readings already stored (same device + ts)
    are skipped by ON CONFLICT DO NOTHING and counted as `duplicates`.
    """
    now = datetime.now(timezone.utc)
    received_default = _as_utc(received_at) if received_at else now
    group: TankGroup = device.tank_group or db.get(TankGroup, device.tank_group_id)
    res = IngestResult()

    rows: dict[datetime, dict] = {}
    for i, it in enumerate(items):
        ts = _as_utc(it["ts"])
        dist = it.get("distance_mm")
        rec = _as_utc(it["received_at"]) if it.get("received_at") else received_default
        reason = None
        if dist is None or not isinstance(dist, (int, float)) or math.isnan(dist):
            reason = "distance_mm missing"
        elif not (MIN_DISTANCE_MM <= dist <= MAX_DISTANCE_MM):
            reason = f"distance_mm outside {MIN_DISTANCE_MM:.0f}-{MAX_DISTANCE_MM:.0f}"
        elif not (group.sensor_gap_mm <= dist <= group.sensor_gap_mm + group.height_mm):
            reason = "distance_mm outside configured tank geometry; not clamped"
        elif ts > max(rec, now) + MAX_FUTURE:
            reason = "timestamp more than 10 min in the future"
        if reason:
            res.rejected += 1
            if len(res.errors) < 20:
                res.errors.append({"index": i, "reason": reason})
            continue
        if ts in rows:                 # the same timestamp twice in one batch
            res.duplicates += 1
            continue
        level, vol = convert(float(dist), group.height_mm, group.sensor_gap_mm, group.litres_per_mm)
        rows[ts] = {"device_id": device.id, "ts": ts, "received_at": rec, "distance_mm": float(dist),
                    "level_mm": level, "volume_l": vol, "rssi": it.get("rssi"), "battery_mv": it.get("battery_mv")}

    values = list(rows.values())
    for k in range(0, len(values), CHUNK):
        part = values[k:k + CHUNK]
        stmt = insert(Reading).values(part).on_conflict_do_nothing(index_elements=["device_id", "ts"])
        inserted = db.execute(stmt.returning(Reading.ts)).scalars().all()
        res.inserted_ts.extend(inserted)
        res.accepted += len(inserted)
        res.duplicates += len(part) - len(inserted)

    # device health: last contact + signal / battery from the newest reading in this batch
    if values:
        newest = max(values, key=lambda r: r["ts"])
        device.last_seen_at = max(_as_utc(device.last_seen_at or newest["received_at"]),
                                  max(r["received_at"] for r in values))
        if newest["rssi"] is not None:
            device.last_rssi = newest["rssi"]
        if newest["battery_mv"] is not None:
            device.last_battery_mv = newest["battery_mv"]
    elif items:
        device.last_seen_at = max(_as_utc(device.last_seen_at or received_default), received_default)
    if commit:
        db.commit()
    return res


def find_device(db: Session, device_uid: str) -> Device | None:
    return db.execute(select(Device).where(Device.device_uid == device_uid)).scalar_one_or_none()
