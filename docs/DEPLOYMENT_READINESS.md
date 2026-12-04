# Deployment boundary

Frontend: existing React/Vite app; Vercel root `software/frontend`, `npm ci --ignore-scripts`, `npm run build`, output `dist`; `vercel.json` handles SPA routing. Public build requires real HTTPS `VITE_API_BASE_URL` for API calls. No secret belongs in VITE_ variables. Empty public API configuration may build a static shell, but API calls fail closed; that is not a live deployment.

Backend remains a persistent FastAPI service, not migrated to Vercel Functions. PostgreSQL uses persistent network/database resources; scheduler, SSE/chat streaming, large ML dependencies, filesystem/model paths and process lifetime need separate serverless compatibility work. Do not upload this Python backend blindly as frontend assets or claim a Vercel subscription supplies PostgreSQL/API hosting. No hosting service purchased or deployed.

For LAN: choose the interface actually shared with ESP32, approve limited API exposure/firewall scope and HTTPS trust. Do not expose PostgreSQL. Current local test API is loopback-only and cannot receive real ESP32 traffic. Current laptop has two private Wi-Fi addresses; reachability/interface remains an operator gate.

Release0004 pending-inventory migration and changed ingestion/latest-query behavior require a new isolated PostgreSQL runtime validation before applying to any existing real-data database. Historical0003 concurrency proof is preserved separately and does not claim0004 execution. Preserve backups and perform operator-reviewed migration; downgrade intentionally fails closed rather than dropping audit/inventory records.

Real field acceptance requires device-specific credentials, measured geometry or explicit pending state, trusted reachable backend, SD-first row/ACK verification, correct owner dashboard, reconnect/power-loss/TLS behavior and physical water-surface accuracy. None is implied by publishing this source branch.
