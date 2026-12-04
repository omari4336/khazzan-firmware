"""Create the demo account: 1 user, 3 households with one Wi-Fi device each, 30 days of history.

usage (from khazzan/backend):  python scripts/seed_demo.py [--days 30] [--no-jobs]

The readings come from the khazzan_sim simulator and go through the SAME insert path as a real
device (app.services.ingest.ingest_readings), keeping the simulated upload delay (received_at).
The simulation continues 14 days into the future; those readings are saved to var/demo_replay/
so the optional live-replay job (LIVE_REPLAY_ENABLED=true) can feed them in real time.
Afterwards the background jobs are replayed over the history (supply detection, forecast, leak
and alert rules), so the dashboard and the alert history are filled.

Running it again deletes the demo user and everything under it, then recreates it.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from khazzan_sim import LINK_PROFILES, Fault, Household, SupplySchedule, TankGroup, simulate_household  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Device, Household as DbHousehold, TankGroup as DbTankGroup, User  # noqa: E402
from app.security import hash_device_token, hash_password, new_device_token  # noqa: E402
from app.services.ingest import ingest_readings  # noqa: E402

DEMO_EMAIL = "demo@khazzan.app"
DEMO_PASSWORD = "demo1234"
FUTURE_DAYS = 14
BATCH = 500


def demo_houses(now_local: datetime, days: int) -> list[dict]:
    """Three households with a story each. Supply weekdays are set relative to today, so the demo
    always shows: a leak going on now, an overflow during the last supply, and a tank running low."""
    wd = now_local.weekday()
    m = lambda d: int(d * 1440)  # noqa: E731  (days from simulation start -> minutes)
    zarqa_supply = now_local - timedelta(hours=50)      # last water day ended ~1.5 days ago
    return [
        dict(uid="DEMO-AMMAN-01", name="بيت أبو أحمد", city="عمّان", rssi=-58, batt=(4120, 4010),
             hh=Household("demo_amman", people=6, consumption_scale=1.0, initial_fill_frac=0.7,
                          tanks=TankGroup(4, 2000.0, 1300.0, 60.0),
                          supply=SupplySchedule(weekdays=[(wd - 2) % 7], start_hour=8.0, duration_h=24.0,
                                                inflow_lpm=14.0, skip_prob=0.0),
                          faults=[Fault("leak", m(days - 21), m(0.6), 45.0),          # past leak, 14 h
                                  Fault("leak", m(days - 0.75), m(4), 45.0)])),        # started 18 h ago
        dict(uid="DEMO-SALT-01", name="شقة أم خالد", city="السلط", rssi=-67, batt=(4000, 3880),
             hh=Household("demo_salt", people=4, consumption_scale=0.9, initial_fill_frac=0.6,
                          tanks=TankGroup(2, 1500.0, 1250.0, 80.0),
                          supply=SupplySchedule(weekdays=[(wd - 4) % 7], start_hour=14.0, duration_h=18.0,
                                                inflow_lpm=12.0, skip_prob=0.0),
                          faults=[Fault("float_valve", m(days - 12), m(10))])),       # covers the last supply
        dict(uid="DEMO-ZARQA-01", name="بيت أبو سامر", city="الزرقاء", rssi=-79, batt=(3650, 3350),
             hh=Household("demo_zarqa", people=8, consumption_scale=1.2, initial_fill_frac=0.9,
                          tanks=TankGroup(1, 2000.0, 1350.0, 50.0),
                          supply=SupplySchedule(weekdays=[zarqa_supply.weekday()],
                                                start_hour=zarqa_supply.hour + zarqa_supply.minute / 60,
                                                duration_h=12.0, start_jitter_h=0.5, duration_jitter_frac=0.05,
                                                inflow_lpm=10.0, skip_prob=0.0),
                          tanker_enabled=False)),
    ]


def to_utc(local: pd.Series, tz: str) -> pd.Series:
    return local.dt.tz_localize(tz).dt.tz_convert("UTC")


def device_rows(sim_readings: pd.DataFrame, spec: dict, start_utc: pd.Timestamp, days: int, tz: str,
                seed: int) -> pd.DataFrame:
    """Simulator readings -> what the ESP32 would upload (UTC times + synthetic RSSI / battery).
    The simulator has no radio or battery model, so RSSI is a noisy daily wave around the house's
    level and the battery voltage falls linearly (the Zarqa device crosses 3400 mV)."""
    r = sim_readings[sim_readings["received_at"].notna() & sim_readings["distance_mm"].notna()].copy()
    out = pd.DataFrame({"ts": to_utc(r["timestamp"], tz), "received_at": to_utc(r["received_at"], tz),
                        "distance_mm": r["distance_mm"].astype(float)})
    rng = np.random.default_rng(seed)
    hours = (out["ts"] - start_utc).dt.total_seconds() / 3600
    out["rssi"] = np.clip(np.round(spec["rssi"] + 4 * np.sin(hours / 24 * 2 * np.pi)
                                   + rng.normal(0, 2.5, len(out))), -95, -35).astype(int)
    b0, b1 = spec["batt"]
    out["battery_mv"] = np.round(b0 + (b1 - b0) * hours / (days * 24) + rng.normal(0, 8, len(out))).astype(int)
    return out.reset_index(drop=True)


def delete_demo(db):
    u = db.execute(select(User).where(User.email == DEMO_EMAIL)).scalar_one_or_none()
    if u:
        db.delete(u)
        db.commit()


def seed(days: int = 30, run_jobs: bool = True, verbose: bool = True) -> dict:
    s = get_settings()
    tz = s.app_timezone
    now_utc = pd.Timestamp.now(tz="UTC").floor("5min")
    now_local = now_utc.tz_convert(tz).tz_localize(None)
    start_local = now_local - pd.Timedelta(days=days)
    start_utc = now_utc - pd.Timedelta(days=days)
    replay_dir = s.demo_replay_dir
    replay_dir.mkdir(parents=True, exist_ok=True)

    db = SessionLocal()
    delete_demo(db)
    user = User(email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD), name="حساب تجريبي", language="ar")
    db.add(user)
    db.commit()

    report = {"user": DEMO_EMAIL, "password": DEMO_PASSWORD, "houses": []}
    for i, spec in enumerate(demo_houses(now_local.to_pydatetime(), days)):
        t0 = time.time()
        hh: Household = spec["hh"]
        house = DbHousehold(owner_user_id=user.id, name=spec["name"], people_count=hh.people, city=spec["city"])
        db.add(house)
        db.flush()
        tg = hh.tanks
        group = DbTankGroup(household_id=house.id, name="الخزانات", n_tanks=tg.n_tanks,
                            capacity_l_each=tg.capacity_l_each, height_mm=tg.height_mm, sensor_gap_mm=tg.sensor_gap_mm)
        db.add(group)
        db.flush()
        token = new_device_token()
        dev = Device(tank_group_id=group.id, device_uid=spec["uid"], token_hash=hash_device_token(token),
                     link_type="wifi", firmware_version="sim-1.0")
        db.add(dev)
        db.commit()
        db.refresh(group)

        _, readings, events, _ = simulate_household(hh, start_local.to_pydatetime(), days + FUTURE_DAYS,
                                                    seed=100 + i, links=(LINK_PROFILES["wifi"],))
        rows = device_rows(readings["wifi"], spec, start_utc, days, tz, seed=200 + i)
        past = rows[(rows["received_at"] <= now_utc) & (rows["ts"] <= now_utc)]
        future = rows.drop(past.index)
        future.to_parquet(replay_dir / f"{spec['uid']}.parquet", index=False)

        accepted = dup = rej = 0
        recs = past.to_dict("records")
        for k in range(0, len(recs), BATCH):
            items = [{"ts": r["ts"].to_pydatetime(), "received_at": r["received_at"].to_pydatetime(),
                      "distance_mm": r["distance_mm"], "rssi": int(r["rssi"]), "battery_mv": int(r["battery_mv"])}
                     for r in recs[k:k + BATCH]]
            res = ingest_readings(db, dev, items)
            accepted, dup, rej = accepted + res.accepted, dup + res.duplicates, rej + res.rejected
        info = {"household": spec["name"], "device_uid": spec["uid"], "device_token": token, "readings": accepted,
                "duplicates": dup, "rejected": rej, "future_readings_for_live_replay": len(future),
                "faults": [f"{f.kind} {f.rate_lph:.0f} L/h" if f.kind == "leak" else f.kind for f in hh.faults],
                "group_id": group.id, "seconds": round(time.time() - t0, 1)}
        report["houses"].append(info)
        if verbose:
            print(f"  {spec['uid']}: {accepted} readings ({info['seconds']} s), faults: {info['faults']}")

    if run_jobs:
        from app.jobs.runner import replay_history
        t0 = time.time()
        groups = [h["group_id"] for h in report["houses"]]
        replay_history(db, groups, start_utc.to_pydatetime() + timedelta(days=3), now_utc.to_pydatetime(),
                       verbose=verbose)
        if verbose:
            print(f"  background jobs replayed over the history ({time.time() - t0:.0f} s)")
    db.close()
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--no-jobs", action="store_true", help="only insert readings, do not replay the jobs")
    a = p.parse_args(argv)
    print(f"seeding demo data ({a.days} days) into {get_settings().database_url.split('@')[-1]}")
    rep = seed(a.days, run_jobs=not a.no_jobs)
    print(f"\nDemo login: {rep['user']} / {rep['password']}")
    for h in rep["houses"]:
        print(f"  device {h['device_uid']}  token (shown once): {h['device_token']}")


if __name__ == "__main__":
    main()
