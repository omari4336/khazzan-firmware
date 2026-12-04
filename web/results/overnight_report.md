# Overnight report — forecasting follow-up and leak detection

Date: 2026-10-27. All steps ran to the end. Nothing in `simulator/` was changed, and no data was deleted.
Commits:

- `2f24b09` Forecast: per-house analysis, strict metrics, live connectivity evaluation
- `59a825b` Leak detection: sweep dataset, 3 detectors, minimum detectable leak
- (this report) Add overnight report

All tests pass: 42 in total (`ml/tests` + `simulator/tests`).

## Short version

- **Forecast.** The model still beats the baseline by about half once rows where the tank is already empty are removed: MAE 11.0 h vs 20.5 h. The worst houses are small families with big tanks.
- **Forecast, connectivity.** Live Wi-Fi and 4G make almost no difference (+0.01 h MAE). The link settings are simulator placeholders, though.
- **Leaks.** LightGBM is the best of the three detectors. It finds 55% of test leaks at about 1 false alarm per house-week.
  - **Minimum detectable leak: 45 L/h for LightGBM and Isolation Forest, 60 L/h for CUSUM.** In mm/h, LightGBM needs ≥ 8 mm/h and Isolation Forest ≥ 16 mm/h.
  - Small leaks (≤ 12 L/h) are mostly missed, unless they last 3 days.
- **Leaks, scenario replay.** On the replay of your planned experiment, LightGBM caught the 3 L/h and 30 L/h night leaks and missed the 10 L/h one. With a single replay, this is luck as much as skill (see section 5).

---

## 1. What was done, and the decisions I made on my own

### Part A — forecasting

1. **A1, worst houses** (`ml/forecast_per_house.py`).
   - Computed per-house MAE of `forecast_lgbm_best` on the 49 test houses that have rows.
   - Joined it with the setup from `meta.json` and `dataset_index.csv`, and computed a Spearman correlation for each property.
   - *Decision:* I added a few explanatory columns: `days_of_storage` (capacity ÷ daily use), the house's mean target, rows per house and % empty rows. These are used only to explain errors, never as features.
2. **A2, strict metrics** (`ml/evaluate.py`).
   - `forecast_metrics.csv` now has a `rows` column: `all` or `excl_empty`.
   - *Decision:* "empty" means truth `is_empty` OR target < 1 h.
   - To make this possible, `is_empty` was added to the evaluation-only truth columns, and the feature caches were rebuilt.
3. **A3, live connectivity** (`ml/features.py` with `live=True`, plus `ml/evaluate_live.py`).
   - Row t now uses only readings with `received_at <= t`. Lost readings are missing in every condition.
   - *Decision:* "ideal" = Wi-Fi readings by timestamp (late uploads already present), as before.
   - *Decision:* I added a 4th condition, `ideal_4g`. This separates "different link/samples" from "late data".
   - *Implementation:* only the hours with a reading still in flight are recomputed, so the result is exact but fast. A test checks that a live row never sees a reading that arrives later.
   - *Decision:* all conditions are compared on exactly the same (house, hour) rows.

### Part B — leak detection

4. **B1, sweep dataset** (`ml/make_leak_sweep.py`).
   - Houses come from `sample_household`. Their faults are replaced by 4 leaks each, and each house is written with `khazzan_sim.generate.write_household` (parquet, Wi-Fi + 4G).
   - Sizes are balanced: 80 leaks per size in train, 20 per size in test.
   - *Decision:* durations are balanced too (160 and 40 per duration), and the order of leaks in time is shuffled.
   - Supply and tanker settings are kept as sampled.
   - IDs are `lktr_*` (seed 11) and `lkte_*` (seed 1111). No ID overlap was checked and confirmed.
