# Offline-first collector

Select `khazzan_data_collection`; default esp32dev remains unchanged and samples every two seconds. Collector source lives in diagnostics/data_collection and uses the existing shared acquisition/calibration implementation.

Sampling starts immediately after initialization, then every300000ms. `sample_interval_ms` can be configured on SD (2000..86400000ms). No network configuration is required for RTC/SD acquisition.

SD root configuration `/khazzan_network.json` fields: ssid, wifi_password, backend_base_url, device_uid, device_token, allow_http_lan, sample_interval_ms. The tracked example has blank identity/network strings and false HTTP opt-in. Do not commit filled values. HTTPS requires `/khazzan_ca.pem`; no insecure TLS fallback. Plain HTTP requires explicit private-LAN opt-in and does not encrypt tokens.

API contract already implemented: POST /api/v1/devices/readings, X-Device-Token, body device_uid and readings[{ts,distance_mm}]. Send corrected cm*10, with explicit +03:00 timestamp, without applying calibration again. Backend accepts 0..5000mm; invalid/unrepresentable readings remain local, never clamped. No tank volume calculation is added here.

CSV is durable pending storage. `.route` binds an endpoint/device identity hash; `.cur` stores dual CRC-checked checkpoints. Advance only after accepted/duplicate acknowledgement and verified checkpoint persistence. Unconfigured files are UNBOUND_LOCAL_ONLY, not automatically reassigned later. Historical diagnostic/calibration files are not uploaded. Do not delete files to recover connectivity.

Delivery, retry, cursor recovery and power-loss durability are implemented/inspected but not physically verified end-to-end. Deployment must independently review power and wiring; compilation is not electrical validation.
