"""Research page: link quality per device and the ML metric tables from results/."""
from __future__ import annotations

import csv
from datetime import timedelta

import numpy as np
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user, user_group_ids
from ..models import Device, User
from ..services import queries as q

router = APIRouter(prefix="/api/v1/research", tags=["research"])

LATE_AFTER_S = 600          # uploaded more than 10 min after it was measured = sent after an outage
GAP_FACTOR = 3              # a hole of > 3 sample intervals in the timestamps = readings lost


class DeviceStats(BaseModel):
    device_id: int
    device_uid: str
    link_type: str
    tank_group_id: int
    days: float
    reading_count: int
    interval_s: float | None
    expected_count: int | None
    delivery_rate: float | None          # readings stored / readings expected
    gaps: int                            # holes in the timestamps (readings never arrived)
    missing_minutes: float
    outages: int                         # periods uploaded late (store-and-forward after an outage)
    late_readings: int
    delay_median_s: float | None
    delay_p95_s: float | None
    delay_max_s: float | None


def _device_stats(db: Session, d: Device, days: int) -> DeviceStats:
    now = q.utcnow()
    df = q.readings_frame(db, d.tank_group, now - timedelta(days=days), now)
    base = dict(device_id=d.id, device_uid=d.device_uid, link_type=d.link_type, tank_group_id=d.tank_group_id)
    if df.empty:
        return DeviceStats(**base, days=0, reading_count=0, interval_s=None, expected_count=None, delivery_rate=None,
                           gaps=0, missing_minutes=0, outages=0, late_readings=0, delay_median_s=None,
                           delay_p95_s=None, delay_max_s=None)
    ts = df["ts"].sort_values()
    step = ts.diff().dt.total_seconds().dropna()
    interval = float(step.median()) if len(step) else None
    span_s = (ts.iloc[-1] - ts.iloc[0]).total_seconds()
    expected = int(span_s / interval) + 1 if interval else None
    holes = step[step > GAP_FACTOR * interval] if interval else step.iloc[:0]
    delay = (df["received_at"] - df["ts"]).dt.total_seconds().clip(lower=0)
    late = (delay > LATE_AFTER_S).to_numpy()
    outages = int(np.sum(late & ~np.r_[False, late[:-1]]))
    return DeviceStats(
        **base, days=round(span_s / 86400, 2), reading_count=len(df), interval_s=interval, expected_count=expected,
        delivery_rate=round(min(1.0, len(df) / expected), 4) if expected else None,
        gaps=int(len(holes)), missing_minutes=round(float((holes - interval).sum()) / 60, 1) if interval else 0,
        outages=outages, late_readings=int(late.sum()),
        delay_median_s=round(float(delay.median()), 1), delay_p95_s=round(float(delay.quantile(0.95)), 1),
        delay_max_s=round(float(delay.max()), 1))


@router.get("/devices", response_model=list[DeviceStats])
def device_stats(days: int = Query(30, ge=1, le=365), user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    ids = user_group_ids(db, user.id)
    if not ids:
        return []
    devs = db.execute(select(Device).where(Device.tank_group_id.in_(ids)).order_by(Device.id)).scalars()
    return [_device_stats(db, d, days) for d in devs]


METRIC_FILES = {
    "forecast_metrics": "forecast_metrics.csv",
    "forecast_live_vs_ideal": "forecast_live_vs_ideal.csv",
    "leak_metrics": "leak_metrics.csv",
    "learning_curve": "learning_curve.csv",
}


def _num(v: str):
    if v == "":
        return None
    try:
        f = float(v)
        return int(f) if f.is_integer() and "." not in v else f
    except ValueError:
        return v


@router.get("/model-metrics", description="Metric tables written by the ML scripts to results/ (if present).")
def model_metrics(user: User = Depends(get_current_user)):
    out = {}
    folder = get_settings().results_dir
    for key, name in METRIC_FILES.items():
        p = folder / name
        if p.exists():
            with open(p, newline="", encoding="utf-8") as fh:
                out[key] = [{k: _num(v) for k, v in row.items()} for row in csv.DictReader(fh)]
    return {"available": sorted(out), "tables": out}