5. **B2, features** (`ml/leak_features.py`, 65 features).
   - Everything requested is included: drops, minimum 30-min drop rate, fraction of falling steps, 3/6/12/24 h windows, 01:00–05:00 night rates, hours of continuous falling, noise, litres_per_mm, and mm/h plus L/h versions.
   - *Decision:* I added least-squares slopes, the 10th percentile of the 30-min drop rate (the "floor" of the drain) and hour of day.
   - *Decision:* a refill = the cleaned level rising > 10 mm within 30 min. The refill and the next hour are masked.
   - *Decision:* an hour is excluded if supply or a tanker was on **at any moment of that hour**. The first 48 h of each house are also dropped.
     - Excluded hours have no score and break alarm runs, so the detector is paused while water comes in.
     - About 17% of hours are excluded.
   - *Decision:* the label is `leak_active` at the end of the hour. `leak_rate_lph` and `is_empty` are kept for evaluation only.
   - *Decision:* the scenario house has 1-minute readings. These are thinned to every 5th reading, so the noise matches training.
6. **B3, detectors** (`ml/leak_detectors.py`, `ml/train_leak.py`).
   - 170 training houses and 30 validation houses (15%).
   - **CUSUM** runs on the hourly minimum 30-min drop rate.
     - The reference value k comes from leak-free training hours. The quantile used for k (0.5–0.9) was picked on validation, giving q = 0.6 and k = −2 mm/h.
     - The sum resets at excluded hours.
   - **Isolation Forest**: 300 trees, trained on 150k leak-free usable training hours. NaN values are filled with training medians.
   - **LightGBM**: binary objective, `scale_pos_weight` = 13.7, early stopping on validation average precision. It stopped at 198 trees.
   - **Tuning:** K ∈ {1, 2, 3, 4, 6} × 60 thresholds, all on the validation houses. The rule: best detection rate with ≤ 1 false alarm per house-week (ties go to the shorter delay). The values are then frozen in `models/leak_<detector>.json`.
     - *Decision:* LightGBM early-stops on the **same** validation houses used for threshold tuning. The spec gives only one validation set, so I used it for both. This may make the validation numbers slightly optimistic, but the test numbers are not affected.
   - *Decision:* a house-week = **usable** hours ÷ 168. This is stricter than calendar weeks.
7. **B4, evaluation** (`ml/evaluate_leak.py`).
   - "Detected" = an alarm **starts** between the leak start and 2 h after the leak end.
   - *Decision:* only **observable** leaks are scored: at least one usable hour with the leak on and the tank not empty. That is 183 of 200 test leaks; the rest happened entirely during supply or while the tank was empty.
   - *Decision:* minimum detectable leak = the smallest size where that size **and every larger size** reach ≥ 80%.
   - mm/h results are grouped into bins (0.25, 0.5, 1, 2, 4, 8, 16, 32 mm/h); bins with fewer than 5 leaks are not shown.
   - *Decision:* the "best detector" for the live runs and the scenario was chosen by **validation** score (LightGBM), not by test score.
   - The scenario was generated with the simulator CLI into `data/scenarios/` (it did not exist yet).

### Problems found and fixed tonight

- **Guard bug.** The training guard only refused folders containing `sim_test` or `real`, so `data/sim_leak_test` would have been accepted.
  - It now refuses any folder named like `*_test`.
  - The guard tests now check the actual refusal message. Before, the old test passed for the wrong reason: a different `ValueError` was raised.
  - No model was trained on test data. That accidental run wrote only to a pytest temp folder and crashed.
- **dtype bug.** One leak feature (`drop_frac_1h`) was stored as an object column, which crashed LightGBM. It is now a float column, and the features were rebuilt and every detector retrained.
- **Windows multiprocessing.** A first parallel run from an inline script looped while spawning workers. It was stopped, and the parallel code now runs from script files.

---

## 2. Part A results

### Strict metrics (forecast_lgbm_best, 49 test houses)

MAE / median absolute error in hours.

