"""Allow explicitly owner-bound pending geometry without fake dimensions."""
from alembic import op
import sqlalchemy as sa
revision="0004"
down_revision="0003"
branch_labels=None
depends_on=None
def upgrade():
    op.add_column("device_inventory",sa.Column("owner_user_id",sa.Integer,sa.ForeignKey("users.id",ondelete="RESTRICT"),nullable=True))
    op.alter_column("device_inventory","tank_group_id",existing_type=sa.Integer(),nullable=True)
    op.create_check_constraint("ck_inventory_geometry_or_owner","device_inventory","tank_group_id IS NOT NULL OR owner_user_id IS NOT NULL")
def downgrade():
    raise RuntimeError("Manual reviewed data-preserving rollback required")
