# Exact field firmware audit —2026-12-04

Audited source: release commit `60d472dc8bec4fa2a7969c13f7b5af50f3524103`. Both devices use **khazzan_data_collection**, not default esp32dev, serial_test, or post-solder diagnostics. Identity is read from each SD config, not compiled per-board; UID is not automatically derived from MAC. Never exchange cards/config between owners.

## Source-verified

- `platformio.ini`: ESP32 esp32dev/Arduino, espressif32@6.9.0, RTClib2.1.4, C++17. Explicit selector compiles collector main, shared production driver, Delivery and regression assertions. Default esp32dev is offline firmware and samples at a different interval; explicit environment selection is mandatory.
- `src/UltrasonicSensor.cpp`, `include/EchoCapture.h`: GPIO5/18, CHANGE interrupt capture, critical-section snapshot,128-edge buffer,25us requested trigger,70ms window. No pulseIn replacement. Overflow/repeated/incomplete/initial-HIGH sequences become invalid. Interrupt/RTOS timing is not oscilloscope verification.
- `include/UltrasonicSensor.h`/`Calibration.h`: raw echo×0.0343f/2; exactly one+2.274955cm correction after validity checks. Raw and corrected stored separately; invalid distances blank/NaN. No coefficients changed.
- Collector `main.cpp`: immediate first sample, then configured300000ms (not shared driver's2000ms diagnostic constant). RTC21/22; SPI14/19/23/27 at1MHz; SD init format flagfalse. Unique CSV V2 filename, append/flush/close/reopen/byte readback; no existing records overwritten/deleted.
- RTC: OSF, I2C, calendar and progression checks; no automatic adjust. DS3231 fields assumed already Asia/Amman. API adds+03:00; TLS clock subtracts10800 seconds to UTC. NVS monotonic timestamp reservation suppresses delivery on reused/backward RTC. Verify actual time before field use; invalid/future RTC can prevent TLS/API acceptance.
- Delivery: `/api/v1/devices/readings`, X-Device-Token, corrected_cm×10mm, explicit timezone. Shared max6022.74955mm matches backend engineering envelope. Invalid sensor/RTC rows remain local-only; no fake distances or extra unsupported telemetry fields.
- HTTPS: `setCACert` from SD `/khazzan_ca.pem`; no setInsecure; redirects disabled; hostname uses requested URL. Inspected installed framework `ssl_client.cpp` sets MBEDTLS_SSL_VERIFY_REQUIRED with CA, calls mbedtls_ssl_set_hostname and checks verification result. Actual server hostname/chain/expiry/clock/handshake still untested. JSON CA marker check is not certificate validation by itself. No certificate/hostname has been invented.
- Missing Wi-Fi/backend config does not stop local RTC/SD collection. Wi-Fi task on core0, reconnect30s; connection3s/read4s/TLS handshake5s bounds. Persistent CSV outbox route hash binds endpoint+UID; endpoint change does not retarget backlog. Two CRC/generation cursor slots detect torn checkpoints.
- ACK advances cursor only on HTTP200/rejected0/errors[] and accepted1 or duplicate1, followed by verified checkpoint persistence. Lost ACK may replay same immutable timestamp; backend uniqueness prevents extra rows. Backoff per attempt grows to15min, with retries continuing rather than a finite retry count.

## Remaining blockers / field gates

No ESP32-reachable public HTTPS backend, real tokens or trusted server CA are supplied. Devices are on different networks; localhost/LAN-only hosting is insufficient. No physical device is verified to contain this exact RC binary; latest transport-limit change was built but not flashed. Same source can be used independently after supervised approval.

Khaled full160mm may be inside unknown blind zone; empty2160mm exceeds calibration evidence. Malik geometry unmeasured. Flat-wall30–100cm accuracy is not water-surface validation. Neither missing telemetry nor recent API contact establishes battery/SD/sensor health.

API geometry rejection/401 or malformed rows can block progress of that CSV until resolved; there is no automatic quarantine/drop. No backlog/card-full quota; SD corruption/power loss can disable logging. NVS timestamp reservation occurs before SD append; SD failure can consume a timestamp without persistence. FAT writes are not proven crash-atomic. Backend duplicate ACK checks key uniqueness, not equality of conflicting payloads. These limitations require explicit field handling, not silent deletion/clamping.

Preserve all existing CSV/.route/.cur and calibration evidence. UNBOUND_LOCAL_ONLY files never auto-upload after configuration; use reviewed dry-run importer with explicit ownership. Solar, supply/transients, ECHO divider safety, Wi-Fi brownout, RTC battery, waterproofing/condensation and reconnect durability remain physical tests. No flash/COM access or new tests were performed in this audit.
