# Field integration readiness — 4 December2026

**RELEASE CANDIDATE. Application0004 validation PASSED; real field/network deployment remains BLOCKED. No main merge.**

Verified application source commit: `60d472dc8bec4fa2a7969c13f7b5af50f3524103`. This documentation update does not change firmware/application code.

| Gate | Actual result |
|---|---|
| PostgreSQL0003→0004 / preservation / constraints / concurrency / ownership / pending geometry / ingestion | **43/43 PASS**, real PostgreSQL16.16, isolated synthetic database; [assertions](verification/POSTGRESQL_0004_RESULTS.json) |
| Authenticated browser/HTTP integration | **22/22 PASS**, actual browser/API; [observations and limitations](verification/BROWSER_0004_RESULTS.json) |
| Latest-reading regression | PASS: latest70%,700L,700mm shown in Arabic/English, not median60% |
| Ingestion/replay | PASS:5 accepted, repeat5 duplicates,0 rejected for valid synthetic batch; five history points persisted |
| Source preservation |97 application files still match tested published source; approved UI unchanged |
| Earlier software checks, not repeated |51 management +47 contract +63 frontend PASS; TypeScript/Vite build PASS |
| Earlier firmware build, not repeated |`khazzan_data_collection` PASS; RAM50,684/327,680 bytes; Flash1,024,237/1,310,720 bytes |
| Calibration |210 historical flat-wall samples retained; frozen+2.274955cm; independent MAE0.332672cm; no refit or new calibration tests |
| Both physical device flashes in current sprint |**NOT_RUN**; supervised commands prepared, not executed |
| Genuine SD-first→HTTPS→API→dashboard reading |**NOT_RUN / BLOCKED** until public HTTPS API, real provisioning and supervised field evidence |
| Khaled |Provisional cylinder2000mm high/1070mm diameter/gap160mm;1798.404714L. Full160mm may be blind zone; empty2160mm outside calibration evidence |
| Malik |**PENDING_CONFIGURATION**; no invented dimensions or percentage/volume; independent UID/template ready |
| RTC/SD |Historical physical RTC/CSV row readback PASS; current-device time, battery retention, card integrity and power-loss behavior require physical verification |
| HTTPS/Wi-Fi |CA/hostname verification and retry logic inspected; actual hosted certificate/handshake/reconnect **NOT_RUN** |
| Existing databases |No migration/provisioning against real-data DB. Validation records are isolated; full post-run existing-database hash audit remains pending |
| Runtime cleanup |Older windows closed before final cleanup; narrow p3/p4 SCRAM HBA rules remain at recorded hash. Resume made no HBA change. Current synthetic session intentionally bounded to1h; original PostgreSQL retained |
| AI |Scheduler/replay/model loading disabled; mock LLM/hash embeddings; no inference/training or validated field predictions |

## Browser evidence boundary

Registration, Admin provisioning/pending display, measured-geometry binding, profile, customer activation, owner dashboard/history, role-denied Admin page and protected logout were observed. Browser tools mask one-time secrets: one UI-provisioned device remains configured/unactivated; a separate private API-provisioned synthetic companion was bound/activated in the browser and used for ingestion. Do not claim a single UI token was extracted. No real device credentials were generated.

## Deployment blockers and next actions

1. Provide a persistent **public HTTPS API** reachable from different device networks, with trusted chain/hostname and private PostgreSQL access. GitHub/Vercel frontend alone does not host ingestion. No public backend deployed and no firewall changed.
2. Provision independent real owner/device identities, confirm Khaled geometry/blind zone and measure Malik geometry (or retain pending configuration). Never use synthetic accounts/tokens on physical devices.
3. Back up existing SD contents; privately fill per-device network JSON and trusted CA. Preserve original CSV/route/cursor files; unbound historical CSV requires explicit reviewed import.
4. Follow [supervised flashing](docs/SUPERVISED_FLASHING.md) only after per-board USB-only/power/port approval. No auto-flash or RTC adjustment.
5. Capture actual valid echo+RTC+SD row/readback, verified HTTPS ACK and exact matching owner dashboard record. Then test offline/reconnect, power loss, card-full conditions and water-surface accuracy separately.

Firmware limitations:2–600cm is an engineering plausibility envelope, not verified Y3.0 range. Calibration only tested flat walls30–100cm; water surfaces,160mm blind zone and solar reliability unverified. Geometry-rejected/API401 rows retain queue progress and may block that file pending resolution. Timestamp dedup prevents inserts but does not compare conflicting duplicate payload equality. Repeated retries use bounded backoff, not a finite total-attempt cap. See [firmware audit](docs/FIRMWARE_PREDEPLOY_AUDIT.md).

Rollback: original local source/evidence and main/team branches preserved; no new flash occurred. Do not automatically downgrade/delete DB records; migration downgrade intentionally fails closed.

## UI cycle follow-up — 4 December 2026

TypeScript/build PASS; 63 existing pure frontend checks PASS. Layout/navigation fixes and documentation index added; backend and firmware unchanged. Prior 43/43 PostgreSQL and 22/22 browser/HTTP evidence belongs to the earlier tested release source, not a new full runtime run. [Scope and limitations](docs/UI_CYCLE_REVIEW_2026-12-04.md).
