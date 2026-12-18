from datetime import datetime, timedelta, timezone

import pytest

from app.models import Alert, Device, Reading


def register(client, email="u1@example.com", password="password1", name="User"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "name": name})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def make_setup(client, h):
    hh = client.post("/api/v1/households", json={"name": "Home", "people_count": 5, "city": "Amman"},
                     headers=h).json()
    g = client.post(f"/api/v1/households/{hh['id']}/tank-groups",
                    json={"n_tanks": 2, "capacity_l_each": 2000, "height_mm": 1300, "sensor_gap_mm": 60},
                    headers=h).json()
    return hh, g


# ----------------------------------------------------------------------------- auth

def test_register_login_me(client):
    h = register(client)
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me["email"] == "u1@example.com" and me["language"] == "ar"
    r = client.post("/api/v1/auth/login", json={"email": "U1@example.com", "password": "password1"})
    assert r.status_code == 200 and r.json()["access_token"]


def test_wrong_password_and_duplicate_email(client):
    register(client)
    assert client.post("/api/v1/auth/login", json={"email": "u1@example.com", "password": "nope"}).status_code == 401
    r = client.post("/api/v1/auth/register", json={"email": "u1@example.com", "password": "password1", "name": "x"})
    assert r.status_code == 409


def test_requires_token(client):
    assert client.get("/api/v1/households").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_change_language(client):
    h = register(client)
    assert client.patch("/api/v1/auth/me", json={"language": "en"}, headers=h).json()["language"] == "en"


# ----------------------------------------------------------------------------- setup

def test_setup_flow_and_token_shown_once(client, db):
    h = register(client)
    hh, g = make_setup(client, h)
    assert g["total_capacity_l"] == 4000 and g["litres_per_mm"] == pytest.approx(4000 / 1300)
    r = client.post(f"/api/v1/tank-groups/{g['id']}/devices", json={"device_uid": "KHZ-A1"}, headers=h)
    assert r.status_code == 201
    token = r.json()["device_token"]
    assert len(token) > 30
    # only the hash is stored, and listing never shows the token
    assert db.get(Device, r.json()["id"]).token_hash != token
    listed = client.get(f"/api/v1/tank-groups/{g['id']}/devices", headers=h).json()
    assert "device_token" not in listed[0]
    # the token works for the device API
    body = {"device_uid": "KHZ-A1", "readings": [
        {"ts": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), "distance_mm": 700}]}
    assert client.post("/api/v1/devices/readings", json=body, headers={"X-Device-Token": token}).status_code == 200
    # duplicate uid
    assert client.post(f"/api/v1/tank-groups/{g['id']}/devices", json={"device_uid": "KHZ-A1"},
                       headers=h).status_code == 409


def test_rotate_token(client):
    h = register(client)
    _, g = make_setup(client, h)
    d = client.post(f"/api/v1/tank-groups/{g['id']}/devices", json={"device_uid": "KHZ-A2"}, headers=h).json()
    new = client.post(f"/api/v1/devices/{d['id']}/token", headers=h).json()["device_token"]
    body = {"device_uid": "KHZ-A2", "readings": []}
    assert client.post("/api/v1/devices/readings", json=body, headers={"X-Device-Token": d["device_token"]}
                       ).status_code == 401
    assert client.post("/api/v1/devices/readings", json=body, headers={"X-Device-Token": new}).status_code == 200


# ----------------------------------------------------------------------------- permissions

def test_user_cannot_see_other_users_data(client, db):
    h1 = register(client, "one@example.com")
    h2 = register(client, "two@example.com")
    hh, g = make_setup(client, h1)
    d = client.post(f"/api/v1/tank-groups/{g['id']}/devices", json={"device_uid": "KHZ-P1"}, headers=h1).json()
    db.add(Alert(tank_group_id=g["id"], type="low_water", severity="warning", message_ar="x", message_en="x"))
    db.commit()
    alert_id = client.get("/api/v1/alerts", headers=h1).json()[0]["id"]

    assert client.get("/api/v1/households", headers=h2).json() == []
    assert client.get("/api/v1/tank-groups", headers=h2).json() == []
    assert client.get("/api/v1/alerts", headers=h2).json() == []
    for method, url in [
        ("get", f"/api/v1/households/{hh['id']}"),
        ("patch", f"/api/v1/households/{hh['id']}"),
        ("delete", f"/api/v1/households/{hh['id']}"),
        ("get", f"/api/v1/households/{hh['id']}/tank-groups"),
        ("get", f"/api/v1/tank-groups/{g['id']}"),
        ("get", f"/api/v1/tank-groups/{g['id']}/status"),
        ("get", f"/api/v1/tank-groups/{g['id']}/readings"),
        ("get", f"/api/v1/tank-groups/{g['id']}/devices"),
        ("get", f"/api/v1/tank-groups/{g['id']}/predictions"),
        ("get", f"/api/v1/tank-groups/{g['id']}/supply-events"),
        ("get", f"/api/v1/alerts?tank_group_id={g['id']}"),
        ("post", f"/api/v1/alerts/{alert_id}/resolve"),
        ("post", f"/api/v1/devices/{d['id']}/token"),
        ("delete", f"/api/v1/devices/{d['id']}"),
    ]:
        kw = {"json": {}} if method in ("patch", "post") else {}
        r = getattr(client, method)(url, headers=h2, **kw)
        assert r.status_code == 404, (method, url, r.status_code)
    r = client.post(f"/api/v1/households/{hh['id']}/tank-groups", headers=h2,
                    json={"n_tanks": 1, "capacity_l_each": 1000, "height_mm": 1000, "sensor_gap_mm": 50})
    assert r.status_code == 404
    # nothing was changed for user 1
    assert client.get(f"/api/v1/tank-groups/{g['id']}/devices", headers=h1).json()[0]["device_uid"] == "KHZ-P1"
    assert client.get("/api/v1/alerts?status=open", headers=h1).json()[0]["resolved_at"] is None


