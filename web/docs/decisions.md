# Decisions (web app)

Choices made where the task left room. Newest phase at the bottom.

## Phase 1: database + device API

1. **Per-reading validation, not per-batch.** A batch with one bad reading (distance outside 0–5000 mm,
   timestamp > 10 min in the future, missing distance) is still accepted; the bad readings are skipped and
   reported as `"rejected": n` plus `"errors": [{"index", "reason"}]` (first 20). Rejecting the whole batch
   would make the ESP32 retry the same bad batch forever. The response keeps the required
   `accepted` / `duplicates` fields.
2. **More than 500 readings → HTTP 422** (the whole request), so the firmware must split its buffer.
3. **Unknown `device_uid`, missing token and wrong token all return the same 401**, so the API does not reveal
   which device IDs exist.
4. **Device tokens are stored as SHA-256**, not bcrypt: they are 256-bit random strings, so a slow hash adds
   nothing except slower uploads. User passwords use bcrypt.
5. **Timestamps without a time zone are treated as UTC.** All `timestamptz` columns are stored in UTC.
6. **`total_capacity_l` and `litres_per_mm` are PostgreSQL generated columns**, so they can never disagree with
   `n_tanks`, `capacity_l_each`, `height_mm`.
7. **`devices.link_type` allows `wifi` and `lte`** (Device B in the proposal is 4G); default `wifi`.
8. Small extra columns beyond the task list: `tank_groups.name`, `predictions.next_supply_at`,
   `alerts.details` (JSON context, e.g. the leak score) — all optional.
9. **Docker Postgres is exposed on host port 5434**, because this machine already runs PostgreSQL 17/18 on
   5432/5433. The image is `pgvector/pgvector:pg16` (PostgreSQL 16 + pgvector for Phase 5).
10. **pgAdmin server password**: `servers.json` pre-configures host, database and user; pgAdmin asks for the DB
    password once (from `.env`). Storing it in a pgpass file inside the container needs extra permission
    work for little gain.
11. **Local testing without Docker** (Docker is not installed on the dev machine): tests run against a real
    PostgreSQL given by `TEST_DATABASE_URL` (default `postgresql+psycopg://postgres@localhost:5544/khazzan_test`,
    a private throw-away cluster). The test database is dropped and rebuilt from the Alembic migrations
    at the start of each run, so "migration runs on a fresh DB" is checked every time.

## Phase 2: user API, auth, demo data

1. **Auth = JWT bearer tokens** (HS256, 7 days by default, `JWT_SECRET` in `.env`), passwords hashed with bcrypt.
   `/docs` has an "Authorize" button that takes the token.
2. **Other users' objects answer 404, not 403**, so IDs of other people's households are not revealed.
3. **History resolution**: raw readings when the requested range is ≤ 24 h, hourly averages (`date_trunc('hour')`)
   for longer ranges. Ranges are `24h | 7d | 30d` or explicit `start` / `end` (max 400 days).
4. **"Latest level" = median of the last 30 minutes of readings**, so a single bad echo never shows on the gauge.
5. **Next supply day is estimated from detected supply events**: each start in the last 4 weeks is projected
   forward in steps of 7 days (weekly water days in Jordan); starts at a weekday/time that repeated in 2+ weeks
   win over one-off events (e.g. a tanker). With no supply history the next supply is unknown and the UI says so.
6. **Demo seed** (`backend/scripts/seed_demo.py`): user `demo@khazzan.app` / `demo1234`, three households
   (Amman: leak going on now + an older leak; Salt: float valve stuck open during the last water day;
   Zarqa: small tank for 8 people, running low, weak Wi-Fi, battery below 3400 mV). Supply weekdays are set
   relative to the day the seed runs, so every run shows the same situations. Readings are inserted with
   `ingest_readings()` — the same function the device endpoint uses — keeping the simulated `received_at`
   delay. The simulator has no radio/battery model, so RSSI and battery voltage are synthetic.
7. **Live replay**: the seed simulates 14 extra days and saves them to `backend/var/demo_replay/*.parquet`;
   with `LIVE_REPLAY_ENABLED=true` a job inserts the readings whose upload time has passed.
8. **Scheduler runs inside the API process** (APScheduler `BackgroundScheduler`). Run uvicorn with one worker,
   otherwise jobs would run once per worker.

## Phase 3: background jobs + ML

1. **The ML code is imported, not copied**: `backend/app/ml_bridge.py` puts `ml/` on `sys.path` and calls
   `features.features_from_readings`, `leak_features.leak_features_from_readings` and the
   `leak_detectors` functions unchanged. Before calling them, DB readings are converted to **Asia/Amman local
   time** (the models use hour of day / weekday, trained on local simulator time) and put on **5-minute slots**
   (median per slot), because real devices do not report exactly on the grid the feature code expects.
2. **Every job takes `now` and only sees readings with `received_at <= now`**, so the same code runs live, in
   the demo seed (history replayed every 6 h) and in the tests.
3. **Forecast**: `models/forecast_lgbm_best.pkl` on the newest hourly feature row, minus the minutes since that
   hour. Missing model → naive baseline (`naive_baseline` feature = volume / use in the last 24 h), logged once.
   `runs_out_before_supply` = now + hours_to_empty < estimated next supply (unknown if no supply history).
4. **Leak detector = `models/leak_lightgbm.pkl`** (best of the three in `results/leak_metrics.csv`). Hours with a
   detected supply event and the first 48 h of data are excluded, as in training. Missing model → night-floor
   rule (quietest night half-hour still falling > 2 mm/h).
