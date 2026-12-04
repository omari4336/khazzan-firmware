"""Load a simulated household folder, whether it was written as parquet or csv."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def _load(folder, stem: str, date_cols) -> pd.DataFrame:
    folder = Path(folder)
    pq, csv = folder / f"{stem}.parquet", folder / f"{stem}.csv"
    if pq.exists():
        return pd.read_parquet(pq)
    if csv.exists():
        return pd.read_csv(csv, parse_dates=date_cols)
    raise FileNotFoundError(f"no {stem}.parquet or {stem}.csv in {folder}")


def load_truth(folder) -> pd.DataFrame:
    """Ground truth for one household (truth.parquet or truth.csv)."""
    return _load(folder, "truth", ["timestamp"])


def load_readings(folder, link: str = "wifi") -> pd.DataFrame:
    """Sensor readings received over one link (readings_<link>.parquet or .csv)."""
    return _load(folder, f"readings_{link}", ["timestamp", "received_at"])
