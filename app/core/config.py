"""Application settings, loaded from environment variables (prefix EC_).

No secret has a default value: the process refuses to start if one is missing.
"""

from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, RedisDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EC_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    log_level: str = "INFO"
    database_url: PostgresDsn
    redis_url: RedisDsn
    cors_origins: list[str] = []

    # Ed25519 private key (PEM, PKCS8) used to sign access tokens (SDD ADR-11).
    jwt_private_key: SecretStr
    jwt_issuer: str = "enterprise-connect"
    access_token_ttl_seconds: int = 900
    ws_ticket_ttl_seconds: int = 30

    # LiveKit (SDD ADR-14). The secret stays on the server; clients only get tokens.
    livekit_url: str
    livekit_api_key: str
    livekit_api_secret: SecretStr
    livekit_token_ttl_seconds: int = 600

    # Calls (Phase 0): how long an invite rings before it ends as no_answer.
    call_ring_seconds: int = 45

    # Apple Push Notification service, VoIP pushes (SDD ADR-15). All optional: when the
    # key is not set, iOS call pushes are not sent and the reason is logged.
    apns_key_p8: SecretStr | None = None  # contents of AuthKey_XXXX.p8
    apns_key_id: str | None = None
    apns_team_id: str | None = None
    apns_bundle_id: str | None = None  # VoIP topic is "<bundle id>.voip"

    # Firebase Cloud Messaging HTTP v1: the service-account JSON, as one string.
    fcm_service_account_json: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
