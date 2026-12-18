"""Allow a distinct rapid level drop alert without relabeling existing alerts."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = depends_on = None

BASE = "'low_water','leak_suspected','overflow','device_offline','low_battery'"


def replace_constraint(types: str):
    op.drop_constraint("ck_alerts_type", "alerts", type_="check")
    op.create_check_constraint("ck_alerts_type", "alerts", f"type IN ({types})")


def upgrade():
    replace_constraint(BASE + ",'rapid_drop'")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM alerts WHERE type='rapid_drop')")):
        raise RuntimeError("Preserve rapid_drop records; manual rollback review required.")
    replace_constraint(BASE)
