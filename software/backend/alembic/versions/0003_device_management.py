"""Additive RBAC and device lifecycle; existing owners/tokens/readings retained."""
from alembic import op
import sqlalchemy as sa
revision="0003"
down_revision="0002"
branch_labels=None
depends_on=None

def upgrade():
    op.add_column("users",sa.Column("role",sa.String(16),server_default="user",nullable=False))
    op.create_check_constraint("ck_users_role","users","role IN ('user','admin')")
    op.create_table("device_inventory",
        sa.Column("device_uid",sa.String(64),primary_key=True),
        sa.Column("tank_group_id",sa.Integer,sa.ForeignKey("tank_groups.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("token_hash",sa.String(128),nullable=False),sa.Column("activation_hash",sa.String(128),nullable=False),
        sa.Column("expires_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("claimed_user_id",sa.Integer,sa.ForeignKey("users.id",ondelete="RESTRICT")),
        sa.Column("claimed_at",sa.DateTime(timezone=True)),
        sa.Column("provisioned_by",sa.Integer,sa.ForeignKey("users.id",ondelete="RESTRICT"),nullable=False))
    op.create_table("device_profiles",sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("device_uid",sa.String(64),nullable=False),sa.Column("version",sa.Integer,nullable=False),
        sa.Column("capabilities",sa.JSON,nullable=False),
        sa.Column("created_by",sa.Integer,sa.ForeignKey("users.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.UniqueConstraint("device_uid","version",name="uq_device_profile_version"))
    op.create_index("ix_device_profiles_device_uid","device_profiles",["device_uid"])
    op.create_table("security_audit",sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("actor_id",sa.Integer,sa.ForeignKey("users.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("action",sa.String(64),nullable=False),sa.Column("target_uid",sa.String(64),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False))

def downgrade():
    # Fail closed: audit/inventory must not be discarded by an automatic downgrade.
    raise RuntimeError("Manual reviewed data-preserving rollback required")