| Rows | Horizon | n | LightGBM | Naive baseline |
|---|---|---|---|---|
| all | overall | 72,064 | **9.85 / 6.62** | 18.36 / 10.11 |
| all | 0–24 h | 17,040 | **2.23 / 0.59** | 2.79 / 1.23 |
| all | 24–72 h | 23,572 | **9.24 / 7.00** | 18.94 / 10.28 |
| all | 72–168 h | 31,452 | **14.45 / 11.91** | 26.36 / 20.95 |
| excl. empty | overall | 64,180 | **11.05 / 7.96** | 20.53 / 12.39 |
| excl. empty | 0–24 h | 9,156 | **4.02 / 2.90** | 4.57 / 3.23 |
| excl. empty | 24–72 h | 23,572 | **9.24 / 7.00** | 18.94 / 10.28 |
| excl. empty | 72–168 h | 31,452 | **14.45 / 11.91** | 26.36 / 20.95 |

| Alert "runs out before next supply" | Precision | Recall | F1 |
|---|---|---|---|
| LightGBM, all rows | 0.945 | 0.927 | **0.936** |
| Baseline, all rows | 0.935 | 0.827 | 0.878 |
| LightGBM, excl. empty | 0.932 | 0.910 | **0.921** |
| Baseline, excl. empty | 0.917 | 0.788 | 0.848 |

Removing the already-empty rows mainly hurts the 0–24 h bucket: model MAE goes from 2.2 h to 4.0 h. In that bucket, the model's lead over the baseline shrinks from 0.6 h to 0.5 h. The longer buckets do not change.

### Worst-house findings

Per-house MAE ranges from 2.6 h to 43.7 h (median 9.6 h).

| Property | Worst 10 (median) | Other 39 (median) | Spearman ρ with MAE |
|---|---|---|---|
| days of storage (capacity ÷ daily use) | 11.1 | 6.3 | **+0.84** |
| % time empty | 0.0 | 6.5 | −0.70 |
| capacity (L) | 4000 | 3000 | +0.59 |
| tanker orders | 0 | 3 | −0.53 |
| people | 2.5 | 6 | −0.44 |
| use (L/day) | 317 | 529 | −0.43 |
| supply days/week, duration, inflow, leaks, faults | ≈ same | ≈ same | \|ρ\| ≤ 0.22 |

**Explanation.** The worst houses are small families with large tanks, so a full tank lasts 10–17 days.

- Their tank almost never falls below 168 h of water. Only a few hours per week, just before the next supply, make it into the dataset (median 709 rows vs 1,759).
- Those rows have true values close to 168 h, the far end of the range. The model pulls far forecasts toward the middle: it under-predicts te_003 by 44 h on average.
- Houses that often run empty are easy, because many of their rows are close to 0 h.

Faults and leaks do **not** explain the errors.

### Ideal vs live Wi-Fi vs live 4G (LightGBM, same rows)

| Condition | Overall MAE | 0–24 h | 24–72 h | 72–168 h | Alert F1 | Rows affected by late data |
|---|---|---|---|---|---|---|
| ideal (Wi-Fi, by timestamp) | 9.854 | 2.226 | 9.237 | 14.448 | 0.9359 | — |
| live Wi-Fi | 9.861 | 2.237 | 9.246 | 14.452 | 0.9357 | 1.66% |
| ideal 4G | 9.857 | 2.228 | 9.242 | 14.452 | 0.9360 | — |
| live 4G | 9.857 | 2.228 | 9.242 | 14.452 | 0.9360 | 0.16% |

Late data costs at most 0.01 h of MAE. Store-and-forward plus the 24–168 h windows make the forecast robust to short outages.

**Important:** the Wi-Fi and 4G link settings (0.4 outages/day of about 60 min for Wi-Fi; 0.2/day of about 15 min for 4G) are **placeholders** in the simulator. Repeat this with the outage numbers measured on your two real devices before drawing a conclusion for the report.

---

