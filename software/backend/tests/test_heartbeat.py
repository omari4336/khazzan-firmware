"""Offline heartbeat regression. Uses only an ephemeral SQLite database."""
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.devices import ReadingsBatch, post_readings
from app.models import Device
from app.security import hash_device_token, new_device_token


class HeartbeatTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Device.__table__.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.token = new_device_token()
        for uid in ("one", "two"):
            self.db.add(Device(device_uid=uid, tank_group_id=1,
                               token_hash=hash_device_token(self.token), last_rssi=-65))
        self.db.commit()
        self.batch = ReadingsBatch(device_uid="one", readings=[])

    def devices(self):
        self.db.expire_all()
        return self.db.scalars(select(Device).order_by(Device.id)).all()

    @patch("app.api.devices.ingest_readings")
    def test_contact_only(self, ingest):
        result = post_readings(self.batch, self.token, self.db)
        self.assertEqual(result.model_dump(), dict(accepted=0, duplicates=0, rejected=0, errors=[]))
        ingest.assert_not_called()
        one, two = self.devices()
        self.assertIsNotNone(one.last_seen_at)
        self.assertIsNone(two.last_seen_at)
        self.assertEqual(one.last_rssi, -65)
        self.assertIsNone(one.last_battery_mv)

    def test_unauthorized(self):
        for token in (None, new_device_token()):
            with self.assertRaises(HTTPException) as exc:
                post_readings(self.batch, token, self.db)
            self.assertEqual(exc.exception.status_code, 401)
        self.assertTrue(all(d.last_seen_at is None for d in self.devices()))

    def test_never_move_backwards(self):
        self.devices()[0].last_seen_at = datetime(2099, 1, 1, tzinfo=timezone.utc)
        self.db.commit()
        post_readings(self.batch, self.token, self.db)
        self.assertEqual(self.devices()[0].last_seen_at.year, 2099)
