"""Sensor distance -> water level -> volume for a connected tank group.

Connected tanks share one water surface, so one sensor reads the whole group:
    level_mm      = sensor_gap_mm + height_mm - distance_mm (invalid geometry is rejected)
    litres_per_mm = total_capacity_l / height_mm
    volume_l      = level_mm * litres_per_mm
"""
from __future__ import annotations
import math

MIN_DISTANCE_MM = 0.0
MAX_DISTANCE_MM = 6022.74955  # Contract V1: (600 cm raw + 2.274955 cm frozen correction) * 10.
# Engineering envelope only; calibrated flat-wall reference range remains 300-1000 mm.


def total_capacity_l(n_tanks: int, capacity_l_each: float) -> float:
    return n_tanks * capacity_l_each


def litres_per_mm(n_tanks: int, capacity_l_each: float, height_mm: float) -> float:
    return total_capacity_l(n_tanks, capacity_l_each) / height_mm


def level_mm(distance_mm: float, height_mm: float, sensor_gap_mm: float) -> float:
    if not all(math.isfinite(x) for x in (distance_mm,height_mm,sensor_gap_mm)) or height_mm<=0 or sensor_gap_mm<0 or not sensor_gap_mm<=distance_mm<=sensor_gap_mm+height_mm:
        raise ValueError("Distance outside configured geometry; no clamping")
    return sensor_gap_mm + height_mm - distance_mm


def volume_l(level: float, lpm: float) -> float:
    return level * lpm


def convert(distance_mm: float, height_mm: float, sensor_gap_mm: float, lpm: float) -> tuple[float, float]:
    """(level_mm, volume_l) for one reading."""
    lvl = level_mm(distance_mm, height_mm, sensor_gap_mm)
    return lvl, volume_l(lvl, lpm)
