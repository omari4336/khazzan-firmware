# Build context is the khazzan/ folder (see docker-compose.yml): the backend imports simulator/ and ml/.
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend/requirements-chat.txt backend/requirements-chat.txt
RUN pip install -r backend/requirements-chat.txt

COPY simulator/ simulator/
RUN pip install -e simulator
COPY ml/ ml/
COPY docs/ docs/
COPY backend/ backend/

WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
