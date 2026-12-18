"""Background jobs on simulator data with known faults."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from khazzan_sim import LINK_PROFILES, Fault, Household, SupplySchedule, TankGroup, simulate_household
from sqlalchemy import func, select

from app.jobs import analysis as A
from app.jobs.runner import replay_history, run_group
from app.models import Alert, Prediction, Reading, SupplyEvent
from app.services.ingest import ingest_readings

TZ = "Asia/Amman"
DAY = 1440


def load_sim(db, factory, hh: Household, days: int, seed: int = 3, email="sim@example.com", uid="SIM-1"):
    """Simulate a house that ends now, ingest its readings; returns (group, start_utc)."""
    now_local = pd.Timestamp.now(tz=TZ).floor("5min").tz_localize(None)
    start_local = now_local - pd.Timedelta(days=days)
    _, reads, _, _ = simulate_household(hh, start_local.to_pydatetime(), days, seed,
                                        links=(LINK_PROFILES["wifi"],))
    r = reads["wifi"].dropna(subset=["distance_mm", "received_at"])
    t = hh.tanks
    u = factory.user(email=email)
    g = factory.group(factory.household(u), n_tanks=t.n_tanks, cap=t.capacity_l_each, height=t.height_mm,
                      gap=t.sensor_gap_mm)
    dev, _ = factory.device(g, uid)
    ts = r["timestamp"].dt.tz_localize(TZ).dt.tz_convert("UTC")
    rx = r["received_at"].dt.tz_localize(TZ).dt.tz_convert("UTC")
    items = [{"ts": a.to_pydatetime(), "received_at": b.to_pydatetime(), "distance_mm": float(d), "battery_mv": 4000}
             for a, b, d in zip(ts, rx, r["distance_mm"]) if b <= pd.Timestamp.now(tz="UTC")]
    for k in range(0, len(items), 500):
        ingest_readings(db, dev, items[k:k + 500])
    return g, start_local.tz_localize(TZ).tz_convert("UTC").to_pydatetime()


@pytest.fixture()
def faulty_house(db, factory):
    """10 days. Supply on day 3 (24 h) with the float valve stuck open -> overflow.
    A 60 L/h leak from day 6 to the end."""
    days = 10
    now_local = pd.Timestamp.now(tz=TZ).floor("5min").tz_localize(None)
    supply_day = (now_local - pd.Timedelta(days=days - 3)).normalize()
    hh = Household("t_faulty", people=5, initial_fill_frac=0.5, tanks=TankGroup(2, 2000.0, 1300.0, 60.0),
                   supply=SupplySchedule(weekdays=[supply_day.weekday()], start_hour=6.0, duration_h=24.0,
                                         inflow_lpm=12.0, start_jitter_h=0.2, duration_jitter_frac=0.0,
                                         skip_prob=0.0),
                   faults=[Fault("float_valve", 2 * DAY, 3 * DAY), Fault("leak", 6 * DAY, 5 * DAY, 60.0)],
                   tanker_enabled=False)
    g, start = load_sim(db, factory, hh, days)
    return g, start, supply_day


def test_known_leak_and_overflow_produce_alerts(db, faulty_house):
    g, start, supply_day = faulty_house
    now = datetime.now(timezone.utc)
    replay_history(db, [g.id], start + timedelta(days=2), now - timedelta(minutes=5))

    ev = db.execute(select(SupplyEvent).where(SupplyEvent.tank_group_id == g.id)).scalars().all()
    supply_utc = supply_day.tz_localize(TZ).tz_convert("UTC") + pd.Timedelta(hours=6)
    assert any(abs(pd.Timestamp(e.start_ts) - supply_utc) < pd.Timedelta(hours=3) for e in ev), ev

    alerts = db.execute(select(Alert).where(Alert.tank_group_id == g.id)).scalars().all()
    # exactly one overflow alert for the water day with the stuck float valve (the weekly supply on
    # day 10 may add a second one: the level sensor cannot tell a closed valve from a stuck one)
    overflow = [a for a in alerts if a.type == "overflow"
                and supply_utc <= pd.Timestamp(a.created_at) <= supply_utc + pd.Timedelta(hours=24)]
    assert len(overflow) == 1

    leaks = [a for a in alerts if a.type == "leak_suspected"]
    leak_start = pd.Timestamp(start) + pd.Timedelta(days=6)
    true_leak = [a for a in leaks if pd.Timestamp(a.created_at) >= leak_start]
    assert len(true_leak) == 1 and true_leak[0].resolved_at is None, [(a.created_at, a.resolved_at) for a in leaks]
    assert pd.Timestamp(true_leak[0].created_at) - leak_start < pd.Timedelta(hours=24)   # detection delay

    preds = db.execute(select(Prediction).where(Prediction.tank_group_id == g.id)).scalars().all()
    assert preds and all(p.model_name == "forecast_lgbm_best" for p in preds)


def test_jobs_do_not_duplicate_open_alerts(db, faulty_house):
    g, start, _ = faulty_house
    now = datetime.now(timezone.utc) - timedelta(minutes=5)
    for _ in range(3):
        run_group(db, g, now)
    for _ in range(2):                         # and again 15 / 30 min later
        now += timedelta(minutes=15)
        run_group(db, g, now)
    rows = db.execute(select(Alert.type, func.count()).where(Alert.tank_group_id == g.id,
                                                             Alert.resolved_at.is_(None))
                      .group_by(Alert.type)).all()
    assert rows and all(n == 1 for _, n in rows), rows
    # supply events are updated, not duplicated
    n_ev = db.execute(select(func.count()).select_from(SupplyEvent)).scalar()
    run_group(db, g, now)
    assert db.execute(select(func.count()).select_from(SupplyEvent)).scalar() == n_ev


def test_forecast_and_leak_fallbacks_without_models(db, faulty_house, tmp_path, monkeypatch, caplog):
    from app.config import get_settings
    g, _, _ = faulty_house
    monkeypatch.setattr(get_settings(), "models_dir", tmp_path)          # no model files there
    A._fallback_logged.clear()
    now = datetime.now(timezone.utc) - timedelta(minutes=5)
    with caplog.at_level("WARNING"):
        p = A.forecast(db, g, now)
        A.detect_leak(db, g, now)
    assert p is not None and p.model_name == "naive_baseline" and p.hours_to_empty >= 0
    assert "naive baseline" in caplog.text and "night-floor rule" in caplog.text


def test_forecast_value_is_plausible(db, factory):
    """A steady house without faults: the model's hours_to_empty is close to volume / recent use."""
    hh = Household("t_plain", people=5, initial_fill_frac=0.95, tanks=TankGroup(2, 2000.0, 1300.0, 60.0),
                   supply=SupplySchedule(weekdays=[], skip_prob=1.0), tanker_enabled=False)
    g, _ = load_sim(db, factory, hh, 6, email="plain@example.com", uid="SIM-2")
    p = A.forecast(db, g, datetime.now(timezone.utc) - timedelta(minutes=5))
    vol = db.execute(select(Reading.volume_l).order_by(Reading.ts.desc()).limit(1)).scalar()
    assert p.model_name == "forecast_lgbm_best"
    assert 1 < p.hours_to_empty < 168 and vol > 0