# ----------------------------------------------------------------------------- readings history / status

def _fill(db, device_id, start, n, step_min=5, level=650.0, lpm=4000 / 1300):
    for i in range(n):
        db.add(Reading(device_id=device_id, ts=start + timedelta(minutes=step_min * i), distance_mm=710,
                       level_mm=level, volume_l=level * lpm, received_at=start + timedelta(minutes=step_min * i)))
    db.commit()


def test_readings_downsampling(client, db):
    h = register(client)
    _, g = make_setup(client, h)
    d = client.post(f"/api/v1/tank-groups/{g['id']}/devices", json={"device_uid": "KHZ-R1"}, headers=h).json()
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    _fill(db, d["id"], now - timedelta(days=3), 3 * 288)
    r24 = client.get(f"/api/v1/tank-groups/{g['id']}/readings?range=24h", headers=h).json()
    assert r24["resolution"] == "raw" and 280 <= len(r24["points"]) <= 289
    r7 = client.get(f"/api/v1/tank-groups/{g['id']}/readings?range=7d", headers=h).json()
    assert r7["resolution"] == "hourly" and 72 <= len(r7["points"]) <= 74
    assert r7["points"][0]["fill_pct"] == pytest.approx(50.0)


def test_status_and_resolve(client, db):
    h = register(client)
    _, g = make_setup(client, h)
    d = client.post(f"/api/v1/tank-groups/{g['id']}/devices", json={"device_uid": "KHZ-S1"}, headers=h).json()
    st = client.get(f"/api/v1/tank-groups/{g['id']}/status", headers=h).json()
    assert st["latest"] is None and st["devices"][0]["online"] is False
    body = {"device_uid": "KHZ-S1", "readings": [
        {"ts": (datetime.now(timezone.utc) - timedelta(minutes=m)).isoformat(), "distance_mm": 710,
         "battery_mv": 3900, "rssi": -61} for m in (10, 5)]}
    client.post("/api/v1/devices/readings", json=body, headers={"X-Device-Token": d["device_token"]})
    db.add(Alert(tank_group_id=g["id"], type="overflow", severity="warning", message_ar="x", message_en="y"))
    db.commit()
    st = client.get(f"/api/v1/tank-groups/{g['id']}/status", headers=h).json()
    assert st["latest"]["fill_pct"] == pytest.approx(50.0)
    assert st["devices"][0]["online"] is True and st["devices"][0]["last_battery_mv"] == 3900
    assert len(st["open_alerts"]) == 1
    aid = st["open_alerts"][0]["id"]
    assert client.post(f"/api/v1/alerts/{aid}/resolve", headers=h).json()["resolved_at"] is not None
    assert client.get("/api/v1/alerts?status=open", headers=h).json() == []
    assert len(client.get("/api/v1/alerts?status=resolved", headers=h).json()) == 1


def test_openapi_docs(client):
    assert client.get("/docs").status_code == 200
    spec = client.get("/openapi.json").json()
    assert "/api/v1/devices/readings" in spec["paths"] and "/api/v1/auth/login" in spec["paths"]


def test_research_endpoints(client, db):
    h = register(client)
    _, g = make_setup(client, h)
    d = client.post(f"/api/v1/tank-groups/{g['id']}/devices", json={"device_uid": "KHZ-X1"}, headers=h).json()
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    # 2 h of 5-min readings with a 30-min hole, the last 3 uploaded 20 min late
    rows = []
    for i in range(24):
        if 10 <= i < 16:
            continue
        ts = now - timedelta(hours=2) + timedelta(minutes=5 * i)
        rx = ts + (timedelta(minutes=20) if i >= 21 else timedelta(seconds=30))
        rows.append(Reading(device_id=d["id"], ts=ts, received_at=rx, distance_mm=500, level_mm=800, volume_l=2400))
    db.add_all(rows)
    db.commit()
    st = client.get("/api/v1/research/devices", headers=h).json()[0]
    assert st["reading_count"] == 18 and st["interval_s"] == 300 and st["gaps"] == 1
    assert st["outages"] == 1 and st["late_readings"] == 3 and st["delivery_rate"] == pytest.approx(18 / 24, abs=0.01)
    m = client.get("/api/v1/research/model-metrics", headers=h).json()
    assert "forecast_metrics" in m["available"]


def test_device_status_three_states(client, db, factory):
    """online (just sent) / sleeping (within 10 min wake + 5 min grace) / offline (later, or never seen)."""
    u, _, g, dev, _ = factory.setup(email="sleep@example.com")
    r = client.post("/api/v1/auth/login", json={"email": "sleep@example.com", "password": "secret123"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def check(minutes_ago, want):
        dev.last_seen_at = None if minutes_ago is None else datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        db.commit()
        for row in (client.get(f"/api/v1/tank-groups/{g.id}/status", headers=h).json()["devices"][0],
                    client.get(f"/api/v1/tank-groups/{g.id}/devices", headers=h).json()[0]):
            assert row["status"] == want, (minutes_ago, row)
            assert row["online"] is (want != "offline")
            assert (row["expected_by"] is None) is (minutes_ago is None)

    check(None, "offline")
    check(1, "online")
    check(3, "sleeping")
    check(14, "sleeping")
    check(16, "offline")
