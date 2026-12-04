"""Ultrasonic sensor readings and the connectivity (Wi-Fi / 4G) link."""
from __future__ import annotations

import numpy as np

from .config import LinkConfig, SensorConfig, TankGroup


def read_sensor(rng: np.random.Generator, level_mm: np.ndarray, filling: np.ndarray,
                tanks: TankGroup, cfg: SensorConfig) -> np.ndarray:
    """Distance (mm) from sensor face to water, as the device would report it.

    level_mm and filling are already sampled at the sensor interval.
    NaN = no valid echo.
    """
    true_dist = tanks.sensor_gap_mm + (tanks.height_mm - level_mm)
    noise = rng.normal(0.0, cfg.noise_mm, len(level_mm))
    noise += np.where(filling, rng.normal(0.0, cfg.fill_noise_mm, len(level_mm)), 0.0)
    dist = true_dist + noise
    bad = rng.random(len(dist)) < cfg.outlier_prob
    dist[bad] = rng.uniform(cfg.blind_zone_mm, true_dist[bad] * 1.5 + 100)
    dist = np.round(dist / cfg.resolution_mm) * cfg.resolution_mm
    dist[dist < cfg.blind_zone_mm] = np.nan
    return dist


def apply_link(rng: np.random.Generator, n_samples: int, interval_min: int,
               link: LinkConfig):
    """Return (delivered mask, delay in minutes) for each sample.

    During an outage, store-and-forward devices keep readings and upload them
    when the link returns (delivered late); others lose them.
    """
    total_min = n_samples * interval_min
    offline = np.zeros(total_min, dtype=bool)
    n_out = rng.poisson(link.outages_per_day * total_min / 1440)
    for _ in range(n_out):
        s = int(rng.integers(0, total_min))
        d = max(1, int(rng.exponential(link.outage_mean_min)))
        offline[s:s + d] = True

    sample_min = np.arange(n_samples) * interval_min
    is_off = offline[sample_min]
    delivered = rng.random(n_samples) >= link.sample_loss_prob
    delay = np.zeros(n_samples)

    if link.store_and_forward:
        # next minute the link is back online
        back = np.full(total_min + 1, total_min)
        nxt = total_min
        for m in range(total_min - 1, -1, -1):
            if not offline[m]:
                nxt = m
            back[m] = nxt
        delay[is_off] = back[sample_min[is_off]] - sample_min[is_off]
    else:
        delivered &= ~is_off
    return delivered, delay
