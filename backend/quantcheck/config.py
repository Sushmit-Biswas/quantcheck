"""Application configuration for QuantCheck FastAPI & DB services."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_RESOURCES_DIR = (
    Path("/app/resources")
    if Path("/app/resources").exists()
    else (_REPO_ROOT / "resources")
)


class Settings(BaseSettings):
    """QuantCheck runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "QuantCheck"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    DATABASE_URL: str = "sqlite+pysqlite:///./quantcheck_dev.db"
    QUANTCHECK_RESOURCES_DIR: str = str(_DEFAULT_RESOURCES_DIR)
    SANDBOX_TIMEOUT_S: float = 30.0
    SANDBOX_MEMORY_MB: int = 1024
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost",
        "http://127.0.0.1",
    ]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        return ["http://localhost:5173"]

    @property
    def resources_path(self) -> Path:
        env_override = os.environ.get("QUANTCHECK_RESOURCES_DIR")
        raw = env_override if env_override else self.QUANTCHECK_RESOURCES_DIR
        return Path(raw).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


settings = get_settings()
