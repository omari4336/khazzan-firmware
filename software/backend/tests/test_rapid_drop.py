"""Synthetic API checks. No server, scheduler or persistent database."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.sqlite.base import SQLiteTypeCompiler
from sqlalchemy.orm import Session

from app.api.devices import ReadingsBatch, post_readings
from app.models import Alert, Device, Reading, TankGroup
from app.security import hash_device_token, new_device_token


class RapidDropTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with patch.object(SQLiteTypeCompiler, "visit_JSONB", lambda *a, **kw: "JSON", create=True):
            for table in (TankGroup, Device, Reading, Alert):
                table.__table__.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.token = new_device_token()
        self.db.add(TankGroup(id=1, household_id=1, height_mm=1000, sensor_gap_mm=100,
                              n_tanks=1, capacity_l_each=2000))
        for name in ("one", "two"):
            self.db.add(Device(device_uid=name, token_hash=hash_device_token(self.token), tank_group_id=1))
        self.db.commit()
        self.now = datetime.now(timezone.utc) - timedelta(seconds=2)

    def send(self, *pairs, uid="one"):
        body = ReadingsBatch(device_uid=uid, readings=[
            dict(ts=self.now - timedelta(minutes=age), distance_mm=1100-10*pct)
            for age, pct in pairs])
        return post_readings(body, self.token, self.db)

    def alerts(self):
        return list(self.db.scalars(select(Alert)))

    def test_drop_and_duplicate(self):
        self.send((20, 95))
        self.send((10, 57))
        self.assertFalse(self.alerts())  # one low reading is not enough
        self.send((0, 57))
        a, = self.alerts()
        self.assertEqual((a.type, a.severity, a.details["drop_points"]), ("rapid_drop","critical",38))
        self.assertEqual(self.send((0, 57)).duplicates, 1)
        self.assertEqual(len(self.alerts()), 1)

    def test_exact_threshold_unsorted(self):
        self.send((0, 50), (15, 70), (7, 50))
        self.assertEqual(len(self.alerts()), 1)

    def test_no_cross_device(self):
        self.send((10, 95))
        self.send((0, 10), uid="two")
        self.assertFalse(self.alerts())

    def test_gap_and_small_step(self):
        self.send((21, 95), (5, 40), (0, 21))
        self.assertFalse(self.alerts())

    def test_heartbeat_and_rejected(self):
        self.send((10, 95))
        self.send()
        self.assertEqual(self.send((0, -10)).rejected, 1)
        self.assertFalse(self.alerts())

    def test_no_old_replay(self):
        self.send((120, 95), (110, 20), (100, 20))  # confirmed, but SD backlog
        self.assertFalse(self.alerts())

    def test_no_repeat_until_resolved(self):
        self.send((14,95), (10,65))
        self.send((5,40))
        a, = self.alerts()
        a.resolved_at = self.now
        self.db.commit()
        self.send((0,10))
        self.assertEqual(len(self.alerts()), 2)

    def test_atomic_failure(self):
        self.send((10, 95))
        with patch("app.api.devices.check_rapid_drop", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.send((0, 57))
        self.db.rollback()
        self.assertEqual(len(list(self.db.scalars(select(Reading)))), 1)
        self.assertFalse(self.alerts())

    def test_previous_point_delivered_after_latest(self):
        self.send((0, 57))
        self.send((5, 57))
        self.send((10, 95))
        a, = self.alerts()
        self.assertEqual(a.details["drop_points"], 38)

    def test_single_spike_then_recovery(self):
        self.send((20, 80))
        self.send((10, 50))
        self.send((0, 80))
        self.assertFalse(self.alerts())

    def test_two_consecutive_low_readings(self):
        self.send((20, 80))
        self.send((10, 50))
        self.assertFalse(self.alerts())
        self.send((0, 50))
        a, = self.alerts()
        self.assertEqual(a.details["drop_points"], 30)
