# Field integration release candidate — 2026-12-04

**Overall: RELEASE CANDIDATE. Field deployment and new PostgreSQL0004 validation remain BLOCKED/PENDING, not production approved.**

| Gate | Actual status / evidence |
|---|---|
| Official repository | VERIFIED `omari4336/khazzan-firmware`, push permission; dedicated release branch, no default-branch rewrite |
| Previous team milestone | Preserve parent `542797c9d5813174b40cf9cabd7a4e5b732aaea6` (Dec1 offline milestone, itself based on validated calibration branch); existing unrelated files retained |
| PostgreSQL recovery | Historical recovery complete, correct cluster identity, clean shutdown before the successful Phase3 session |
| PostgreSQL0002→0003 / preservation / concurrency / RBAC | **18/18 PASS**, actual separate test database; not the existing real-data DB |
| Browser integration, pre-RC0003 | PASS registration/Admin/setup/provision/profile/customer activation/history/logout; five synthetic rows accepted, five duplicates. No real device readings used |
| Browser finding | Legacy latest status displayed30-minute median60%/600L with newest timestamp; RC fixes latest-query semantics. New PostgreSQL/browser run for this change **NOT_RUN** |
| Existing management regression on RC | **51/51 PASS**, isolated SQLite only |
| New pending geometry / import / contract / SQL checks | **47/47 PASS**, synthetic fixtures/offline SQL; no claim of real PostgreSQL0004 concurrency |
| Migration0004 | Additive owner-bound pending inventory; PostgreSQL SQL compilation PASS, in-memory lifecycle PASS. Actual PostgreSQL migration, preservation and concurrency **NOT_RUN**; do not migrate existing records until separately validated |
| TypeScript / Vite production build | PASS; dependencies reused locally, no dependencies committed |
| Frontend regression | **63/63 PASS**:31 readiness,8 SSR,16 tank,8 integration |
| Approved UI | Frozen tank/materials/branding/auth/dashboard/CSS hashes unchanged; Admin adds functional pending controls only |
| Firmware collector build | PASS `khazzan_data_collection`; RAM50,684/327,680 bytes15.5%; Flash1,024,237/1,310,720 bytes78.1% |
| Firmware regression | Existing calibration/echo/ACK/timing/CRC static assertions compiled; acquisition and calibration source unchanged; only delivery envelope increased to match frozen corrected maximum |
| Calibration replay |210/210 historical rows preserved/recomputed; independent corrected MAE0.3326722222 cm; no refit/new physical tests |
| Current RC physical upload | **NOT_RUN**, not authorized as part of automatic sprint publishing |
| Khaled geometry | Provisional2000mm×1070mm cylinder,160mm gap,1798.404714 L; five geometry regression points PASS. Blind zone/water surface/full usable height **UNVERIFIED** |
| Malik geometry | **PENDING_CONFIGURATION**, null dimensions, no fake percentage/volume; owner-bound pending workflow implemented; no real account/resource created |
| Real device provisioning | **NOT_RUN**; sanitized independent UIDs/templates only, no real tokens generated |
| API reachability from ESP32 | **BLOCKED**: actual API loopback-only; no selected/verified LAN interface or public HTTPS API |
| End-to-end genuine water reading | **NOT_RUN**; historical offline sensor/RTC/SD capture is not proof of Wi-Fi delivery or water accuracy |
| AI | Archived ML source supplied; scheduler/replay/model loading disabled, mock LLM/hash embeddings. No inference/training/model deserialization. Water-trained forecast/leak performance unverified |
| Public deployment | **NOT_RUN**; no firewall change/public exposure/purchase |

## RC changes and residual risks

- Shared engineering envelope0–6022.74955mm, not a new physical calibration range. Geometry-invalid readings rejected rather than silently clamped. Pure converter now refuses invalid geometry. API endpoint/auth/payload/CSV V2 unchanged.
- Admin pending inventory migration0004 allows no geometry without inventing dimensions. Pending activation fails closed; explicit same-owner geometry binding, code reissue and secure one-time activation preserved. Existing0003 authenticated concurrency proof does not cover new0004 schema until tested.
- Latest status now means newest stored timestamp, no temporal smoothing. Existing raw/hourly history aggregation is preserved.
- Models default disabled; original experimental model loaders/source remain for review. No model artifacts shipped.
- Legacy pytest destructive fixtures now require an explicit disposable-only database name/opt-in. They were **not** run; use focused safe scripts by default.
- CSV importer is dry-run first, validated HTTPS only/no redirects, SHA-checked, explicit ownership/time window, no second correction. Actual import **NOT_RUN**.
- Existing timestamp deduplication preserves records but does not verify conflicting payload equality. Never map different source events onto the same device/timestamp; harden conflict reporting before bulk real-data imports.
- HTTP LAN fallback remains explicitly off. TLS/reconnect/SD power-loss endurance, queue blocked-row recovery and electrical/solar reliability need physical tests. Raw/status/echo are retained in CSV but not persisted by current ingestion schema; sensor-health inference is unavailable.
- No guarantee of full-range sensor support: tested flat-wall references only30–100cm. Khaled160mm full point and2160mm empty point are unverified. UI geometry percentages are mathematical, not field calibration proof.

## Next executable action

Review release diff, then operator-run a **new isolated PostgreSQL0004 validation** using the private existing cluster credentials; preserve real database and all existing Phase3 evidence. Verify the changed latest status/geometry rejection in the actual browser before switching any real device to this RC. After that, choose/approve reachable HTTPS/LAN access, provision two real identities and configure each SD card privately. Keep Malik pending until measured. Require actual SD row→ACK→matching owner dashboard evidence for the first real water reading.

## Rollback

All original local sources, firmware, UI checkpoint and diagnostic evidence remain untouched. GitHub main/team branches remain unchanged. Review/checkout the preceding milestone commit to recover source. Do not automatically downgrade0003/0004 or discard records: downgrade intentionally refuses; restore through reviewed backup/data-preserving procedure. No flash rollback is necessary because no new firmware was uploaded in this sprint.
