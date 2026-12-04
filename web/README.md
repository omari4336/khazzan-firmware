# Khazzan

Smart monitoring for rooftop water tanks under intermittent (weekly) water supply.
An ultrasonic sensor on the tank reports the water level over Wi-Fi or 4G. A server
stores the readings, ML models forecast when the tank will run dry and detect leaks,
and a Telegram agent answers the family in Arabic.

## Folders

| Folder | What is in it |
|---|---|
| `simulator/` | `khazzan_sim` package: realistic virtual tank data with ground-truth labels, so ML work can start before the hardware is ready. See [simulator/README.md](simulator/README.md). |
| `ml/` | Feature engineering, model training (forecast, leak detection) and evaluation. |
| `firmware/` | ESP32 code (Device A: Wi-Fi, Device B: 4G A7670). |
| `backend/` | FastAPI + PostgreSQL server: device API, user API, background jobs (forecast, leaks, alerts), chatbot. |
| `frontend/` | React web app (Arabic RTL / English). |
| `docs/` | `api.md` (device API for the firmware), `decisions.md`, `knowledge/` (chatbot guides). |
| `agent/` | Telegram AI agent (Arabic, tool calling). |
| `data/` | Generated and real data (not in git): `sim/`, `sim_train/`, `sim_test/`, `real/`. |
| `models/` | Saved trained models (not in git). |
| `results/` | Plots and metric tables for the report (in git). |

## Setup

Run everything from this folder (`khazzan/`):

```bat
pip install -r requirements.txt
python -m pytest -q simulator/tests
```

`requirements.txt` installs the simulator in editable mode (`pip install -e simulator`),
so `import khazzan_sim` works from `ml/` and from anywhere.

## Data rule

| Data | Used by |
|---|---|
| `data/sim_train` | training (`ml/train_forecast.py`, `ml/train_leak.py`) |
| `data/sim_test` | final scoring only (`ml/evaluate.py`) |
| `data/real` | final scoring only (`ml/evaluate.py`) |

Split by household, never by rows. The training scripts refuse any data path
containing `sim_test` or `real`, or any folder named like `*_test`.

```bat
python -m khazzan_sim generate --households 200 --days 90 --seed 7 --id-prefix tr --format parquet --out data/sim_train
python -m khazzan_sim generate --households 50 --days 90 --seed 999 --id-prefix te --format parquet --out data/sim_test
python ml/train_forecast.py --train data/sim_train --seed 1 --out models
python ml/learning_curve.py
python ml/evaluate.py --model models/forecast_lgbm_best.pkl --test data/sim_test
python ml/evaluate_live.py          # ideal vs live Wi-Fi / 4G (received_at <= t)
python ml/forecast_per_house.py     # which test houses are hardest and why

:: leak detection (RQ2)
python ml/make_leak_sweep.py        # data/sim_leak_train (200) + data/sim_leak_test (50)
python ml/train_leak.py             # 3 detectors, thresholds tuned on validation houses
python ml/evaluate_leak.py          # metrics, detection vs size, live mode, scenario replay
python -m pytest -q ml/tests
```

Features are built once per dataset and cached in `data/features/<dataset>.parquet`
(delete the file or pass `--rebuild-features` after regenerating data).

## Run the web app

Needs Docker Desktop. From this folder (`khazzan/`):

```bat
copy .env.example .env
:: edit .env: change the passwords and JWT_SECRET; put your LLM key in LLM_API_KEY
:: (or set LLM_PROVIDER=mock to try the chat without a key)
docker compose up --build -d
docker compose exec backend python scripts/seed_demo.py
```

`seed_demo.py` creates the demo account (3 homes, 30 days of simulated readings with a leak, a stuck float
valve and a tank running low) and replays the background jobs over that history (~2 minutes). It prints the
demo device tokens once. Run it again any time to reset the demo.

| What | URL | Login |
|---|---|---|
| Web app | http://localhost:5173 | `demo@khazzan.app` / `demo1234` |
| API docs (Swagger) | http://localhost:8000/docs | "Authorize" with a token from `POST /api/v1/auth/login` |
| pgAdmin | http://localhost:5050 | `PGADMIN_DEFAULT_EMAIL` / `PGADMIN_DEFAULT_PASSWORD` from `.env`; open the "Khazzan (docker)" server and type `POSTGRES_PASSWORD` |
| PostgreSQL | localhost:5434 | `POSTGRES_USER` / `POSTGRES_PASSWORD` |

The trained models in `models/` and the tables in `results/` are mounted into the backend container
(`forecast_lgbm_best.pkl`, `leak_lightgbm.pkl`); without them the jobs fall back to simple rules and log it.
The chatbot downloads its embedding model (~220 MB) on the first knowledge-base question.

Optional:

```bat
:: feed the demo homes with new simulated readings in real time: set LIVE_REPLAY_ENABLED=true in .env, then
docker compose up -d backend
:: rebuild the chatbot knowledge base after editing docs/knowledge/*.md
docker compose exec backend python scripts/index_knowledge.py
:: chatbot evaluation (40 questions) for the provider in .env, or --provider mock
docker compose exec backend python scripts/chat_eval.py
```

### Without Docker (development)

```bat
cd backend
python -m venv --system-site-packages .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-chat.txt
:: DATABASE_URL in ..\.env must point at a PostgreSQL you can use (pgvector optional)
.venv\Scripts\alembic upgrade head
.venv\Scripts\python scripts\seed_demo.py
.venv\Scripts\uvicorn app.main:app --port 8000
:: tests need an empty PostgreSQL database that may be wiped:
set TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5544/khazzan_test
.venv\Scripts\python -m pytest

cd ..\frontend
npm install
npm run dev        :: http://localhost:5173, /api is proxied to http://localhost:8000
```

The device upload format for the ESP32 is in [docs/api.md](docs/api.md); design choices are in
[docs/decisions.md](docs/decisions.md).
