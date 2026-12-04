# Khazzan Simulator

Virtual data for rooftop water tanks under intermittent (weekly) supply, so the
ML work can start before the hardware is installed.

It simulates, minute by minute:

- **Household consumption**: showers, toilets, taps, dishes, cooking, laundry and cleaning as random events, with daily patterns, a later Friday morning and extra Friday cleaning. Family size and habits vary per house.
- **Water day**: municipal supply on 1–2 weekdays, with random start time, duration and pressure, and an occasional skipped week.
- **Connected tank groups**: 1–4 tanks share one water surface, read by one sensor. The float valve closes when the tanks are full.
- **Water tanker**: when the tank stays empty for a while, the family orders a tanker.
- **Faults with ground-truth labels**:
  - `leak`: constant extra outflow
  - `float_valve`: valve stuck open, so the tank overflows during supply
  - `no_fill`: water reaches the street but the tank receives nothing
- **The sensor**: an A02YYUW-class ultrasonic sensor with normal noise, extra ripple noise while filling, bad echoes and a blind zone.
- **The link**: Wi-Fi and 4G profiles with outages and lost samples. With store-and-forward, readings arrive late instead of being lost.

All commands below run from the project root `khazzan/` (one level above this folder) and write data to `khazzan/data/`. The package is installed with `pip install -e simulator`, so `import khazzan_sim` works from anywhere, including `ml/`.

## Quick start (Windows, Anaconda Prompt)

```bat
cd "C:\Users\Admin\Documents\graduation project\khazzan"
pip install -r requirements.txt
:: (or just the simulator: pip install -e simulator)

:: 1) run the tests (should say "12 passed")
python -m pytest -q simulator/tests

:: 2) generate 20 virtual houses x 60 days (~13 s, ~90 MB)
python -m khazzan_sim generate --households 20 --days 60 --out data/sim

:: 3) look at one house
python simulator/scripts/plot_household.py data/sim/hh_005 --days 28

:: 4) replay the planned controlled-leak experiment
python -m khazzan_sim scenario simulator/scenarios/controlled_leak_test.json --out data/scenarios
python simulator/scripts/plot_household.py data/scenarios/my_house_leak_test

:: 5) first result: the naive baseline your models must beat
python simulator/scripts/baseline_forecast.py data/sim
```

Options for `generate`: `--households`, `--days`, `--seed`, `--start 2026-11-01`,
`--interval 5` (sensor minutes), `--links wifi,lte`, `--id-prefix hh`, `--format csv|parquet`.
The same seed always gives the same data.

## Output files (one folder per house)

| File | What it is |
|---|---|
| `readings_wifi.csv`, `readings_lte.csv` | **What the server would receive.** Columns: `timestamp`, `device_id`, `distance_mm` (sensor face to water; empty = no echo), `received_at` (later than `timestamp` if it was uploaded after an outage; empty = lost). |
| `truth.csv` | **Ground truth** at the same timestamps, for training and scoring (see below). |
| `meta.json` | House settings, tank sizes, every supply event and every injected fault with its time. |
| `plot.png` | Created by `plot_household.py`. |
| `dataset_index.csv` | One row per house: size, use per person, leaks, % of time empty, tanker orders. |

### `truth.csv` columns

| Column | Meaning |
|---|---|
| `volume_l`, `level_mm`, `fill_frac` | True water in the tank group |
| `inflow_lpm`, `used_lpm`, `leak_lpm`, `overflow_lpm`, `unmet_lpm`, `demand_lpm` | Average flows (L/min) over the interval ending at this row |
| `supply_on`, `tanker_on` | Municipal water available in the street / tanker delivering |
| `leak_active`, `leak_rate_lph` | **Leak label** and its true size (L/hour) |
| `float_fault`, `no_fill_fault` | Fault labels |
| `is_empty` | Tank group at or below 1% |
| **`hours_to_empty`** | **Forecast target (RQ1):** hours until the water in the tank NOW runs out if no new water arrives |
| `hours_to_actual_empty` | When it really ran dry, with refills included |
| `hours_to_next_supply` | Hours until the next real supply arrives |
| **`runs_out_before_supply`** | **The alert the user cares about:** will the water run out before the next supply? |

