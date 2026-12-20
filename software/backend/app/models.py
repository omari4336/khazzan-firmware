"""SQLAlchemy ORM models. The schema itself is created by the Alembic migrations."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Computed, DateTime, Float, ForeignKey, Index,
                        Integer, SmallInteger, String, Text, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

ALERT_TYPES = ("low_water", "leak_suspected", "overflow", "device_offline", "low_battery", "rapid_drop")
SEVERITIES = ("info", "warning", "critical")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("language IN ('ar','en')", name="ck_users_language"), CheckConstraint("role IN ('user','admin')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="user", server_default="user")
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="ar")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    households: Mapped[list["Household"]] = relationship(back_populates="owner", cascade="all, delete-orphan", passive_deletes=True)


class Household(Base):
    __tablename__ = "households"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    people_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="4")
    city: Mapped[str | None] = mapped_column(String(120))

    owner: Mapped[User] = relationship(back_populates="households")
    tank_groups: Mapped[list["TankGroup"]] = relationship(back_populates="household", cascade="all, delete-orphan", passive_deletes=True)


class TankGroup(Base):
    __tablename__ = "tank_groups"
    __table_args__ = (
        CheckConstraint("n_tanks >= 1", name="ck_tank_groups_n_tanks"),
        CheckConstraint("capacity_l_each > 0", name="ck_tank_groups_capacity"),
        CheckConstraint("height_mm > 0", name="ck_tank_groups_height"),
        CheckConstraint("sensor_gap_mm >= 0", name="ck_tank_groups_gap"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), nullable=False,
                                              index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, server_default="Main tanks")
    n_tanks: Mapped[int] = mapped_column(Integer, nullable=False)
    capacity_l_each: Mapped[float] = mapped_column(Float, nullable=False)
    height_mm: Mapped[float] = mapped_column(Float, nullable=False)
    sensor_gap_mm: Mapped[float] = mapped_column(Float, nullable=False)
    total_capacity_l: Mapped[float] = mapped_column(Float, Computed("n_tanks * capacity_l_each", persisted=True))
    litres_per_mm: Mapped[float] = mapped_column(
        Float, Computed("(n_tanks * capacity_l_each) / height_mm", persisted=True))

    household: Mapped[Household] = relationship(back_populates="tank_groups")
    devices: Mapped[list["Device"]] = relationship(back_populates="tank_group", cascade="all, delete-orphan", passive_deletes=True)


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (CheckConstraint("link_type IN ('wifi','lte')", name="ck_devices_link_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tank_group_id: Mapped[int] = mapped_column(ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False,
                                               index=True)
    device_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    link_type: Mapped[str] = mapped_column(String(8), nullable=False, server_default="wifi")
    firmware_version: Mapped[str | None] = mapped_column(String(32))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_rssi: Mapped[int | None] = mapped_column(SmallInteger)
    last_battery_mv: Mapped[int | None] = mapped_column(Integer)

    tank_group: Mapped[TankGroup] = relationship(back_populates="devices")


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (Index("ix_readings_device_ts_desc", "device_id", "ts", postgresql_ops={"ts": "DESC"}),)

    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    distance_mm: Mapped[float] = mapped_column(Float, nullable=False)
    level_mm: Mapped[float] = mapped_column(Float, nullable=False)
    volume_l: Mapped[float] = mapped_column(Float, nullable=False)
    rssi: Mapped[int | None] = mapped_column(SmallInteger)
    battery_mv: Mapped[int | None] = mapped_column(Integer)


class SupplyEvent(Base):
    __tablename__ = "supply_events"
    __table_args__ = (CheckConstraint("source IN ('detected','manual')", name="ck_supply_events_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tank_group_id: Mapped[int] = mapped_column(ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False,
                                               index=True)
    start_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(10), nullable=False, server_default="detected")


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tank_group_id: Mapped[int] = mapped_column(ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    hours_to_empty: Mapped[float | None] = mapped_column(Float)
    runs_out_before_supply: Mapped[bool | None] = mapped_column(Boolean)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    next_supply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_predictions_group_created", "tank_group_id", "created_at"),)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("type IN ('low_water','leak_suspected','overflow','device_offline','low_battery','rapid_drop')",
                        name="ck_alerts_type"),
        CheckConstraint("severity IN ('info','warning','critical')", name="ck_alerts_severity"),
        Index("ix_alerts_group_type_open", "tank_group_id", "type", "resolved_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tank_group_id: Mapped[int] = mapped_column(ForeignKey("tank_groups.id", ondelete="CASCADE"), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False, server_default="warning")
    message_ar: Mapped[str] = mapped_column(Text, nullable=False)
    message_en: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict | None] = mapped_column(JSONB)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (CheckConstraint("role IN ('user','assistant','tool','system')", name="ck_chat_role"),
                      Index("ix_chat_messages_user_created", "user_id", "created_at"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    tool_calls: Mapped[list | dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
