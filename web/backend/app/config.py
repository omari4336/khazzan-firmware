"""App settings, read from environment variables or the khazzan/.env file."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent          # khazzan/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://khazzan:khazzan@localhost:5432/khazzan"

    jwt_secret: str = "change-me"
    jwt_expire_minutes: int = 60 * 24 * 7
    cors_origins: str = "http://localhost:5173"

    # local time of the households (the ML features use local hour / weekday)
    app_timezone: str = "Asia/Amman"

    # folders shared with the ML work
    ml_dir: Path = REPO_DIR / "ml"
    models_dir: Path = REPO_DIR / "models"
    results_dir: Path = REPO_DIR / "results"
    knowledge_dir: Path = REPO_DIR / "docs" / "knowledge"

    # background jobs
    scheduler_enabled: bool = True
    job_interval_minutes: int = 15
    live_replay_enabled: bool = False
    live_replay_interval_seconds: int = 300
    demo_replay_dir: Path = BACKEND_DIR / "var" / "demo_replay"

    # chat (Phase 5)
    llm_provider: str = "mock"            # anthropic | openai | mock
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""                # for OpenAI-compatible servers (Groq, Ollama, ...)
    llm_reasoning_effort: str = ""        # openai only; empty = not sent (OpenAI reasoning models need "none")
    embedding_provider: str = "hashing"   # fastembed | openai | hashing
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_api_key: str = ""

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