The server converts a reading to a level with
`level_mm = sensor_gap_mm + height_mm − distance_mm` (values in `meta.json`).

## How this maps to the proposal

| Research question | Use the simulator to… |
|---|---|
| RQ1 forecasting | Train on `readings_*.csv` features and predict `hours_to_empty` / `runs_out_before_supply`. Beat `baseline_forecast.py`. |
| RQ2 leak detection | Detect `leak_active` from readings only. Sweep `rate_lph` to find the **smallest detectable leak** and the detection delay. |
| RQ3 sim + real | Pre-train on thousands of simulated houses, fine-tune on your real houses, and **test only on real data**. |
| Wi-Fi vs 4G | Compare `received_at` delays and lost samples per link. **Replace the link numbers with your measured ones.** |

**Baseline result on the default dataset** (20 houses × 60 days, Wi-Fi). The baseline takes current volume ÷ use in the last 24 h, from sensor readings only:

| True time until empty | Mean absolute error |
|---|---|
| 0–24 h | ≈ 3 h |
| 24–72 h | ≈ 25 h |
| 72–168 h | ≈ 66 h |

Long-range forecasts are where the ML models have room to win.

## Large datasets

For big runs, use parquet and give each dataset its own ID prefix:

```bat
:: training pool: 200 houses x 90 days (~2,800 weekly supply cycles, ~340 MB)
python -m khazzan_sim generate --households 200 --days 90 --seed 7 --id-prefix tr --format parquet --out data/sim_train

:: held-out test set: different seed, different prefix. Never train on it.
python -m khazzan_sim generate --households 50 --days 90 --seed 999 --id-prefix te --format parquet --out data/sim_test
```

- `--format parquet` writes `truth.parquet` and `readings_<link>.parquet` (snappy-compressed, full precision)
  instead of the `.csv` files. `meta.json` and `dataset_index.csv` stay the same. `scenario` takes `--format` too.
- `--id-prefix` sets the household folder and ID names (`tr_000`, `te_000`, ...), so IDs never clash across datasets.
- Load either format the same way:

  ```python
  from khazzan_sim.io import load_truth, load_readings
  truth = load_truth("data/sim_train/tr_000")
  reads = load_readings("data/sim_train/tr_000", "wifi")
  ```

**Split rule: split by household, never by rows.** Rows from one house are strongly correlated
(same family, same tank, same supply day). If rows from the same house land in both train and test,
the score will look much better than it really is. Build validation folds from whole `tr_*` houses,
and touch `data/sim_test` only for the final score.

## Calibrating with real data

**Every default is an assumption**, chosen to look plausible: consumption rates, supply ranges, sensor noise and link outages (see `config.py` and `consumption.py`). When the sensors are running:

1. **Sensor noise:** fill a bucket to a fixed level and read for an hour. The standard deviation of the readings becomes `noise_mm`.
2. **Daily use and pattern:** measure your real L/day and hour-of-day pattern, then adjust `rate_per_day` and `DAY_PROFILE` in `consumption.py`.
3. **Supply:** from the detected supply events, set your real `start_hour`, `duration_h` and `inflow_lpm`.
4. **Wi-Fi and 4G:** from the two devices, measure outages per day and their average length, and update `LINK_PROFILES`.
5. **Report the sim-to-real gap honestly:** compare simulated and real readings, for example the distribution of hourly level drops. That comparison is a results section in itself.

## Simulator layout (`khazzan/simulator/`)

```
pyproject.toml    makes the package installable: pip install -e simulator
khazzan_sim/
  config.py       house / tank / supply / sensor / link settings + random house sampler
  consumption.py  usage events and daily profiles
  supply.py       weekly supply schedule -> concrete events
  tank.py         minute-by-minute water balance, faults, tanker
  sensor.py       ultrasonic readings + Wi-Fi/4G link model
  labels.py       forecast targets
  io.py           load_truth / load_readings (reads parquet or csv)
  generate.py     run one house / a whole dataset, write files
  cli.py          command line
scripts/          plot_household.py, baseline_forecast.py
scenarios/        hand-written experiments (JSON)
tests/            pytest checks: water balance, bounds, faults, labels, sensor
```
