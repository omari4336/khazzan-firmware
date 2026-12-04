"""Sensor distance -> water level -> volume for a connected tank group.

Connected tanks share one water surface, so one sensor reads the whole group:
    level_mm      = sensor_gap_mm + height_mm - distance_mm   (clipped to [0, height_mm])
    litres_per_mm = total_capacity_l / height_mm
    volume_l      = level_mm * litres_per_mm
"""
from __future__ import annotations

MIN_DISTANCE_MM = 0.0
MAX_DISTANCE_MM = 5000.0


def total_capacity_l(n_tanks: int, capacity_l_each: float) -> float:
    return n_tanks * capacity_l_each


def litres_per_mm(n_tanks: int, capacity_l_each: float, height_mm: float) -> float:
    return total_capacity_l(n_tanks, capacity_l_each) / height_mm


def level_mm(distance_mm: float, height_mm: float, sensor_gap_mm: float) -> float:
    lvl = sensor_gap_mm + height_mm - distance_mm
    return min(max(lvl, 0.0), height_mm)


def volume_l(level: float, lpm: float) -> float:
    return level * lpm


def convert(distance_mm: float, height_mm: float, sensor_gap_mm: float, lpm: float) -> tuple[float, float]:
    """(level_mm, volume_l) for one reading."""
    lvl = level_mm(distance_mm, height_mm, sensor_gap_mm)
    return lvl, volume_l(lvl, lpm)
