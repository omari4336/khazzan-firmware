# Local development and focused checks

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

