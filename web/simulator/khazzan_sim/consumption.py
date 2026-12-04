"""Household water demand as a sum of discrete usage events (shower, toilet, ...).

Each event type has a daily rate, a volume range, a duration range and an
hour-of-day profile. All numbers are ASSUMPTIONS chosen to give a weekly-tank
household a plausible consumption pattern; calibrate them with real data.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Tuple

import numpy as np

# Relative likelihood of an activity starting in each hour (0..23).
DAY_PROFILE = np.array([0.2, 0.1, 0.1, 0.1, 0.2, 0.6, 1.5, 2.2, 1.8, 1.0, 0.8, 0.8,
                        1.0, 1.2, 1.0, 0.8, 0.8, 1.0, 1.4, 1.8, 2.0, 1.8, 1.2, 0.6])
MEAL_PROFILE = np.array([0.05, 0, 0, 0, 0, 0.1, 0.4, 0.8, 1.0, 0.5, 0.3, 0.3,
                         0.6, 1.4, 1.8, 1.2, 0.6, 0.4, 0.6, 1.0, 1.6, 1.8, 1.2, 0.3])
DAYTIME_PROFILE = np.array([0, 0, 0, 0, 0, 0, 0.1, 0.4, 1.0, 1.4, 1.6, 1.6,
                            1.4, 1.2, 1.2, 1.2, 1.2, 1.0, 0.8, 0.6, 0.4, 0.2, 0.05, 0])

FRIDAY = 4  # Python weekday(): Monday=0 ... Friday=4


@dataclass(frozen=True)
class UsageType:
    name: str
    per_person: bool
    rate_per_day: float
    volume_l: Tuple[float, float]
    duration_min: Tuple[int, int]
    profile: np.ndarray
    friday_extra: float = 0.0


USAGE_TYPES = [
    UsageType("shower",   True,  0.6, (35, 70), (6, 15), DAY_PROFILE),
    UsageType("toilet",   True,  5.0, (6, 9),   (1, 1),  DAY_PROFILE),
    UsageType("tap",      True,  10.0, (0.5, 3), (1, 2), DAY_PROFILE),
    UsageType("dishes",   False, 2.0, (15, 35), (8, 20), MEAL_PROFILE),
    UsageType("cooking",  False, 3.0, (2, 6),   (1, 5),  MEAL_PROFILE),
    UsageType("laundry",  False, 0.45, (60, 100), (40, 90), DAYTIME_PROFILE),
    UsageType("cleaning", False, 0.3, (20, 60), (15, 40), DAYTIME_PROFILE, friday_extra=0.7),
]


def generate_demand(rng: np.random.Generator, start: datetime, n_minutes: int,
                    people: int, scale: float = 1.0) -> np.ndarray:
    """Return requested water use in litres for every minute of the simulation."""
    demand = np.zeros(n_minutes + 200)
    n_days = int(np.ceil(n_minutes / 1440))
    start_minute_of_day = start.hour * 60 + start.minute

    for day in range(n_days):
        weekday = (start.weekday() + (start_minute_of_day + day * 1440) // 1440) % 7
        day_offset = day * 1440 - start_minute_of_day
        for ut in USAGE_TYPES:
            profile = ut.profile
            if weekday == FRIDAY:                 # weekend: people wake later
                profile = np.roll(profile, 2)
            p = profile / profile.sum()
            rate = ut.rate_per_day * (people if ut.per_person else 1)
            if weekday == FRIDAY:
                rate += ut.friday_extra
            for _ in range(rng.poisson(rate * scale)):
                hour = rng.choice(24, p=p)
                t0 = day_offset + hour * 60 + int(rng.integers(0, 60))
                if t0 < 0 or t0 >= n_minutes:
                    continue
                vol = rng.uniform(*ut.volume_l)
                dur = int(rng.integers(ut.duration_min[0], ut.duration_min[1] + 1))
                demand[t0:t0 + dur] += vol / dur
    return demand[:n_minutes]
