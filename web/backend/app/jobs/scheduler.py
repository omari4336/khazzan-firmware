"""APScheduler setup. Runs inside the API process (one uvicorn worker; see docs/decisions.md)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from ..config import get_settings
from ..db import SessionLocal

log = logging.getLogger("khazzan.scheduler")


def _with_session(fn):
    def run():
        db = SessionLocal()
        try:
            fn(db)
        except Exception:  # a failing job must not kill the scheduler
            log.exception("job %s failed", fn.__name__)
            db.rollback()
        finally:
            db.close()
    run.__name__ = fn.__name__
    return run


def build_scheduler() -> BackgroundScheduler:
    from .live_replay import replay_tick
    from .runner import run_all_groups

    s = get_settings()
    sched = BackgroundScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1})
    sched.add_job(_with_session(run_all_groups), "interval", minutes=s.job_interval_minutes, id="analysis",
                  next_run_time=datetime.now(timezone.utc) + timedelta(seconds=20))   # first run soon after start
    if s.live_replay_enabled:
        sched.add_job(_with_session(replay_tick), "interval", seconds=s.live_replay_interval_seconds,
                      id="live_replay")
    return sched
