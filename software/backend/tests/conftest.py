"""Test setup: a real PostgreSQL database, rebuilt from the Alembic migrations once per run.

Set TEST_DATABASE_URL (default: postgresql+psycopg://postgres@localhost:5544/khazzan_test).
The database is wiped: never point it at real data.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5544/khazzan_test")
os.environ["DATABASE_URL"] = TEST_URL
os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault("LIVE_REPLAY_ENABLED", "false")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("EMBEDDING_PROVIDER", "hashing")
os.environ.setdefault("JWT_SECRET", "disposable-test-only-secret-not-for-runtime-32chars")

from app import db as app_db  # noqa: E402
from app.config import get_settings  # noqa: E402

get_settings.cache_clear()


def run_migrations(url: str):
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
def engine():
    from sqlalchemy.engine import make_url
    target=make_url(TEST_URL)
    if os.environ.get("KHAZZAN_ALLOW_DESTRUCTIVE_TEST_DB")!="EXPLICIT_DISPOSABLE_ONLY" or not (target.database or "").startswith("khazzan_disposable_") or target.host not in {"127.0.0.1","localhost"}:
        raise RuntimeError("Destructive legacy suite requires explicit disposable test database approval")
    eng = create_engine(TEST_URL, future=True)
    with eng.begin() as c:                       # fresh database: drop everything first
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    run_migrations(TEST_URL)
    app_db.reset_engine(TEST_URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    with engine.begin() as c:
        tables = [r[0] for r in c.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"))]
        c.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    s = app_db.SessionLocal()
    yield s
    s.close()


@pytest.fixture()
def client(db):
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app()) as c:
        yield c


# ----------------------------------------------------------------------------- factories

@pytest.fixture()
def factory(db):
    from app import models
    from app.security import hash_device_token, hash_password, new_device_token

    class F:
        def user(self, email="a@example.com", password="secret123", name="Ahmad", language="ar"):
            u = models.User(email=email, password_hash=hash_password(password), name=name, language=language)
            db.add(u); db.commit()
            return u

        def household(self, user, name="Home", people=5):
            h = models.Household(owner_user_id=user.id, name=name, people_count=people, city="Amman")
            db.add(h); db.commit()
            return h

        def group(self, household, n_tanks=2, cap=2000.0, height=1300.0, gap=60.0):
            g = models.TankGroup(household_id=household.id, n_tanks=n_tanks, capacity_l_each=cap,
                                 height_mm=height, sensor_gap_mm=gap)
            db.add(g); db.commit(); db.refresh(g)
            return g

        def device(self, group, uid="KHZ-0001"):
            tok = new_device_token()
            d = models.Device(tank_group_id=group.id, device_uid=uid, token_hash=hash_device_token(tok))
            db.add(d); db.commit(); db.refresh(d)
            return d, tok

        def setup(self, email="a@example.com", uid="KHZ-0001", **group_kw):
            u = self.user(email=email)
            h = self.household(u)
            g = self.group(h, **group_kw)
            d, tok = self.device(g, uid)
            return u, h, g, d, tok

    return F()
