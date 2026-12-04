"""Additive inventory, immutable capability revisions and security audit records."""
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, JSON, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

class DeviceInventory(Base):
    __tablename__ = "device_inventory"
    device_uid: Mapped[str] = mapped_column(String(64), primary_key=True)
    __table_args__ = (CheckConstraint("tank_group_id IS NOT NULL OR owner_user_id IS NOT NULL", name="ck_inventory_geometry_or_owner"),)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    tank_group_id: Mapped[int | None] = mapped_column(ForeignKey("tank_groups.id", ondelete="RESTRICT"), nullable=True)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    activation_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provisioned_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)

class DeviceProfile(Base):
    __tablename__ = "device_profiles"
    __table_args__ = (UniqueConstraint("device_uid", "version", name="uq_device_profile_version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_uid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    capabilities: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

class SecurityAudit(Base):
    __tablename__ = "security_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_uid: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
