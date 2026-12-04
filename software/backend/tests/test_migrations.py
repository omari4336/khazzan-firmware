"""The ORM models and the Alembic migrations must describe the same schema."""
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app import models  # noqa: F401
from app.db import Base

# objects that live only in migrations (e.g. pgvector tables managed with raw SQL)
IGNORED_TABLES = {"knowledge_chunks", "alembic_version"}
# alembic cannot compare "ts DESC" index expressions; test_device_api checks this index directly
IGNORED_INDEXES = {"ix_readings_device_ts_desc"}


def _include(obj, name, type_, reflected, compare_to):
    if type_ == "table" and name in IGNORED_TABLES:
        return False
    if type_ == "index" and (name in IGNORED_INDEXES or getattr(getattr(obj, "table", None), "name", "")
                             in IGNORED_TABLES):
        return False
    return True


def test_models_match_migrations(engine):
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"include_object": _include, "compare_type": True})
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == [], diff
