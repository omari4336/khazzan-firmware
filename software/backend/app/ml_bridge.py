"""Bridge to the ML code in khazzan/ml (imported, never copied) and the saved models in khazzan/models.

The ml/ modules import each other as top-level modules (`from features import ...`), so ml/ is put
on sys.path. Readings from the database are turned into exactly the input the ML code was built for:
local time (the features use hour of day / weekday), one distance value per 5-minute slot.
"""
from __future__ import annotations

import logging
import pickle
import sys
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import pandas as pd

from .config import get_settings

log = logging.getLogger("khazzan.ml")

FORECAST_MODEL_FILE = "forecast_lgbm_best.pkl"
LEAK_MODEL_FILE = "leak_lightgbm.pkl"
STEP = "5min"


def _ensure_path():
    p = str(get_settings().ml_dir)
    if p not in sys.path:
        sys.path.insert(0, p)


def ml():
    """The ml/ modules: (features, leak_features, leak_detectors)."""
    _ensure_path()
    import features
    import leak_detectors
    import leak_features
    return features, leak_features, leak_detectors


@lru_cache(maxsize=8)
def _load_pickle(path: str, mtime: float):
    with open(path, "rb") as fh:
        return pickle.load(fh)


def load_model(filename: str) -> dict | None:
    """Saved model dict, or None if the file is missing / unreadable (callers fall back)."""
    if not get_settings().model_loading_enabled:
        return None
    path = Path(get_settings().models_dir) / filename
    if not path.exists():
        return None
    try:
        ml()                       # the leak pickle references ml/ classes only through lightgbm/sklearn
        return _load_pickle(str(path), path.stat().st_mtime)
    except Exception:
        log.exception("could not load model %s", path)
        return None


def to_ml_readings(df: pd.DataFrame, tz: str) -> pd.DataFrame:
    """DB readings (ts in UTC) -> ml input: `timestamp` (local, naive) and `distance_mm` on 5-min slots.

    Real devices do not report exactly on the 5-minute grid, so every reading is put in its 5-minute
    slot (median if several). The ML feature code expects that regular grid.
    """
    if df.empty:
        return pd.DataFrame(columns=["timestamp", "distance_mm"])
    local = df["ts"].dt.tz_convert(tz).dt.tz_localize(None)
    out = (pd.DataFrame({"timestamp": local.dt.floor(STEP), "distance_mm": df["distance_mm"].astype(float)})
           .groupby("timestamp", as_index=False)["distance_mm"].median())
    return out


def to_local(t: datetime, tz: str) -> pd.Timestamp:
    return pd.Timestamp(t).tz_convert(tz).tz_localize(None)


def to_utc(t: pd.Timestamp, tz: str) -> datetime:
    return t.tz_localize(tz).tz_convert("UTC").to_pydatetime()


def tank_setup(group) -> dict:
    return {"capacity_l": float(group.total_capacity_l), "height_mm": float(group.height_mm),
            "sensor_gap_mm": float(group.sensor_gap_mm), "litres_per_mm": float(group.litres_per_mm)}
