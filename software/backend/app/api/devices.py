"""Device API: the contract the ESP32 firmware follows (see docs/api.md)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Device
from ..security import verify_device_token
from ..services.rapid_drop import check_rapid_drop
from ..services.ingest import MAX_BATCH, find_device, ingest_readings

router = APIRouter(prefix="/api/v1/devices", tags=["device"])


class ReadingIn(BaseModel):
    ts: datetime = Field(description="When the reading was taken (ISO 8601; UTC if no offset is given)")
    distance_mm: float | None = Field(description="Sensor face to water surface, mm (engineering envelope 0-6022.74955; configured geometry also enforced; not a validated sensor range)")
    rssi: int | None = None
    battery_mv: int | None = None


class ReadingsBatch(BaseModel):
    device_uid: str = Field(min_length=1, max_length=64)
    readings: list[ReadingIn] = Field(max_length=MAX_BATCH)


class ReadingsResult(BaseModel):
    accepted: int
    duplicates: int
    rejected: int = 0
    errors: list[dict] = []


@router.post("/readings", response_model=ReadingsResult,
             responses={401: {"description": "Unknown device or wrong X-Device-Token"}})
def post_readings(batch: ReadingsBatch, x_device_token: str | None = Header(default=None),
                  db: Session = Depends(get_db)):
    device = find_device(db, batch.device_uid)
    if device is None or not verify_device_token(x_device_token, device.token_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid device credentials")
    # Authenticated empty batches signal contact only, never water level.
    if not batch.readings:
        db.execute(
            update(Device)
            .where(Device.id == device.id,
                   or_(Device.last_seen_at.is_(None), Device.last_seen_at < func.now()))
            .values(last_seen_at=func.now())
            .execution_options(synchronize_session=False)
        )
        db.commit()
        return ReadingsResult(accepted=0, duplicates=0, rejected=0, errors=[])
    # Serialize same-device batches. Persist the alert and accepted samples atomically.
    db.refresh(device, with_for_update=True)
    res = ingest_readings(db, device, [r.model_dump() for r in batch.readings], commit=False)
    if res.inserted_ts:
        check_rapid_drop(db, device, res.inserted_ts, datetime.now(timezone.utc))
    db.commit()
    return ReadingsResult(accepted=res.accepted, duplicates=res.duplicates, rejected=res.rejected,
                          errors=res.errors)
