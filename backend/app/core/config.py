from functools import lru_cache
import warnings

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.modules.ai.config import KNOWN_RETIRED_MODELS


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://election:election@localhost:5432/election"
    redis_url: str = "redis://localhost:6379/0"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_bucket: str = "election-private"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    jwt_issuer: str | None = None
    jwt_audience: str = "election-api"
    jwt_jwks_url: str | None = None
    jwt_dev_secret: str = ""
    enable_dev_auth: bool = False
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    private_upload_retention_days: int = Field(default=30, gt=0)
    ai_text_triage_enabled: bool = False
    ai_mock_mode: bool = False
    assessment_provider: str = "gemini"
    jev_enabled: bool = False
    jev_endpoint: str = ""
    jev_api_key: str = ""
    jev_version: str = "jev-system-one-v1"
    jev_model: str = "jev-system-one-v1"
    gemini_api_key: str = ""
    gemini_model: str = Field(default="gemini-2.0-flash", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    # Browser voice: model locked into each Gemini Live ephemeral token, per-IP token budget,
    # and how many trusted proxies (Render's load balancer = 1) append to X-Forwarded-For.
    gemini_live_model: str = Field(default="gemini-3.8-live", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    voice_token_hourly_limit: int = Field(default=10, ge=1, le=1000)
    trusted_proxy_hops: int = Field(default=1, ge=0, le=5)
    blockchain_rpc_url: str = "https://sepolia-rollup.arbitrum.io/rpc"
    blockchain_chain_id: int = 421614
    blockchain_contract_address: str = "0x244353C23f4922D174E6D95995021dc103ff7F5a"
    cors_origins: str = "https://infotrust.ng,https://www.infotrust.ng,http://localhost:5173"
    cors_origin_regex: str | None = r"^https://([a-zA-Z0-9-]+\.)?vercel\.app$"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Ensure PostgreSQL URLs from PaaS providers (e.g. Render) use psycopg v3."""
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return "postgresql+psycopg://" + value[len("postgres://"):]
            if value.startswith("postgresql://"):
                return "postgresql+psycopg://" + value[len("postgresql://"):]
        return value

    def parsed_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_auth(self) -> "Settings":
        if self.app_env == "production" and self.enable_dev_auth:
            raise ValueError("development authentication is forbidden in production")
        if self.enable_dev_auth and not self.jwt_dev_secret:
            raise ValueError("JWT_DEV_SECRET is required for development authentication")
        if not self.jwt_jwks_url and not self.enable_dev_auth:
            raise ValueError("JWT_JWKS_URL is required when development authentication is disabled")
        if self.jwt_jwks_url and not self.jwt_issuer:
            raise ValueError("JWT_ISSUER is required with JWT_JWKS_URL")
        if self.ai_text_triage_enabled and not self.gemini_api_key.strip():
            raise ValueError("GEMINI_API_KEY is required when AI text triage is enabled")
        if self.gemini_model in KNOWN_RETIRED_MODELS:
            if self.ai_text_triage_enabled:
                raise ValueError(
                    f"Configured GEMINI_MODEL '{self.gemini_model}' was shut down by Google and cannot be used when AI triage is enabled"
                )
            warnings.warn(
                f"Configured GEMINI_MODEL '{self.gemini_model}' was shut down by Google. Update to a supported model family.",
                DeprecationWarning,
                stacklevel=2,
            )
        if self.app_env == "production" and self.ai_mock_mode:
            raise ValueError("AI_MOCK_MODE cannot be enabled in production; production must fail safely rather than serving mock assessments")
        if self.assessment_provider.lower() == "jev" and not self.jev_enabled:
            raise ValueError("ASSESSMENT_PROVIDER cannot be 'jev' when JEV_ENABLED is false; JEV must remain disabled until approved and live-tested")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
