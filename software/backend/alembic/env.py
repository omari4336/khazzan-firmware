from __future__ import annotations

import sys
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine, pool

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import management_models
from app import models  # noqa: E402,F401  (registers the tables)
from app.config import get_settings  # noqa: E402
from app.db import Base  # noqa: E402

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    # tests pass the URL in the alembic Config; otherwise use the app settings
    return config.attributes.get("database_url") or get_settings().database_url


def run_migrations_offline():
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
