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

## Local software setup

Prerequisites: PostgreSQL16 (existing verified deployment uses16.16 and loopback55432), Python3.13 (verified3.13.17), Node>=22.12 (verified26.13.1), npm and Git. No paid service is required. Do not reuse bundled environments or install into global/base Python.

```powershell
cd software/backend
py -3.13 -m venv .venv
& .venv/Scripts/python.exe -m pip install --only-binary=:all: --require-hashes -r requirements.lock
& .venv/Scripts/python.exe -m pip check
```

`requirements.lock` preserves the complete G1 Windows x64/Python3.13 wheel hashes. It is platform-specific; another OS/interpreter requires a separately reviewed lock, not silent pin changes.

Create a **separate application database and restricted role** through the database operator. Never run destructive legacy pytest fixtures against existing records. Do not run initdb/reset an existing cluster. PostgreSQL must remain `127.0.0.1:55432` with SCRAM. Keep `DATABASE_URL` and a securely generated `JWT_SECRET` (>=32 characters) private; use the blank backend `.env.example`. Never print or commit either. Export DATABASE_URL privately for migration/bootstrap tools (which deliberately do not load .env).

```powershell
# Identity check only, using privately configured DATABASE_URL:
& .venv/Scripts/python.exe tools/migrate_release.py --expected-database YOUR_DATABASE --expected-role YOUR_RESTRICTED_ROLE
# After reviewing identity, backup and migration approval, add --apply.
# 0004 passed isolated runtime validation; migrating any real-data database still requires its own backup/approval.
& .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Scheduler/replay/model loading default off; explicitly retain `SCHEDULER_ENABLED=false`, `LIVE_REPLAY_ENABLED=false`, `MODEL_LOADING_ENABLED=false`, `LLM_PROVIDER=mock`, `EMBEDDING_PROVIDER=hashing`. No pickle/model binaries are shipped. Mock AI answers are not validated predictions or leak diagnosis. Synthetic ML evaluation is not field validation.

```powershell
cd ../frontend
npm ci --ignore-scripts
npm run dev
```

Dashboard: **http://127.0.0.1:5174**. API health: **http://127.0.0.1:8000/api/v1/health**; OpenAPI: `/docs`. Set CORS to the exact frontend origin. Use Ctrl+C for these foreground services; stop PostgreSQL only through its owned-instance operator procedure.

Register an ordinary user first. First Admin is an explicit operator-only bootstrap, never public registration:

```powershell
& .venv/Scripts/python.exe tools/bootstrap_admin.py --email ACCOUNT_EMAIL --expected-database YOUR_DATABASE
# Reviewed dry-run, existing ordinary account, migration0004 and no existing Admin required.
# Add --apply only for the explicit approved first administrator.
```

See [device deployment](docs/DEVICE_DEPLOYMENT.md) for owner-bound provisioning and pending geometry.

## Builds and focused checks

```powershell
# From repository root, existing official PlatformIO installation:
python -m platformio run -e khazzan_data_collection
# From software/frontend:
npm run build
node tests/readiness.mjs
node tests/render.mjs
node tests/tank.mjs
node tests/tank-integration.mjs
# From software/backend, isolated synthetic fixtures only:
& .venv/Scripts/python.exe -I -B tools/verify_management.py
& .venv/Scripts/python.exe -I -B tools/verify_field_contract.py
```

No upload is part of these commands. Preserve historical device firmware until supervised upload approval. Build artifacts/dependencies are excluded from Git.

## Hosting and field limitations

Vercel project root is `software/frontend`; build `npm run build`, output `dist`. SPA routes are included. Configure **real public HTTPS API origin** as `VITE_API_BASE_URL`, without `/api/v1`. Do not use the documentation `.example` origin, localhost, tokens or database values in a public bundle. See [deployment readiness](docs/DEPLOYMENT_READINESS.md).

Khaled geometry is provisional: vertical cylinder,2000 mm assumed usable height,1070 mm internal diameter,160 mm gap,1798.404714 L. Full-water160 mm may lie in an unverified blind zone. Malik geometry remains **PENDING_CONFIGURATION**; no fake height, volume or percentage is created. Water-surface accuracy, minimum/maximum sensor range, outdoor power, condensation and solar reliability are **not validated** by the flat-wall tests or a successful build.

## Supervised field handoff

Both devices use the same audited `khazzan_data_collection` source, with independent SD identities/tokens. [Exact supervised instructions](docs/SUPERVISED_FLASHING.md) and [firmware audit](docs/FIRMWARE_PREDEPLOY_AUDIT.md). No new flash, physical/TLS test, backend deployment or existing-database migration was performed. Devices on different networks require a reachable public HTTPS API; current localhost runtime is not that endpoint.
