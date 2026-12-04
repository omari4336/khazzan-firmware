# Explicit historical unbound CSV V2 import

Never change firmware `.route` or `.cur` to force an unbound file onto a device. Copy the original immutable CSV to a separate operator evidence location; preserve its original SHA-256 and physical device provenance. Calibration/diagnostic datasets are **not** genuine water-consumption data and must not be imported into real accounts.

Use `software/backend/tools/import_csv_v2.py`. Dry-run default; no network during dry-run. Requires exact header, explicit trusted source→UID mapping, expected SHA256, approved timezone-aware time window, OK sensor+RTC status, finite numeric values, ECHO formula and exactly-once frozen offset. Rejects malformed/duplicate source timestamps or double correction. Invalid status rows remain in original evidence and are counted as skipped, never converted to zero.

```powershell
python tools/import_csv_v2.py PATH_TO_COPIED_CSV --expected-sha256 REVIEWED_SHA256 --device-uid ACTUAL_UID --from "2026-12-04T00:00:00+03:00" --until "2026-12-05T00:00:00+03:00"
```

Review the dry-run, device owner, geometry, source history and timezone. For an explicitly approved real-data import, supply the device token privately through `KHAZZAN_DEVICE_TOKEN`, add `--api-origin https://ACTUAL_VERIFIED_HOST --apply --confirm-device-mapping`. Tokens never appear in arguments/reports. HTTPS validation remains enabled, redirects are refused and response size is bounded. Stops on any non-acknowledged row; accepted prefix may persist. Re-running the immutable source/time/device mapping relies on database timestamp deduplication. No original CSV is modified and its hash is rechecked during/after import.

No actual historical import or network request was executed in this sprint. Confirm source timestamps were never used for another event; existing duplicate ACK does not compare payload equality (see measurement contract).
