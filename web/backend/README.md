# Backend

FastAPI + PostgreSQL server for Khazzan. See "Run the web app" in the main README.

```
app/
  api/          routers: devices (ESP32 uploads), auth, setup, data, research, chat
  services/     ingest (the one insert path for readings), queries (history, status, usage)
  jobs/         APScheduler: supply detection, forecast, leak detection, alert rules, live demo replay
  chat/         LLM providers, user-scoped tools, knowledge base (embeddings), system prompt
  ml_bridge.py  imports ml/ and loads models/ (never copies the ML code)
alembic/        migrations (0001 schema, 0002 knowledge base)
scripts/        seed_demo.py, index_knowledge.py, chat_eval.py
tests/          pytest (real PostgreSQL via TEST_DATABASE_URL) + chat_eval.jsonl
```
