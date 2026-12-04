from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text

from app.models import Device, Reading

URL = "/api/v1/devices/readings"


def batch(uid, n=3, start=None, step_min=5, dist=500.0):
    start = start or datetime.now(timezone.utc) - timedelta(hours=1)
    return {"device_uid": uid, "readings": [
        {"ts": (start + timedelta(minutes=step_min * i)).isoformat(), "distance_mm": dist, "rssi": -60,
         "battery_mv": 4000} for i in range(n)]}


def test_accepts_and_converts(client, factory, db):
    _, _, g, d, tok = factory.setup(n_tanks=4, cap=2000, height=1300, gap=60)
    r = client.post(URL, json=batch(d.device_uid, 3, dist=710), headers={"X-Device-Token": tok})
    assert r.status_code == 200, r.text
    assert r.json()["accepted"] == 3 and r.json()["duplicates"] == 0
    row = db.execute(select(Reading).limit(1)).scalar_one()
    assert row.level_mm == pytest.approx(650)                       # 60 + 1300 - 710
    assert row.volume_l == pytest.approx(650 * 8000 / 1300)
    db.expire_all()
    dev = db.get(Device, d.id)
    assert dev.last_seen_at is not None and dev.last_rssi == -60 and dev.last_battery_mv == 4000


def test_duplicates_are_ignored(client, factory, db):
    *_, d, tok = factory.setup()
    body = batch(d.device_uid, 10)
    h = {"X-Device-Token": tok}
    assert client.post(URL, json=body, headers=h).json() == {"accepted": 10, "duplicates": 0, "rejected": 0,
                                                             "errors": []}
    # the device re-sends the same batch plus 2 new readings (e.g. after a lost HTTP response)
    body2 = batch(d.device_uid, 12, start=datetime.fromisoformat(body["readings"][0]["ts"]))
    r = client.post(URL, json=body2, headers=h).json()
    assert r["accepted"] == 2 and r["duplicates"] == 10
    assert db.execute(select(func.count()).select_from(Reading)).scalar() == 12


def test_duplicate_inside_one_batch(client, factory):
    *_, d, tok = factory.setup()
    body = batch(d.device_uid, 2)
    body["readings"].append(dict(body["readings"][0]))
    r = client.post(URL, json=body, headers={"X-Device-Token": tok}).json()
    assert r["accepted"] == 2 and r["duplicates"] == 1


@pytest.mark.parametrize("headers", [{}, {"X-Device-Token": "wrong"}])
def test_bad_token_401(client, factory, headers):
    *_, d, tok = factory.setup()
    r = client.post(URL, json=batch(d.device_uid), headers=headers)
    assert r.status_code == 401


def test_unknown_device_401(client, factory):
    *_, d, tok = factory.setup()
    r = client.post(URL, json=batch("NOPE-999"), headers={"X-Device-Token": tok})
    assert r.status_code == 401


def test_token_of_other_device_401(client, factory):
    u, h, g, d1, tok1 = factory.setup()
    d2, tok2 = factory.device(g, "KHZ-0002")
    r = client.post(URL, json=batch(d1.device_uid), headers={"X-Device-Token": tok2})
    assert r.status_code == 401


def test_batch_of_500(client, factory, db):
    *_, d, tok = factory.setup()
    start = datetime.now(timezone.utc) - timedelta(days=3)
    r = client.post(URL, json=batch(d.device_uid, 500, start=start), headers={"X-Device-Token": tok})
    assert r.status_code == 200
    assert r.json()["accepted"] == 500
    assert db.execute(select(func.count()).select_from(Reading)).scalar() == 500


def test_batch_over_500_rejected(client, factory):
    *_, d, tok = factory.setup()
    start = datetime.now(timezone.utc) - timedelta(days=3)
    r = client.post(URL, json=batch(d.device_uid, 501, start=start), headers={"X-Device-Token": tok})
    assert r.status_code == 422


def test_invalid_readings_are_rejected(client, factory, db):
    *_, d, tok = factory.setup()
    now = datetime.now(timezone.utc)
    body = {"device_uid": d.device_uid, "readings": [
        {"ts": (now - timedelta(minutes=5)).isoformat(), "distance_mm": 500},         # ok
        {"ts": (now - timedelta(minutes=10)).isoformat(), "distance_mm": -1},         # below 0
        {"ts": (now - timedelta(minutes=15)).isoformat(), "distance_mm": 5001},       # above 5000
        {"ts": (now + timedelta(minutes=30)).isoformat(), "distance_mm": 500},        # future
        {"ts": (now + timedelta(minutes=5)).isoformat(), "distance_mm": 500},         # small clock skew: ok
        {"ts": (now - timedelta(minutes=20)).isoformat(), "distance_mm": None},       # no echo
    ]}
    r = client.post(URL, json=body, headers={"X-Device-Token": tok}).json()
    assert r["accepted"] == 2 and r["rejected"] == 4
    assert {e["index"] for e in r["errors"]} == {1, 2, 3, 5}


def test_naive_timestamps_are_utc(client, factory, db):
    *_, d, tok = factory.setup()
    ts = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0, tzinfo=None)
    body = {"device_uid": d.device_uid, "readings": [{"ts": ts.isoformat(), "distance_mm": 400}]}
    assert client.post(URL, json=body, headers={"X-Device-Token": tok}).json()["accepted"] == 1
    got = db.execute(select(Reading.ts)).scalar_one()
    assert got == ts.replace(tzinfo=timezone.utc)


def test_schema_has_expected_tables_and_index(db):
    tables = {r[0] for r in db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))}
    assert {"users", "households", "tank_groups", "devices", "readings", "supply_events", "predictions",
            "alerts", "chat_messages"} <= tables
    idx = db.execute(text("SELECT indexdef FROM pg_indexes WHERE indexname='ix_readings_device_ts_desc'")).scalar()
    assert "ts DESC" in idx
