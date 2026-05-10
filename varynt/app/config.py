from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings

_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    groq_api_key: str
    api_secret_key: str = "dev-secret-change-in-prod"
    database_url: str = f"sqlite+aiosqlite:///{_ROOT / 'leads.db'}"
    redis_url: str = "redis://127.0.0.1:6379"
    rate_limit_per_minute: int = 30
    environment: str = "development"

    groq_model: str = "llama3-8b-8192"

    response_cache_ttl: int = 60 * 60 * 6  # 6h
    dedup_ttl: int = 60 * 5                # 5min

    hot_threshold: float = 70.0
    warm_threshold: float = 40.0

    model_config = {"env_file": str(_ROOT / ".env")}


@lru_cache
def get_settings() -> Settings:
    return Settings()