## 3. Part B results (50 test houses, 183 observable leaks)

Thresholds and K were frozen on validation houses; the validation false-alarm rate was ≤ 1 per house-week for every detector.

### Event level and hour level

| Detector | K | Detection rate | Median delay | False alarms / house-week (test) | Hour precision | Hour recall | Hour F1 | PR-AUC |
|---|---|---|---|---|---|---|---|---|
| CUSUM | 2 | 0.393 | 8.7 h | 1.20 | 0.117 | 0.506 | 0.190 | 0.194 |
| Isolation Forest | 1 | 0.388 | 6.7 h | 1.33 | 0.450 | 0.287 | 0.350 | 0.356 |
| **LightGBM** | 1 | **0.546** | **6.1 h** | **1.13** | **0.573** | 0.446 | **0.501** | **0.504** |

On validation, the detection rates were 0.375, 0.394 and 0.558 at 0.97, 0.98 and 0.90 false alarms per house-week. On test, every detector is slightly **above** the 1-per-week budget (1.13–1.33). With only 30 validation houses, the threshold is a little optimistic.

### Detection rate by leak size (L/h)

| L/h | 1 | 2 | 3 | 5 | 8 | 12 | 20 | 30 | 45 | 60 |
|---|---|---|---|---|---|---|---|---|---|---|
| CUSUM | .28 | .22 | .33 | .32 | .24 | .20 | .39 | .61 | .55 | .82 |
| Isolation Forest | .17 | .17 | .28 | .16 | .29 | .20 | .44 | .44 | .80 | .94 |
| LightGBM | .22 | .28 | .44 | .32 | .41 | .55 | .72 | .72 | .80 | 1.00 |

LightGBM by duration: 3 h → 15%, 6 h → 36%, 12 h → 47%, 24 h → 69%, 72 h → 97%. Long leaks are found; short small ones are not.

### Minimum detectable leak (≥ 80% for that size and every larger size)

| Detector | L/h | mm/h | Test false alarms / house-week |
|---|---|---|---|
| CUSUM | 60 | not reached (best bin 71%) | 1.20 |
| Isolation Forest | 45 | ≥ 16 | 1.33 |
| **LightGBM** | **45** | **≥ 8** | 1.13 |

The test false-alarm rate is slightly above 1, so strictly these sizes hold "at ≈ 1.1–1.3 false alarms per house-week".

mm/h is the fairer unit: the same L/h is a large level drop in a 1,000 L tank and a tiny one in an 8,000 L group.

### Live mode (LightGBM)

| Condition | Detection | Median delay | False alarms / house-week | Hour F1 |
|---|---|---|---|---|
| ideal Wi-Fi | 0.546 | 6.1 h | 1.13 | 0.501 |
| live Wi-Fi | 0.546 | 6.1 h | 1.17 | 0.500 |
| ideal 4G | 0.546 | 6.4 h | 1.12 | 0.505 |
| live 4G | 0.546 | 6.4 h | 1.12 | 0.505 |

The connectivity effect is negligible here as well, with the same placeholder caveat.

### my_house_leak_test (replay of your planned experiment: 8,000 L group, 3 h night leaks)

| Leak | mm/h | CUSUM | Isolation Forest | LightGBM |
|---|---|---|---|---|
| 10 L/h, 4 Nov 02:00 | 1.6 | missed | missed | missed |
| 3 L/h, 6 Nov 02:00 | 0.5 | missed | missed | **caught** (3 h after start) |
| 30 L/h, 10 Nov 02:00 | 4.9 | missed | missed | **caught** (3 h after start) |
| False alarms in 14 days | | 0 | 6 | 0 |

LightGBM raises its alarms at 05:00, when the 01:00–05:00 night window is complete. The night-slope features are the strongest LightGBM features: about 20% of the gain in L/h and mm/h combined.

---

## 4. Figures created tonight

