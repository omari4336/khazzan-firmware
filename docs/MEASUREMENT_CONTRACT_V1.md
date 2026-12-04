# Measurement transport contract V1

`POST /api/v1/devices/readings`, header `X-Device-Token` (device secret, not user JWT):

```json
{"device_uid":"DOCUMENTATION-ONLY","readings":[{"ts":"2026-12-04T13:00:00+03:00","distance_mm":660.0}]}
```

The example is not a captured reading. API accepted shape is unchanged: readings contain timestamp, already-corrected distance_mm and optional rssi/battery_mv. Firmware sends no invented telemetry and does not send extra raw/status/schema fields that the backend does not persist. Full raw/echo/status/calibration evidence remains in original CSV V2.

- Acquisition unchanged:25 µs TRIG GPIO5, interrupt ECHO GPIO18,70 ms window. Driver raw engineering validity2–600 cm is a pre-existing software plausibility bound, **not a verified Y3.0 specification**.
- One frozen correction: `raw_cm + 2.274955`; transport converts stored corrected cm×10. Backend/importer do not add it again.
- Shared transport engineering envelope0–6022.74955 mm = (600+2.274955)×10. Previously backend/transport limited5000 while driver could produce larger valid values. Both source constants now agree. This widening is source compatibility, not new sensor/calibration validation. Corrected readings also must lie between configured gap and gap+usable height, inclusive.
- Out-of-geometry values are explicitly rejected, never clamped to full/empty. Pure conversion raises ValueError and ingestion returns a counted rejection/error. Invalid capture/RTC records remain on SD, with blank distances as appropriate; no fake API values.
- Historical calibration references are300–1000 mm stationary flat-wall only. Distances outside that span and **all water surfaces** are unvalidated. In particular Khaled160 mm full distance requires physical blind-zone validation; height2160 mm empty distance exceeds calibration evidence. Numerical acceptance does not establish physical support.
- DS3231 stores Amman calendar fields, not timezone. CSV timestamp is local naive; delivery/import explicitly adds+03:00; backend normalizes UTC. No build-time clock reset/NTP inference. Invalid/nonunique RTC rows stay local.
- Idempotency key is `(device_id,ts)`. Firmware retries immutable payload/timestamp; server does not overwrite existing row. Existing API reports duplicate on timestamp collision; it does not currently prove conflicting duplicate payload equality. Never retarget/import different events onto an existing timestamp identity. This is a documented remaining integrity-hardening task.
- ACK is HTTP200, rejected0, errors[], and exactly accepted1/duplicates0 or accepted0/duplicates1. Other results do not advance durable checkpoint.
- CSV V2 header unchanged. `kc2_*.csv` is the collector queue; `.route` binds endpoint+UID; `.cur` has two CRC checkpoints. No record deletion/SD format. Backend failure preserves local logging; one blocked pending row can block that file until resolved.
- RC fixes backend's misleading latest-reading median: current status now uses actual newest timestamp, averaging only simultaneous group readings. History raw/hourly aggregation is unchanged. No new temporal smoothing/filtering is introduced.
