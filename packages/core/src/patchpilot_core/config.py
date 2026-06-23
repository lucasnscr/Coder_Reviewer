from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_ENV: str = "local"
    DATABASE_URL: str = "sqlite:///./patchpilot-local.db"
    REDIS_URL: str = "memory://local"
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    WEB_ORIGIN: str = "http://localhost:4173"
    WORKSPACE_ROOT: str = "./workspaces"
    GIT_AUTHOR_NAME: str = "PatchPilot"
    GIT_AUTHOR_EMAIL: str = "patchpilot@example.com"
    WORKER_POLL_SECONDS: int = 2
    REVIEW_MAX_DIFF_CHARS: int = 24000
    EXECUTION_MAX_CONTEXT_CHARS: int = 24000

    @property
    def workspace_root(self) -> Path:
        return Path(self.WORKSPACE_ROOT).expanduser().resolve()


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    config = AppConfig()
    config.workspace_root.mkdir(parents=True, exist_ok=True)
    return config
