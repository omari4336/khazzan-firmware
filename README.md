# Khazzan ESP32 Firmware

**v0.2.0-alpha candidate — Offline Data Collection & Sensor Calibration**
Evidence cutoff: December 1, 2026. Research prototype; not a verified production release.

ESP32-WROOM-32 + JSN-SR20-Y3.0 ultrasonic sensor + DS3231 RTC + SPI MicroSD.

## Firmware environments

- `esp32dev`: preserved consolidated acquisition/RTC/SD firmware, two-second sampling.
- `khazzan_data_collection`: explicitly selected offline-first deployment firmware. First sample immediately after initialization, then every **300 seconds** by default. Local SD collection works without network configuration.
- Historical serial, ultrasonic, RTC, SD, integration and post-solder environments remain separate.

```sh
pio run -e khazzan_data_collection
```

A build/upload and one actual local sensor/RTC/SD row with readback passed on November 30. The default `esp32dev` binary was not thereby physically validated. No upload is performed by these instructions. Use the correct local port only after hardware and power review; no machine-specific ports are introduced by this update.

## Calibration and data integrity

Validated acquisition: GPIO5 TRIG, GPIO18 ECHO through a divider; **25 us trigger, 70 ms interrupt-based observation**, without pulseIn replacement. Raw echo duration/raw distance are preserved; **+2.274955 cm** is added exactly once to valid measurements. Invalid results retain explicit statuses and blank distance fields. No smoothing, clamping or invented tank geometry.

Historical flat-wall calibration: 30/50/71/100 cm; independent validation: 40/60/90 cm; 30 measurements per reference, **210 total**. Frozen-offset independent corrected MAE: **0.332672 cm**. This is positional flat-wall evidence, not full-range calibration or water-consumption training data. See [sanitized results](docs/calibration/README.md).

CSV V2 stores timestamps, echo duration, raw/corrected distances and statuses. The collector creates a new file and verifies its header and each appended row by reopening/readback. RTC is never set automatically. SD is never formatted and existing data is not deleted.

## Verification limits

- VERIFIED: historical calibration/validation; collector build/upload; RTC reading with OSF=0; SD writing and one captured row readback.
- IMPLEMENTED, NOT END-TO-END VERIFIED: Wi-Fi/HTTP delivery, bounded retries and persistent cursor/route handling. Network outages/reboots/power-loss durability still need physical tests.
- PENDING: water-surface accuracy, solar/battery reliability, long-duration deployment and full hardware-to-dashboard delivery.
- Last captured local distance exceeded the existing backend's 5000 mm limit. No clamping or successful delivery is claimed.

[Offline evidence summary](docs/OFFLINE_COLLECTION_EVIDENCE.json) records historic build memory usage and firmware hash. This release preparation does not claim a new build or physical run.

## Network configuration

Copy the [empty example](diagnostics/data_collection/khazzan_network.example.json) to SD root as `/khazzan_network.json`, fill it privately, and use only an actually registered device identity/token. Missing configuration leaves local collection enabled. HTTPS requires a reviewed CA file; explicit trusted-LAN HTTP opt-in is unencrypted. Never commit actual configuration, tokens or CA files.

See [collection guide](docs/OFFLINE_DATA_COLLECTION.md), [CSV V2](docs/CSV_SCHEMA_V2.md), [wiring](docs/wiring.md), [release notes](docs/releases/v0.2.0-alpha.md), and [contribution workflow](CONTRIBUTING.md).
