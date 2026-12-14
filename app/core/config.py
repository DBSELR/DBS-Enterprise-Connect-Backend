"""Application settings, loaded from environment variables (prefix EC_).

No secret has a default value: the process refuses to start if one is missing.
"""

from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EC_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    log_level: str = "INFO"
    database_url: PostgresDsn
    redis_url: RedisDsn
    cors_origins: list[str] = []


@lru_cache
def get_settings() -> Settings:
    return Settings()
