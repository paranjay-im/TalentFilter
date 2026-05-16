import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent.parent


class Settings(BaseSettings):
    # App
    APP_NAME: str = "TalentFilter"
    DEBUG: bool = True
    API_KEY: str = "dev-api-key-change-me"

    # Paths
    DATA_DIR: Path = PROJECT_ROOT / "data"
    UPLOADS_DIR: Path = DATA_DIR / "uploads"
    LOGS_DIR: Path = DATA_DIR / "logs"
    DB_PATH: Path = DATA_DIR / "db.sqlite"

    # Database
    DATABASE_URL: str = f"sqlite:///{DATA_DIR / 'db.sqlite'}"

    # Redis / Celery
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"

    # Anthropic / Claude
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_BASE_URL: str = "https://api.anthropic.com"
    ANTHROPIC_DEFAULT_MODEL: str = "anthropic/claude-haiku-4-5"
    ANTHROPIC_MAX_RETRIES: int = 2
    ANTHROPIC_TIMEOUT: int = 120

    # Pipeline
    REDACT_PII: bool = True
    MAX_FILE_SIZE_MB: int = 5
    MAX_RESUMES_PER_JOB: int = 20
    CELERY_TASK_CONCURRENCY: int = 3

    class Config:
        env_file = PROJECT_ROOT / ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    # Ensure directories exist
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    settings.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    settings.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    return settings
