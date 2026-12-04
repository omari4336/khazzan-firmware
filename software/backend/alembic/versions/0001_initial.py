"""initial schema: users, households, tank groups, devices, readings, supply events, predictions, alerts, chat

Revision ID: 0001
Revises:
Create Date: 2026-11-11
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("language", sa.String(2), nullable=False, server_default="ar"),
        sa.Column("created_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("language IN ('ar','en')", name="ck_users_language"),
    )
    op.create_table(
        "households",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("owner_user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("people_count", sa.Integer, nullable=False, server_default="4"),
        sa.Column("city", sa.String(120)),
    )
    op.create_index("ix_households_owner_user_id", "households", ["owner_user_id"])
    op.create_table(
        "tank_groups",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("household_id", sa.Integer, sa.ForeignKey("households.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False, server_default="Main tanks"),
        sa.Column("n_tanks", sa.Integer, nullable=False),
        sa.Column("capacity_l_each", sa.Float, nullable=False),
        sa.Column("height_mm", sa.Float, nullable=False),
        sa.Column("sensor_gap_mm", sa.Float, nullable=False),
        sa.Column("total_capacity_l", sa.Float, sa.Computed("n_tanks * capacity_l_each", persisted=True)),
        sa.Column("litres_per_mm", sa.Float,
                  sa.Computed("(n_tanks * capacity_l_each) / height_mm", persisted=True)),
        sa.CheckConstraint("n_tanks >= 1", name="ck_tank_groups_n_tanks"),
        sa.CheckConstraint("capacity_l_each > 0", name="ck_tank_groups_capacity"),
        sa.CheckConstraint("height_mm > 0", name="ck_tank_groups_height"),
        sa.CheckConstraint("sensor_gap_mm >= 0", name="ck_tank_groups_gap"),
    )
    op.create_index("ix_tank_groups_household_id", "tank_groups", ["household_id"])
    op.create_table(
        "devices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tank_group_id", sa.Integer, sa.ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device_uid", sa.String(64), nullable=False, unique=True),
        sa.Column("token_hash", sa.String(128), nullable=False),
        sa.Column("link_type", sa.String(8), nullable=False, server_default="wifi"),
        sa.Column("firmware_version", sa.String(32)),
        sa.Column("last_seen_at", TZ),
        sa.Column("last_rssi", sa.SmallInteger),
        sa.Column("last_battery_mv", sa.Integer),
        sa.CheckConstraint("link_type IN ('wifi','lte')", name="ck_devices_link_type"),
    )
    op.create_index("ix_devices_tank_group_id", "devices", ["tank_group_id"])
    op.create_table(
        "readings",
        sa.Column("device_id", sa.Integer, sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ts", TZ, nullable=False),
        sa.Column("received_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.Column("distance_mm", sa.Float, nullable=False),
        sa.Column("level_mm", sa.Float, nullable=False),
        sa.Column("volume_l", sa.Float, nullable=False),
        sa.Column("rssi", sa.SmallInteger),
        sa.Column("battery_mv", sa.Integer),
        sa.PrimaryKeyConstraint("device_id", "ts", name="pk_readings"),
    )
    op.create_index("ix_readings_device_ts_desc", "readings", ["device_id", sa.text("ts DESC")])
    op.create_table(
        "supply_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tank_group_id", sa.Integer, sa.ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("start_ts", TZ, nullable=False),
        sa.Column("end_ts", TZ),
        sa.Column("source", sa.String(10), nullable=False, server_default="detected"),
        sa.CheckConstraint("source IN ('detected','manual')", name="ck_supply_events_source"),
    )
    op.create_index("ix_supply_events_tank_group_id", "supply_events", ["tank_group_id"])
    op.create_table(
        "predictions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tank_group_id", sa.Integer, sa.ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.Column("hours_to_empty", sa.Float),
        sa.Column("runs_out_before_supply", sa.Boolean),
        sa.Column("model_name", sa.String(64), nullable=False),
        sa.Column("next_supply_at", TZ),
    )
    op.create_index("ix_predictions_group_created", "predictions", ["tank_group_id", "created_at"])
    op.create_table(
        "alerts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tank_group_id", sa.Integer, sa.ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False, server_default="warning"),
        sa.Column("message_ar", sa.Text, nullable=False),
        sa.Column("message_en", sa.Text, nullable=False),
        sa.Column("created_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", TZ),
        sa.Column("details", postgresql.JSONB),
        sa.CheckConstraint("type IN ('low_water','leak_suspected','overflow','device_offline','low_battery')",
                           name="ck_alerts_type"),
        sa.CheckConstraint("severity IN ('info','warning','critical')", name="ck_alerts_severity"),
    )
    op.create_index("ix_alerts_group_type_open", "alerts", ["tank_group_id", "type", "resolved_at"])
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text, nullable=False, server_default=""),
        sa.Column("tool_calls", postgresql.JSONB),
        sa.Column("created_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('user','assistant','tool','system')", name="ck_chat_role"),
    )
    op.create_index("ix_chat_messages_user_created", "chat_messages", ["user_id", "created_at"])


def downgrade() -> None:
    for t in ("chat_messages", "alerts", "predictions", "supply_events", "readings", "devices", "tank_groups",
              "households", "users"):
        op.drop_table(t)
