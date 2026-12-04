"""Readings history, live status, supply events, predictions and alerts."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user, owned_alert, owned_group, user_group_ids
from ..models import Alert, Prediction, SupplyEvent, User
from ..schemas import (AlertOut, DeviceStatus, DeviceOut, HouseholdOut, LatestReading, PredictionOut,
                       ReadingsOut, StatusOut, SupplyEventIn, SupplyEventOut, TankGroupOut)
from ..services import queries as q

router = APIRouter(prefix="/api/v1", tags=["data"])

RANGES = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}


def prediction_out(p: Prediction | None) -> PredictionOut | None:
    if p is None:
        return None
    out = PredictionOut.model_validate(p)
    if p.hours_to_empty is not None:
        out.empty_at = p.created_at + timedelta(hours=p.hours_to_empty)
    return out


@router.get("/tank-groups/{group_id}/readings", response_model=ReadingsOut,
            description="Raw readings for ranges up to 24 h, hourly averages for longer ranges.")
def get_readings(group_id: int, range: Literal["24h", "7d", "30d"] | None = "24h",  # noqa: A002
                 start: datetime | None = None, end: datetime | None = None,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = owned_group(db, user, group_id)
    end = end or q.utcnow()
    start = start or end - RANGES[range or "24h"]
    if start >= end:
        raise HTTPException(422, "start must be before end")
    if end - start > timedelta(days=400):
        raise HTTPException(422, "range too long (max 400 days)")
    res, pts = q.readings_series(db, g, start, end)
    return ReadingsOut(resolution=res, start=start, end=end, points=pts)


@router.get("/tank-groups/{group_id}/status", response_model=StatusOut)
def get_status(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = owned_group(db, user, group_id)
    now = q.utcnow()
    latest = q.latest_reading(db, g, now)
    return StatusOut(
        tank_group=TankGroupOut.model_validate(g),
        household=HouseholdOut.model_validate(g.household),
        latest=LatestReading(**latest) if latest else None,
        prediction=prediction_out(q.latest_prediction(db, g.id)),
        next_supply_at=q.next_supply_estimate(db, g.id, now),
        supply_ongoing=q.supply_ongoing(db, g.id, now),
        devices=[DeviceStatus(**DeviceOut.model_validate(d).model_dump(), online=q.device_online(d, now))
                 for d in g.devices],
        open_alerts=[AlertOut.model_validate(a) for a in q.open_alerts(db, [g.id])],
    )


@router.get("/tank-groups/{group_id}/supply-events", response_model=list[SupplyEventOut])
def list_supply(group_id: int, days: int = Query(30, ge=1, le=400), user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    g = owned_group(db, user, group_id)
    return q.supply_events(db, g.id, since=q.utcnow() - timedelta(days=days))


@router.post("/tank-groups/{group_id}/supply-events", response_model=SupplyEventOut, status_code=201,
             description="Record a supply period by hand (source = manual).")
def add_supply(group_id: int, body: SupplyEventIn, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    g = owned_group(db, user, group_id)
    if body.end_ts and body.end_ts <= body.start_ts:
        raise HTTPException(422, "end_ts must be after start_ts")
    e = SupplyEvent(tank_group_id=g.id, start_ts=body.start_ts, end_ts=body.end_ts, source="manual")
    db.add(e)
    db.commit()
    return e


@router.get("/tank-groups/{group_id}/predictions", response_model=list[PredictionOut])
def list_predictions(group_id: int, limit: int = Query(48, ge=1, le=1000), user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    g = owned_group(db, user, group_id)
    rows = db.execute(select(Prediction).where(Prediction.tank_group_id == g.id)
                      .order_by(Prediction.created_at.desc()).limit(limit)).scalars()
    return [prediction_out(p) for p in rows]


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(status: Literal["open", "resolved", "all"] = "all", tank_group_id: int | None = None,
                limit: int = Query(200, ge=1, le=1000), user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    ids = [owned_group(db, user, tank_group_id).id] if tank_group_id else user_group_ids(db, user.id)
    if not ids:
        return []
    stmt = select(Alert).where(Alert.tank_group_id.in_(ids))
    if status == "open":
        stmt = stmt.where(Alert.resolved_at.is_(None))
    elif status == "resolved":
        stmt = stmt.where(Alert.resolved_at.is_not(None))
    return db.execute(stmt.order_by(Alert.created_at.desc()).limit(limit)).scalars()


@router.post("/alerts/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(alert_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = owned_alert(db, user, alert_id)
    if a.resolved_at is None:
        a.resolved_at = q.utcnow()
        db.commit()
    return a
