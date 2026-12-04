"""Minute-by-minute tank water balance with injected faults."""
from __future__ import annotations

from typing import Dict, List

import numpy as np

from .config import Fault, Household


def fault_arrays(faults: List[Fault], n_minutes: int):
    leak_lpm = np.zeros(n_minutes)
    float_fault = np.zeros(n_minutes, dtype=bool)
    no_fill = np.zeros(n_minutes, dtype=bool)
    for f in faults:
        s, e = max(0, f.start_min), min(n_minutes, f.start_min + f.duration_min)
        if s >= e:
            continue
        if f.kind == "leak":
            leak_lpm[s:e] += f.rate_lph / 60.0
        elif f.kind == "float_valve":
            float_fault[s:e] = True
        elif f.kind == "no_fill":
            no_fill[s:e] = True
        else:
            raise ValueError(f"unknown fault kind: {f.kind}")
    return leak_lpm, float_fault, no_fill


def simulate_tank(hh: Household, demand: np.ndarray, supply_on: np.ndarray,
                  supply_rate: np.ndarray) -> Dict[str, np.ndarray]:
    """Run the water balance. All flows are litres per minute (= litres per step)."""
    n = len(demand)
    cap = hh.tanks.capacity_l
    leak_lpm, float_fault, no_fill = fault_arrays(hh.faults, n)

    volume = np.empty(n)
    inflow = np.zeros(n)        # water that entered the tank
    overflow = np.zeros(n)      # water that spilled out (float valve stuck open)
    used = np.zeros(n)          # household demand actually served
    leaked = np.zeros(n)
    unmet = np.zeros(n)         # demand that could not be served (tank empty)

    tanker = np.zeros(n, dtype=bool)
    empty_for = 0
    tanker_left = 0.0

    v = hh.initial_fill_frac * cap
    for t in range(n):
        # 0) water tanker: ordered after the tank has been empty for a while
        if hh.tanker_enabled and tanker_left <= 0 and empty_for >= hh.tanker_delay_h * 60:
            tanker_left = hh.tanker_volume_l
            empty_for = 0
        if tanker_left > 0:
            q = min(hh.tanker_rate_lpm, tanker_left, cap - v)
            v += q
            inflow[t] += q
            tanker[t] = True
            tanker_left = 0.0 if v >= cap else tanker_left - q
        # 1) inflow while water is available and the tank can receive it
        if supply_on[t] and not no_fill[t]:
            q = supply_rate[t]
            if float_fault[t]:
                inflow[t] += q
                v += q
                if v > cap:
                    overflow[t] = v - cap
                    v = cap
            else:
                q = min(q, cap - v)          # float valve closes when full
                inflow[t] += q
                v += q
        # 2) outflow: household use + leak, limited by what is in the tank
        want = demand[t] + leak_lpm[t]
        if want <= v:
            used[t], leaked[t] = demand[t], leak_lpm[t]
            v -= want
        else:
            frac = v / want if want > 0 else 0.0
            used[t], leaked[t] = demand[t] * frac, leak_lpm[t] * frac
            unmet[t] = demand[t] - used[t]
            v = 0.0
        volume[t] = v
        empty_for = empty_for + 1 if v <= 0.01 * cap else 0

    return {
        "volume_l": volume,
        "inflow_lpm": inflow,
        "overflow_lpm": overflow,
        "used_lpm": used,
        "leak_lpm": leaked,
        "leak_active": leak_lpm > 0,
        "leak_rate_lph": leak_lpm * 60.0,
        "demand_lpm": demand,
        "unmet_lpm": unmet,
        "supply_on": supply_on,
        "float_fault": float_fault,
        "no_fill_fault": no_fill,
        "tanker_on": tanker,
    }
