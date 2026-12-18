"""Immediate, provisional change warning. Never infer a leak or consumption."""
from datetime import datetime, timedelta, timezone
from math import isfinite

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Alert, Device, Reading

WINDOW = timedelta(minutes=15)
DROP_POINTS = 20


def utc(ts: datetime) -> datetime:
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


def check_rapid_drop(db: Session, device: Device, inserted: list[datetime], now: datetime) -> None:
    """Caller holds the device row lock. Ignore replayed history and other devices."""
    fresh = {utc(ts) for ts in inserted if now - WINDOW <= utc(ts) <= now}
    if not fresh:
        return
    height = device.tank_group.height_mm
    if not isfinite(height) or height <= 0:
        return
    # Include adjacent measurements even when a batch arrived out of order.
    rows = db.execute(select(Reading.ts, Reading.level_mm).where(
        Reading.device_id == device.id, Reading.ts >= min(fresh) - WINDOW,
        Reading.ts <= now).order_by(Reading.ts.desc())).all()
    for newer, older in zip(rows, rows[1:]):
        start, end = utc(older.ts), utc(newer.ts)
        if (end not in fresh and start not in fresh) or not timedelta(0) < end - start <= WINDOW:
            continue
        if not 0 <= newer.level_mm < older.level_mm <= height:
            continue
        before, after = (100 * x / height for x in (older.level_mm, newer.level_mm))
        if (older.level_mm - newer.level_mm) * 100 < DROP_POINTS * height:
            continue
        existing = db.scalars(select(Alert).where(
            Alert.tank_group_id == device.tank_group_id, Alert.type == "rapid_drop",
            Alert.resolved_at.is_(None)))
        if any((alert.details or {}).get("device_id") == device.id for alert in existing):
            return
        minutes = (end - start).total_seconds() / 60
        db.add(Alert(
            tank_group_id=device.tank_group_id, type="rapid_drop", severity="critical", created_at=now,
            message_ar=(f"انخفض المستوى المقاس من {before:.1f}% إلى {after:.1f}% خلال {minutes:.1f} دقيقة. "
                        "تحقّق من ثبات الحساس وافحص الخزان والاستخدام. هذا التغيّر وحده لا يؤكد تسرّباً."),
            message_en=(f"Measured level fell from {before:.1f}% to {after:.1f}% in {minutes:.1f} min. "
                        "Check sensor position, the tank and water use. This change alone cannot confirm a leak."),
            details={"device_id": device.id, "from_ts": start.isoformat(), "to_ts": end.isoformat(),
                     "drop_points": before - after, "interval_seconds": (end-start).total_seconds()}))
        return
