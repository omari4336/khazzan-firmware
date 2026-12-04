"""Intermittent supply schedule -> concrete supply events with jitter and skips."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import List

import numpy as np

from .config import SupplySchedule


def build_supply_events(rng: np.random.Generator, sched: SupplySchedule,
                        start: datetime, n_minutes: int) -> List[dict]:
    """List of supply events: start/end minute (from simulation start), inflow, skipped."""
    events = []
    first_day = start.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=7)
    n_days = n_minutes // 1440 + 9
    for d in range(n_days):
        day = first_day + timedelta(days=d)
        if day.weekday() not in sched.weekdays:
            continue
        t_start = day + timedelta(hours=sched.start_hour + rng.normal(0, sched.start_jitter_h / 2))
        dur_h = max(1.0, sched.duration_h * (1 + rng.normal(0, sched.duration_jitter_frac / 2)))
        s = int((t_start - start).total_seconds() // 60)
        e = s + int(dur_h * 60)
        if e <= 0 or s >= n_minutes:
            continue
        events.append({
            "start_min": max(s, 0),
            "end_min": min(e, n_minutes),
            "inflow_lpm": float(max(1.0, sched.inflow_lpm * (1 + rng.normal(0, sched.inflow_jitter_frac / 2)))),
            "skipped": bool(rng.random() < sched.skip_prob),
        })
    return events


def supply_arrays(events: List[dict], n_minutes: int):
    """Per-minute arrays: water available in the street (bool) and fill rate (L/min)."""
    on = np.zeros(n_minutes, dtype=bool)
    rate = np.zeros(n_minutes)
    for ev in events:
        if ev["skipped"]:
            continue
        on[ev["start_min"]:ev["end_min"]] = True
        rate[ev["start_min"]:ev["end_min"]] = ev["inflow_lpm"]
    return on, rate
