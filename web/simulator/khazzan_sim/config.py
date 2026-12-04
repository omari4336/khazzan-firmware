"""Configuration objects for the Khazzan simulator.

Every default value here is an ASSUMPTION used to generate plausible virtual
data. Once the real sensors are installed, replace these defaults with values
measured from your own tanks (see README, "Calibrating with real data").
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Optional

import numpy as np


@dataclass
class TankGroup:
    """A group of rooftop tanks connected at the bottom (communicating vessels).

    Because connected tanks share one water surface, a single sensor reads the
    level of the whole group, and total volume = level * litres-per-mm.
    """
    n_tanks: int = 2
    capacity_l_each: float = 2000.0
    height_mm: float = 1300.0          # height of the usable water column
    sensor_gap_mm: float = 50.0        # sensor face -> water surface when FULL

    @property
    def capacity_l(self) -> float:
        return self.n_tanks * self.capacity_l_each

    @property
    def litres_per_mm(self) -> float:
        return self.capacity_l / self.height_mm


@dataclass
class SupplySchedule:
    """Intermittent municipal supply ("water day")."""
    weekdays: List[int] = field(default_factory=lambda: [5])   # 0=Mon ... 4=Fri, 5=Sat, 6=Sun
    start_hour: float = 8.0
    duration_h: float = 24.0
    inflow_lpm: float = 12.0           # fill rate when water arrives (network pressure)
    start_jitter_h: float = 2.0        # supply rarely starts exactly on time
    duration_jitter_frac: float = 0.2
    inflow_jitter_frac: float = 0.3    # pressure differs from week to week
    skip_prob: float = 0.05            # chance a scheduled supply never arrives


@dataclass
class Fault:
    """A labelled fault injected into the simulation.

    kind:
      "leak"        constant extra outflow of `rate_lph` litres/hour
      "float_valve" float valve stuck open: tank overflows while supply is on
      "no_fill"     water arrives in the street but the tank receives nothing
                    (stuck valve / pump failure)
    """
    kind: str
    start_min: int
    duration_min: int
    rate_lph: float = 0.0


@dataclass
class SensorConfig:
    """Ultrasonic sensor model (defaults loosely based on an A02YYUW-class sensor)."""
    sample_interval_min: int = 5
    noise_mm: float = 4.0              # normal measurement noise (std)
    fill_noise_mm: float = 15.0        # extra noise while water is pouring in (ripples)
    outlier_prob: float = 0.002        # random bad echo
    blind_zone_mm: float = 30.0        # closer than this cannot be measured
    resolution_mm: float = 1.0


@dataclass
class LinkConfig:
    """Connectivity model. PLACEHOLDER numbers: replace with your measured
    Wi-Fi vs 4G results from the two real devices."""
    name: str = "wifi"
    outages_per_day: float = 0.4
    outage_mean_min: float = 60.0
    sample_loss_prob: float = 0.002
    store_and_forward: bool = True     # readings taken offline are uploaded later


LINK_PROFILES = {
    "wifi": LinkConfig("wifi", outages_per_day=0.4, outage_mean_min=60.0, sample_loss_prob=0.002),
    "lte": LinkConfig("lte", outages_per_day=0.2, outage_mean_min=15.0, sample_loss_prob=0.004),
}


@dataclass
class Household:
    household_id: str
    people: int = 5
    consumption_scale: float = 1.0
    tanks: TankGroup = field(default_factory=TankGroup)
    supply: SupplySchedule = field(default_factory=SupplySchedule)
    initial_fill_frac: float = 0.8
    faults: List[Fault] = field(default_factory=list)
    # When the tank stays empty this long, the family orders a water tanker.
    tanker_enabled: bool = True
    tanker_delay_h: float = 8.0
    tanker_volume_l: float = 3000.0
    tanker_rate_lpm: float = 100.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["tanks"]["capacity_l"] = self.tanks.capacity_l
        d["tanks"]["litres_per_mm"] = self.tanks.litres_per_mm
        return d


def household_from_dict(d: dict) -> Household:
    tanks = {k: v for k, v in d.get("tanks", {}).items() if k in TankGroup.__dataclass_fields__}
    supply = {k: v for k, v in d.get("supply", {}).items() if k in SupplySchedule.__dataclass_fields__}
    return Household(
        household_id=d["household_id"],
        people=d.get("people", 5),
        consumption_scale=d.get("consumption_scale", 1.0),
        tanks=TankGroup(**tanks),
        supply=SupplySchedule(**supply),
        initial_fill_frac=d.get("initial_fill_frac", 0.8),
        faults=[Fault(**f) for f in d.get("faults", [])],
        tanker_enabled=d.get("tanker_enabled", True),
        tanker_delay_h=d.get("tanker_delay_h", 8.0),
        tanker_volume_l=d.get("tanker_volume_l", 3000.0),
        tanker_rate_lpm=d.get("tanker_rate_lpm", 100.0),
    )


def sample_household(rng: np.random.Generator, household_id: str, days: int) -> Household:
    """Draw a random but plausible household. Ranges are assumptions."""
    people = int(rng.choice([2, 3, 4, 5, 6, 7, 8], p=[0.08, 0.12, 0.18, 0.22, 0.2, 0.12, 0.08]))
    n_tanks = int(rng.choice([1, 2, 3, 4], p=[0.15, 0.4, 0.3, 0.15]))
    cap_each = float(rng.choice([1000.0, 1500.0, 2000.0], p=[0.3, 0.3, 0.4]))
    height = {1000.0: 1100.0, 1500.0: 1250.0, 2000.0: 1350.0}[cap_each] * rng.uniform(0.95, 1.05)
    tanks = TankGroup(n_tanks=n_tanks, capacity_l_each=cap_each, height_mm=round(height),
                      sensor_gap_mm=round(rng.uniform(40, 120)))

    n_days = int(rng.choice([1, 2], p=[0.85, 0.15]))
    weekdays = sorted(rng.choice(7, size=n_days, replace=False).tolist())
    supply = SupplySchedule(
        weekdays=weekdays,
        start_hour=float(rng.uniform(0, 24)),
        duration_h=float(rng.choice([8.0, 12.0, 24.0, 36.0], p=[0.15, 0.3, 0.35, 0.2])),
        inflow_lpm=float(rng.uniform(5.0, 25.0)),
    )

    total_min = days * 1440
    faults: List[Fault] = []
    for _ in range(rng.choice([0, 1, 2, 3], p=[0.25, 0.4, 0.25, 0.1])):
        start = int(rng.uniform(5 * 1440, total_min - 2 * 1440))
        faults.append(Fault(
            kind="leak",
            start_min=start,
            duration_min=int(rng.uniform(4 * 60, 5 * 1440)),
            rate_lph=float(np.exp(rng.uniform(np.log(2.0), np.log(60.0)))),
        ))
    if rng.random() < 0.2:
        start = int(rng.uniform(5 * 1440, total_min - 2 * 1440))
        faults.append(Fault(kind="float_valve", start_min=start, duration_min=int(rng.uniform(3, 14) * 1440)))
    if rng.random() < 0.1:
        start = int(rng.uniform(5 * 1440, total_min - 2 * 1440))
        faults.append(Fault(kind="no_fill", start_min=start, duration_min=int(rng.uniform(1, 4) * 1440)))

    return Household(
        household_id=household_id,
        people=people,
        consumption_scale=float(np.clip(rng.lognormal(0.0, 0.2), 0.6, 1.4)),
        tanks=tanks,
        supply=supply,
        initial_fill_frac=float(rng.uniform(0.4, 1.0)),
        faults=faults,
        tanker_enabled=bool(rng.random() < 0.85),
        tanker_delay_h=float(rng.uniform(3, 24)),
        tanker_volume_l=float(rng.choice([2000.0, 3000.0, 5000.0])),
    )
