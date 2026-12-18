"""Request / response models for the user API."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------------------------------------------------------- auth

class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    language: Literal["ar", "en"] = "ar"


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    role: Literal["user", "admin"]
    id: int
    email: str
    name: str
    language: str
    created_at: datetime


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    language: Literal["ar", "en"] | None = None


# ----------------------------------------------------------------------------- households / tanks / devices

class HouseholdIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    people_count: int = Field(default=4, ge=1, le=50)
    city: str | None = Field(default=None, max_length=120)


class HouseholdUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    people_count: int | None = Field(default=None, ge=1, le=50)
    city: str | None = Field(default=None, max_length=120)


class HouseholdOut(ORM):
    id: int
    name: str
    people_count: int
    city: str | None


class TankGroupIn(BaseModel):
    name: str = Field(default="Main tanks", min_length=1, max_length=120)
    n_tanks: int = Field(ge=1, le=20)
    capacity_l_each: float = Field(gt=0, le=50_000)
    height_mm: float = Field(gt=0, le=5000, description="Height of the usable water column")
    sensor_gap_mm: float = Field(ge=0, le=2000, description="Sensor face to water surface when the tanks are full")


class TankGroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    n_tanks: int | None = Field(default=None, ge=1, le=20)
    capacity_l_each: float | None = Field(default=None, gt=0, le=50_000)
    height_mm: float | None = Field(default=None, gt=0, le=5000)
    sensor_gap_mm: float | None = Field(default=None, ge=0, le=2000)


class TankGroupOut(ORM):
    id: int
    household_id: int
    name: str
    n_tanks: int
    capacity_l_each: float
    height_mm: float
    sensor_gap_mm: float
    total_capacity_l: float
    litres_per_mm: float


class TankGroupSummary(TankGroupOut):
    household_name: str


class DeviceIn(BaseModel):
    device_uid: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_\-:.]+$")
    link_type: Literal["wifi", "lte"] = "wifi"
    firmware_version: str | None = Field(default=None, max_length=32)


class DeviceOut(ORM):
    id: int
    tank_group_id: int
    device_uid: str
    link_type: str
    firmware_version: str | None
    last_seen_at: datetime | None
    last_rssi: int | None
    last_battery_mv: int | None


class DeviceStatus(DeviceOut):
    status: Literal["online", "sleeping", "offline"] = Field(
        description="online = just sent; sleeping = deep sleep, next contact due by expected_by; offline = overdue")
    online: bool = Field(description="Reachable (online or sleeping); kept for older clients.")
    expected_by: datetime | None = Field(description="Latest time of the next contact before the device counts as offline.")


class DeviceCreated(DeviceOut):
    device_token: str = Field(description="Shown only once. Put it in the device firmware as X-Device-Token.")


# ----------------------------------------------------------------------------- data

class ReadingPoint(BaseModel):
    ts: datetime
    level_mm: float
    volume_l: float
    fill_pct: float


class ReadingsOut(BaseModel):
    resolution: Literal["raw", "hourly"]
    start: datetime
    end: datetime
    points: list[ReadingPoint]


class SupplyEventIn(BaseModel):
    start_ts: datetime
    end_ts: datetime | None = None


class SupplyEventOut(ORM):
    id: int
    tank_group_id: int
    start_ts: datetime
    end_ts: datetime | None
    source: str


class PredictionOut(ORM):
    id: int
    tank_group_id: int
    created_at: datetime
    hours_to_empty: float | None
    runs_out_before_supply: bool | None
    model_name: str
    next_supply_at: datetime | None
    empty_at: datetime | None = None


class AlertOut(ORM):
    id: int
    tank_group_id: int
    type: str
    severity: str
    message_ar: str
    message_en: str
    created_at: datetime
    resolved_at: datetime | None
    details: dict | None = None


class LatestReading(BaseModel):
    ts: datetime
    level_mm: float
    volume_l: float
    fill_pct: float


class StatusOut(BaseModel):
    tank_group: TankGroupOut
    household: HouseholdOut
    latest: LatestReading | None
    prediction: PredictionOut | None
    next_supply_at: datetime | None
    supply_ongoing: bool
    devices: list[DeviceStatus]
    open_alerts: list[AlertOut]
