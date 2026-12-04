# Khazzan | خزّان

ESP32 water-tank monitoring with durable offline acquisition, a FastAPI/PostgreSQL API and a bilingual React dashboard.

**Field integration release candidate — 4 December 2026. Not production certified.**
This branch consolidates verified firmware and the approved `KHAZZAN_UI_V2_APPROVED` visual identity with server-enforced device ownership. See [RELEASE_STATUS.md](RELEASE_STATUS.md) for the exact verification boundary and remaining gates.

## Architecture

```mermaid
flowchart LR
    U[JSN-SR20-Y3.0] --> E[ESP32: interrupt capture]
    R[DS3231: Amman calendar] --> E
    E --> S[MicroSD CSV V2: raw + corrected]
    S --> Q[Persistent route-bound delivery queue]
    Q -->|Wi-Fi + verified HTTPS| A[FastAPI device ingestion]
    A --> P[(PostgreSQL: unique device + timestamp)]
    P --> D[Arabic RTL / English LTR dashboard]
    T[Admin: provision / profiles / activation] --> A
    M[ML + chatbot source: experimental / disabled models] -.-> A
```

GitHub hosts the source, **not the ingestion API**. No ESP32-reachable backend or public HTTPS deployment is established by this release.

## Verified capabilities

- ESP32 Arduino/PlatformIO acquisition: GPIO5 TRIG, GPIO18 ECHO, **25 µs pulse and 70 ms interrupt observation**.
- Frozen calibration `corrected_cm = raw_cm + 2.274955`, once for valid echoes; invalid distances remain blank/NaN with explicit statuses.
- 210 historical stationary flat-wall measurements: 120 calibration (30,50,71,100 cm), 90 independent validation (40,60,90 cm). Independent corrected MAE **0.332672 cm**. [Sanitized measurements](docs/calibration/ALL_210_MEASUREMENTS.csv) are calibration evidence, never real water-consumption training data.
- Historical physical build/upload, RTC reading, SD CSV V2 append and row readback passed. Immediate first sample, then **300 seconds**. This RC's transport-range change built successfully but **was not flashed**.
- Actual isolated PostgreSQL16.16 verification: **18/18 PASS** for migration0002→0003, record preservation, Admin bootstrap, concurrent activation, replay/expiry and authorization.
- **Actual PostgreSQL0004:43/43 PASS** for migration0003→0004 preservation, constraints/transaction integrity, independent-connection concurrent activation, pending geometry, authorization, ingestion/deduplication and newest-reading semantics. [Evidence](verification/POSTGRESQL_0004_RESULTS.json).
- **Actual browser/HTTP:22/22 PASS** on the exact release source: Admin/customer login, provisioning/pending geometry/profile, activation, owner dashboard, Arabic/English history and logout protection. Five synthetic readings accepted, replayed as five duplicates; newest70%/700L displayed instead of median60%. A separate private API fixture was used because browser tooling masks one-time credentials. [Evidence](verification/BROWSER_0004_RESULTS.json). These are isolated synthetic results, **not ESP32 delivery or real water measurements**.
- Approved responsive dashboard, animated SVG tank, authentication, charts, alerts views and capability profiles; missing measurements/telemetry are never fabricated.

## Repository layout

| Path | Responsibility |
|---|---|
| `src/`, `include/`, `platformio.ini` | Consolidated offline ESP32 production firmware |
| `diagnostics/data_collection/` | Explicit `khazzan_data_collection` environment: SD-first Wi-Fi delivery |
| Other `diagnostics/` environments | Preserved hardware diagnostics, independently selected |
| `software/backend/` | FastAPI, SQLAlchemy, Alembic0001–0004, secure device management |
| `software/frontend/` | React/TypeScript/Vite approved UI, Vercel configuration |
| `software/ml/` | Archived experimental training/features source, not executed or validated for field use |
| `software/docs/knowledge/` | Reviewed source knowledge text; indexing is a separate operation |
| `deployment/` | Independent blank network templates and geometry plans |
| `docs/` | Contract, wiring, calibration, deployment and safe import instructions |
| `verification/` | Sanitized test outcomes and software verification evidence |

## Working on the project

- [Documentation index](docs/README.md)
- [Local setup and build commands](docs/LOCAL_DEVELOPMENT.md)
- [UI cycle review](docs/UI_CYCLE_REVIEW_2026-12-04.md)
- [Current verification and remaining gates](RELEASE_STATUS.md)

## Hosting and field limitations

Vercel project root is `software/frontend`; build `npm run build`, output `dist`. SPA routes are included. Configure **real public HTTPS API origin** as `VITE_API_BASE_URL`, without `/api/v1`. Do not use the documentation `.example` origin, localhost, tokens or database values in a public bundle. See [deployment readiness](docs/DEPLOYMENT_READINESS.md).

Khaled geometry is provisional: vertical cylinder,2000 mm assumed usable height,1070 mm internal diameter,160 mm gap,1798.404714 L. Full-water160 mm may lie in an unverified blind zone. Malik geometry remains **PENDING_CONFIGURATION**; no fake height, volume or percentage is created. Water-surface accuracy, minimum/maximum sensor range, outdoor power, condensation and solar reliability are **not validated** by the flat-wall tests or a successful build.

## Supervised field handoff

Both devices use the same audited `khazzan_data_collection` source, with independent SD identities/tokens. [Exact supervised instructions](docs/SUPERVISED_FLASHING.md) and [firmware audit](docs/FIRMWARE_PREDEPLOY_AUDIT.md). No new flash, physical/TLS test, backend deployment or existing-database migration was performed. Devices on different networks require a reachable public HTTPS API; current localhost runtime is not that endpoint.
