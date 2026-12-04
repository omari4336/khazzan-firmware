"""Ground-truth targets for the ML tasks."""
from __future__ import annotations

from typing import List

import numpy as np


def minutes_to_next(mask: np.ndarray) -> np.ndarray:
    """For each minute, minutes until `mask` is next True (0 if True now, NaN if never)."""
    n = len(mask)
    out = np.full(n, np.nan)
    nxt = None
    for t in range(n - 1, -1, -1):
        if mask[t]:
            nxt = t
        if nxt is not None:
            out[t] = nxt - t
    return out


def hours_until_depleted(volume_l: np.ndarray, outflow_lpm: np.ndarray) -> np.ndarray:
    """Hours until the water in the tank NOW is used up, if no new water arrives.

    Uses the household's real future demand + leak (known in simulation). This is
    the main forecasting target (RQ1). NaN = lasts beyond the end of the data.
    """
    n = len(volume_l)
    c = np.concatenate([[0.0], np.cumsum(outflow_lpm)])     # c[t] = used before minute t
    target = c[:-1] + volume_l
    idx = np.searchsorted(c, target, side="left")           # first minute total use >= volume
    idx = np.maximum(idx, np.arange(n))                     # flat stretches: never look back
    hours = (idx - np.arange(n)) / 60.0
    hours[idx > n] = np.nan
    return hours


def build_labels(volume_l: np.ndarray, capacity_l: float, supply_events: List[dict],
                 outflow_lpm: np.ndarray, empty_frac: float = 0.01) -> dict:
    n = len(volume_l)
    empty = volume_l <= empty_frac * capacity_l
    to_actual_empty = minutes_to_next(empty) / 60.0
    to_empty = hours_until_depleted(volume_l, outflow_lpm)

    arrivals = np.zeros(n, dtype=bool)
    for ev in supply_events:
        if not ev["skipped"] and ev["start_min"] < n:
            arrivals[ev["start_min"]] = True
    to_supply = minutes_to_next(arrivals) / 60.0

    # Will the tank run dry before the next real supply arrives?
    runs_out = np.where(np.isnan(to_empty), False,
                        np.where(np.isnan(to_supply), True, to_empty < to_supply))
    return {
        "is_empty": empty,
        "hours_to_empty": to_empty,              # if no new water arrives (forecast target)
        "hours_to_actual_empty": to_actual_empty,  # what really happened, refills included
        "hours_to_next_supply": to_supply,
        "runs_out_before_supply": runs_out,
    }