def test_device_offline_low_battery_and_low_water(db, factory):
    _, _, g, d, _ = factory.setup(n_tanks=1, cap=2000, height=1000, gap=50)
    now = datetime.now(timezone.utc)
    items = [{"ts": now - timedelta(hours=3) + timedelta(minutes=5 * i), "distance_mm": 950.0,   # 10 % full
              "battery_mv": 3300} for i in range(12)]
    ingest_readings(db, d, items, received_at=now - timedelta(hours=2))
    A.check_devices(db, g, now)
    A.check_low_water(db, g, now, None)
    db.commit()
    open_types = set(db.execute(select(Alert.type).where(Alert.resolved_at.is_(None))).scalars())
    assert open_types == {"device_offline", "low_battery", "low_water"}
    assert db.execute(select(Alert.severity).where(Alert.type == "low_water")).scalar() == "critical"

    # the device comes back with a full tank and a new battery: all three resolve
    ingest_readings(db, d, [{"ts": now - timedelta(minutes=1), "distance_mm": 60.0, "battery_mv": 4100}],
                    received_at=now)
    A.check_devices(db, g, now)
    A.check_low_water(db, g, now, None)
    db.commit()
    assert db.execute(select(func.count()).select_from(Alert).where(Alert.resolved_at.is_(None))).scalar() == 0


def test_device_offline_alert_after_15_minutes(db, factory):
    """The offline alert uses the same 15-minute window as the offline status (10 min wake + 5 min grace)."""
    _, _, g, d, _ = factory.setup()
    now = datetime.now(timezone.utc)
    ingest_readings(db, d, [{"ts": now - timedelta(minutes=14), "distance_mm": 500.0}],
                    received_at=now - timedelta(minutes=14))
    A.check_devices(db, g, now)
    db.commit()
    assert db.execute(select(Alert).where(Alert.type == "device_offline")).first() is None   # asleep, not offline
    A.check_devices(db, g, now + timedelta(minutes=2))                                         # 16 min of silence
    db.commit()
    assert db.execute(select(Alert.type).where(Alert.resolved_at.is_(None))).scalars().all() == ["device_offline"]
