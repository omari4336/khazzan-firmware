"""Run the analysis jobs for each tank group: live (every 15 min) or replayed over past data."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Device, TankGroup
from ..services.queries import utcnow
from . import analysis as A

log = logging.getLogger("khazzan.jobs")


def run_group(db: Session, group: TankGroup, now: datetime | None = None) -> dict:
    """Supply detection -> forecast -> leak detection -> alert rules, then commit."""
    now = now or utcnow()
    out = {"group": group.id}
    out["supply_events"] = len(A.detect_supply(db, group, now))
    pred = A.forecast(db, group, now)
    out["hours_to_empty"] = pred.hours_to_empty if pred else None
    out["leak_alerts"] = len(A.detect_leak(db, group, now))
    out["overflow_alerts"] = len(A.check_overflow(db, group, now))
    A.check_low_water(db, group, now, pred)
    A.check_devices(db, group, now)
    db.commit()
    return out


def groups_with_devices(db: Session, ids: list[int] | None = None) -> list[TankGroup]:
    q = select(TankGroup).where(TankGroup.id.in_(select(Device.tank_group_id)))
    if ids is not None:
        q = q.where(TankGroup.id.in_(ids))
    return list(db.execute(q.order_by(TankGroup.id)).scalars())


def run_all_groups(db: Session, now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    results = []
    for g in groups_with_devices(db):
        try:
            results.append(run_group(db, g, now))
        except Exception:
            log.exception("analysis failed for tank group %s", g.id)
            db.rollback()
    return results


def replay_history(db: Session, group_ids: list[int], start: datetime, end: datetime,
                   step: timedelta = timedelta(hours=6), verbose: bool = False) -> None:
    """Run the jobs at past times (every `step`, then at `end`) as if they had been running live.
    Each run only sees readings received by then, so alerts get their real times."""
    groups = groups_with_devices(db, group_ids)
    t = start
    times = []
    while t < end:
        times.append(t)
        t += step
    times.append(end)
    for i, t in enumerate(times):
        for g in groups:
            run_group(db, g, t)
        if verbose and (i % 20 == 0 or i == len(times) - 1):
            print(f"    jobs replay {i + 1}/{len(times)} ({t:%Y-%m-%d %H:%M} UTC)", flush=True)
