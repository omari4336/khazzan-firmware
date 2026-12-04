"""Live replay for the demo: feed the simulated "future" readings saved by seed_demo.py as their
upload time (received_at) passes, through the normal insert path."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Reading
from ..services.ingest import find_device, ingest_readings

log = logging.getLogger("khazzan.live_replay")


def replay_tick(db: Session, now: datetime | None = None) -> int:
    """Insert every saved demo reading whose received_at <= now. Returns how many were new."""
    now = now or datetime.now(timezone.utc)
    folder = get_settings().demo_replay_dir
    total = 0
    if not folder.exists():
        return 0
    for f in sorted(folder.glob("*.parquet")):
        dev = find_device(db, f.stem)
        if dev is None:
            continue
        last = db.execute(select(func.max(Reading.ts)).where(Reading.device_id == dev.id)).scalar()
        df = pd.read_parquet(f)
        due = df[df["received_at"] <= pd.Timestamp(now)]
        if last is not None:
            due = due[due["ts"] > pd.Timestamp(last) - timedelta(hours=6)]   # late uploads still come in
        if due.empty:
            continue
        items = [{"ts": r.ts.to_pydatetime(), "received_at": r.received_at.to_pydatetime(),
                  "distance_mm": float(r.distance_mm), "rssi": int(r.rssi), "battery_mv": int(r.battery_mv)}
                 for r in due.itertuples()]
        for k in range(0, len(items), 500):
            total += ingest_readings(db, dev, items[k:k + 500]).accepted
    if total:
        log.info("live replay: %d new demo readings", total)
    return total
