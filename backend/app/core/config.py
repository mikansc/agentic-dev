from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration, loaded from environment variables prefixed with AGENTIC_."""

    model_config = SettingsConfigDict(env_prefix="AGENTIC_", env_file=".env", extra="ignore")

    app_name: str = "Agentic Dev Control Plane"
    database_url: str = "postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_dev"
    database_echo: bool = False
    # A runner that sends no message (heartbeat or otherwise) within this window is considered gone.
    heartbeat_timeout_seconds: float = 30.0
    heartbeat_check_interval_seconds: float = 5.0
    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