- `results/forecast_worst_houses.png` — per-house forecast MAE (worst 10 in red) next to the baseline. It also shows MAE vs days of storage (ρ = +0.84) and vs % time empty (ρ = −0.70).
- `results/forecast_error_by_horizon.png` (updated) — model vs baseline MAE per horizon, for all rows and with empty-tank rows excluded.
- `results/forecast_live_vs_ideal.png` — LightGBM MAE per horizon and alert F1 for ideal / live Wi-Fi / ideal 4G / live 4G. The bars are almost identical.
- `results/leak_detection_vs_size.png` — **the key plot**: detection rate vs leak size in L/h for the 3 detectors, with the 80% line.
- `results/leak_detection_vs_mmph.png` — detection rate vs level drop in mm/h (accounts for tank size). LightGBM passes 80% from about 10 mm/h.
- `results/leak_detection_vs_duration.png` — detection rate vs leak duration. Leaks of 72 h are almost always found by LightGBM; leaks of 3 h rarely.
- Re-saved by `evaluate.py` with the same content: `forecast_pred_vs_true.png`, `feature_importance.png`.

Tables:

- `forecast_metrics.csv`
- `forecast_per_house.csv`
- `forecast_per_house_correlations.csv`
- `forecast_live_vs_ideal.csv`
- `leak_metrics.csv`
- `leak_detection_by_group.csv`
- `leak_validation_tuning.csv`
- `leak_scenario_my_house.csv`

Models (not in git):

- `models/leak_cusum|iforest|lightgbm.pkl`
- `models/leak_*.json`, with the frozen thresholds, K, and the train/validation house lists

---

## 5. Suspicious points, failures, next steps

**Nothing looks too good.** No result points to leakage.

- Leak PR-AUC is at most 0.50, and forecast errors grow with the horizon.
- Tests confirm the following:
  - no look-ahead (including the live mode and the 8-day live look-back);
  - no truth columns among the features;
  - no train/test house overlap;
  - thresholds tuned only on validation houses;
  - the guard rejects test folders.

**Points to read carefully:**

- **Chance floor.** Even 1–2 L/h leaks (below sensor noise) show 17–28% "detection". With about 1 false alarm per week, a random alarm falls inside a leak window (up to 72 h + 2 h) by chance. A rough estimate of that chance floor is about 15% averaged over the durations, and about 35–40% for 72 h leaks. Only rates well above this floor mean real detection.
- **The scenario result is one replay.** Catching 3 L/h but missing 10 L/h means the night of 4 Nov probably had household use (e.g. a toilet flush) that hid the leak, and 3 L/h was partly luck. Don't quote "3 L/h detected" without replaying several seeds.
- **Test false alarms are 13–33% above the validation value**, because the validation set has only 30 houses.
- **CUSUM's hour precision (0.12) is poor**: it stays in alarm for long stretches once triggered.

**Failed or skipped:** nothing was skipped. The two bugs above (guard and dtype) were fixed and every affected step was re-run.

**3 most useful next steps:**

1. **Accumulate evidence across nights.** A 3–12 L/h leak that lasts days shows up as the same small night drop night after night. Add features such as "night slope over the last 3 nights" and "this night vs this house's normal night". Also consider an alarm that needs 2 nights in a row. This is the most promising way to push the minimum detectable leak below 45 L/h.
2. **Calibrate with real data before the final numbers.**
   - Measure the sensor noise (bucket test) and the real Wi-Fi/4G outages, then update the simulator settings and re-run both pipelines.
   - Replay `my_house_leak_test` with about 20 seeds to get a detection *probability* for 3, 10 and 30 L/h before the real experiment.
3. **Fix the forecast's long-horizon pull toward the middle.** Train on targets up to about 336 h but still score ≤ 168 h, which removes the cut-off bias behind the worst houses. Or predict a target scaled by days of storage. Also add a quantile (e.g. 20th percentile) model for the "runs out before supply" alert.