5. **App-level leak confirmation: an alert needs 3 consecutive alarm hours** (the tuned detector uses K=1).
   Measured with the `ml/leak_detectors` functions:

   | | detection rate | median delay | false alarms / house-week |
   |---|---|---|---|
   | K=1, validation houses | 0.558 | 4.0 h | 0.91 |
   | **K=3, validation houses (chosen)** | **0.442** | **6.3 h** | **0.25** |
   | K=1, test houses | 0.546 | 6.1 h | 1.13 |
   | K=3, test houses | 0.443 | 10.3 h | 0.30 |

   Chosen on the validation houses; the test numbers are reported only. Rationale: a household app that cries
   "leak" about once a week gets ignored; ~1 false alarm a month is acceptable, small leaks are missed more.
6. **Leak alerts**: one open at a time; an episode that overlaps an existing alert (open or resolved) never
   creates another. Auto-resolved after 24 quiet hours *in which a leak could be seen* (tank > 5 %, no supply).
7. **Overflow rule as specified (level within max(15 mm, 1.5 % of height) of full for > 1 h during a detected
   supply event)**. Limitation found while testing: with a level sensor only, a float valve that closed normally
   and one stuck open look the same (full level while water arrives). Surface noise during those periods did not
   separate them in the simulator either. So the alert fires every water day on which the tank fills, and its
   message asks the user to check whether the overflow pipe is running. A flow or overflow-pipe sensor would fix
   this (future work). One overflow alert per supply event; auto-resolved 6 h after the level leaves the maximum.
8. **low_water** opens when fill < 15 % (critical) or the forecast says the water runs out before the next supply
   (warning); it resolves at ≥ 20 % with no run-out forecast (hysteresis). **device_offline**: no upload for 60 min,
   resolves on the next upload. **low_battery**: newest battery reading < 3400 mV, resolves at ≥ 3500 mV.
9. **Supply events** = runs of hours whose cleaned level rose > 3 % of capacity; re-detection updates the
   overlapping event instead of inserting a new one; an event still rising at `now` has `end_ts = NULL`.

## Phase 4: frontend

1. **Charts run left-to-right in both languages** (time axis), inside a `dir="ltr"` box; the rest of the page
   flips with `<html dir>`. Layout uses Tailwind logical classes (`ms-`, `me-`, `start`, `end`) so RTL needs no
   separate CSS.
2. **Dates are always shown in Asia/Amman time with Latin digits** (`ar-JO-u-nu-latn`), which is how most
   Jordanian apps show numbers.
3. **Language**: Arabic by default; the switch is saved on the user profile (`PATCH /auth/me`) and in
   `localStorage`; the profile wins after login.
4. **Research page** reads link statistics from `GET /research/devices` (delivery rate = stored / expected
   readings from the median interval; gaps = timestamp holes > 3 intervals; outage = run of readings uploaded
   > 10 min late) and metric tables from `GET /research/model-metrics` (CSV files in `results/`).
5. **Frontend in Docker runs the Vite dev server** (with the `/api` proxy to the backend). A production build
   (`npm run build`) works too; serving it behind nginx is left for deployment.
6. Checked: `npm run build` passes; the demo dashboard shows the gauge, forecast, alerts, history with shaded
   supply periods and device status; no horizontal overflow at 375 px on Dashboard, Setup and Research.

## Phase 5: AI chatbot

1. **One provider interface** (`backend/app/chat/providers.py`): `anthropic` (default, official SDK, streaming manual
   tool loop, model `claude-opus-5-5` unless `LLM_MODEL` says otherwise, effort `low` for short chat answers,
   server-side refusal fallback `fallbacks: "default"` on models that support it), `openai` (Chat Completions;
   also any OpenAI-compatible server through `LLM_BASE_URL`), and `mock` (offline keyword router). Switch with
   `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` in `.env`.
2. **Streaming = Server-Sent Events over POST** (`text/event-stream`, events `tool` / `text` / `error` / `done`),
   read in the browser with `fetch` + a stream reader (EventSource cannot POST or send the auth header).
3. **Data isolation**: the toolbox is created with the logged-in user's id; no tool takes a user id, and a
   `tank_group_id` argument is checked against the user's own groups. Tool arguments are validated against the
   tool schema before running; tool errors go back to the model as error results.
4. **Conversations**: each turn saves the user message and the assistant message with its tool calls (name,
   arguments, result JSON) in `chat_messages`; the last 10 turns are sent as context. `DELETE /chat/history`
   starts over.
5. **Knowledge base**: 6 Arabic guides in `docs/knowledge/`, split on `##` headings (34 chunks), embedded with
   `paraphrase-multilingual-MiniLM-L12-v2` through **fastembed** (ONNX, no PyTorch, ~220 MB download once).
   Stored in `knowledge_chunks.embedding` as **pgvector `vector(384)` with an HNSW cosine index** when the
   server has pgvector (docker image), otherwise as a float array ranked in Python (this dev machine's
   PostgreSQL has no pgvector). The table is (re)built by `scripts/index_knowledge.py` or automatically on the
   first search. With the real model, the right guide ranks first for all 6 test questions in dialect, MSA and
   English. Tests use an offline character-n-gram hashing embedder.
6. **Chat evaluation** (`backend/tests/chat_eval.jsonl`, `backend/scripts/chat_eval.py`): 40 questions
   (20 Jordanian, 10 MSA, 10 English; 7 out of scope, 1 drinking-water safety). "No invented numbers" = every
   number in the answer must match (±1 or ±2 %) a number in a tool result or the question, also allowing
   hours↔days and fraction↔percent conversions.
7. **No LLM API key was available while building**, so the eval was run with the `mock` provider only. The
   mock's keywords were written while looking at the eval questions, so its score (100 % tool selection) is a
   check that the pipeline works, not a measure of a real model. Run
   `python scripts/chat_eval.py --provider anthropic` with a key to get the real numbers.
