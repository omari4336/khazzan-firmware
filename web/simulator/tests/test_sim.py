from datetime import datetime

import numpy as np
import pytest

from khazzan_sim import Fault, Household, SupplySchedule, TankGroup, sample_household, simulate_household
from khazzan_sim.consumption import generate_demand
from khazzan_sim.tank import simulate_tank

START = datetime(2026, 11, 1)


def run(hh, days=14, seed=1):
    return simulate_household(hh, START, days, seed)


def test_mass_balance():
    rng = np.random.default_rng(0)
    for i in range(5):
        hh = sample_household(rng, f"t{i}", 30)
        _, _, _, sim = run(hh, 30, i)
        v0 = hh.initial_fill_frac * hh.tanks.capacity_l
        balance = v0 + sim["inflow_lpm"].sum() - sim["overflow_lpm"].sum() \
            - sim["used_lpm"].sum() - sim["leak_lpm"].sum()
        assert balance == pytest.approx(sim["volume_l"][-1], abs=1e-6)


def test_volume_stays_in_bounds():
    rng = np.random.default_rng(1)
    hh = sample_household(rng, "b", 30)
    _, _, _, sim = run(hh, 30)
    assert sim["volume_l"].min() >= 0
    assert sim["volume_l"].max() <= hh.tanks.capacity_l + 1e-9


def test_same_seed_same_data():
    hh = Household("s")
    a, ra, _, _ = run(hh, 7, 5)
    b, rb, _, _ = run(hh, 7, 5)
    assert a.equals(b) and ra["wifi"].equals(rb["wifi"])


def test_leak_increases_night_drop():
    base = Household("n", supply=SupplySchedule(skip_prob=0.0), tanker_enabled=False, initial_fill_frac=1.0)
    leaky = Household("n", supply=SupplySchedule(skip_prob=0.0), tanker_enabled=False, initial_fill_frac=1.0,
                      faults=[Fault("leak", 0, 14 * 1440, rate_lph=20.0)])
    _, _, _, s0 = run(base, 3, 3)
    _, _, _, s1 = run(leaky, 3, 3)
    assert s1["leak_lpm"].sum() > 0
    assert s1["volume_l"][-1] < s0["volume_l"][-1]


def test_float_valve_fault_overflows():
    hh = Household("f", initial_fill_frac=1.0, supply=SupplySchedule(weekdays=list(range(7)), skip_prob=0.0),
                   faults=[Fault("float_valve", 0, 7 * 1440)])
    _, _, _, sim = run(hh, 7)
    assert sim["overflow_lpm"].sum() > 0


def test_no_fill_fault_blocks_inflow():
    hh = Household("nf", supply=SupplySchedule(weekdays=list(range(7)), skip_prob=0.0), tanker_enabled=False,
                   faults=[Fault("no_fill", 0, 7 * 1440)])
    _, _, _, sim = run(hh, 7)
    assert sim["inflow_lpm"].sum() == 0


def test_hours_to_empty_label_is_consistent():
    hh = Household("e", people=8, consumption_scale=1.4, initial_fill_frac=0.3,
                   tanks=TankGroup(n_tanks=1, capacity_l_each=1000), tanker_enabled=False,
                   supply=SupplySchedule(skip_prob=1.0))
    truth, _, _, _ = run(hh, 7)
    first_empty = truth.index[truth["is_empty"]][0]
    assert truth.loc[first_empty, "hours_to_actual_empty"] == 0
    # with no supply and no tanker, "if no new water" and "what happened" agree
    h0 = truth.loc[0, "hours_to_empty"]
    assert h0 == pytest.approx(truth.loc[0, "hours_to_actual_empty"], abs=1.0)
    assert h0 > 0


def test_forecast_labels_never_negative():
    rng = np.random.default_rng(3)
    for i in range(3):
        truth, _, _, _ = run(sample_household(rng, f"l{i}", 30), 30, i)
        assert (truth["hours_to_empty"].dropna() >= 0).all()
        assert (truth["hours_to_next_supply"].dropna() >= 0).all()


def test_sensor_matches_level():
    hh = Household("m")
    truth, reads, _, _ = run(hh, 7)
    t = hh.tanks
    level = t.sensor_gap_mm + t.height_mm - reads["wifi"]["distance_mm"]
    err = (level - truth["level_mm"]).abs()
    quiet = ~truth["supply_on"]
    assert err[quiet].median() < 10


def test_daily_use_is_plausible():
    rng = np.random.default_rng(2)
    d = generate_demand(rng, START, 30 * 1440, people=5)
    per_person_day = d.sum() / 30 / 5
    assert 60 < per_person_day < 160


# ---- file formats and dataset IDs

def test_parquet_matches_csv(tmp_path):
    import pandas as pd
    from khazzan_sim import generate_dataset
    from khazzan_sim.io import load_readings, load_truth

    kw = dict(n_households=2, days=10, seed=11, link_names=("wifi", "lte"))
    generate_dataset(str(tmp_path / "c"), fmt="csv", **kw)
    generate_dataset(str(tmp_path / "p"), fmt="parquet", **kw)
    for hid in ["hh_000", "hh_001"]:
        c, p = tmp_path / "c" / hid, tmp_path / "p" / hid
        assert (p / "truth.parquet").exists() and not (p / "truth.csv").exists()
        # csv rounds floats (truth to 4 decimals, readings to 0.1), so compare at that precision
        pd.testing.assert_frame_equal(load_truth(c), load_truth(p), check_dtype=False, atol=1e-4, rtol=0)
        for link in ("wifi", "lte"):
            pd.testing.assert_frame_equal(load_readings(c, link), load_readings(p, link),
                                          check_dtype=False, atol=0.05, rtol=0)


def test_id_prefix_is_applied(tmp_path):
    import json
    from khazzan_sim import generate_dataset

    idx = generate_dataset(str(tmp_path), n_households=2, days=7, seed=3, id_prefix="te", fmt="parquet")
    assert list(idx["household_id"]) == ["te_000", "te_001"]
    for hid in idx["household_id"]:
        meta = json.loads((tmp_path / hid / "meta.json").read_text())
        assert meta["household"]["household_id"] == hid
        assert (tmp_path / hid / "readings_wifi.parquet").exists()
