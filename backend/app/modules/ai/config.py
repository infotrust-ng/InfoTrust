from __future__ import annotations

import warnings

from pydantic import Field, SecretStr

from .schemas import Contract

# Models documented as shut down/retired by Google (cannot be used)
KNOWN_RETIRED_MODELS: frozenset[str] = frozenset(
    {
        "gemini-1.5-pro",
        "gemini-1.5-flash",
        "gemini-1.0-pro",
    }
)


class GeminiConfig(Contract):
    api_key: SecretStr
    model: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    timeout_seconds: float = Field(default=10, gt=0, le=60, allow_inf_nan=False)
    max_output_tokens: int = Field(default=4096, ge=256, le=8192)
    max_response_bytes: int = Field(default=131072, ge=1024, le=1048576)

    @property
    def is_retired(self) -> bool:
        """Check if the configured model is a known retired Gemini model ID."""
        return self.model in KNOWN_RETIRED_MODELS

    def check_deprecation(self) -> None:
        """Emit a warning if the configured model is known to be retired."""
        if self.is_retired:
            warnings.warn(
                f"Configured Gemini model '{self.model}' was shut down by Google. "
                "Update GEMINI_MODEL to a supported model family.",
                DeprecationWarning,
                stacklevel=2,
            )

    @classmethod
    def from_env(cls) -> GeminiConfig:
        import os
        return cls(api_key=os.environ["GEMINI_API_KEY"], model=os.environ["GEMINI_MODEL"])


JEV_DEFAULT_ENDPOINT = "https://api.typesafe.ai/v1/systemone"
# Versioned ID (docs.typesafe.ai/models, 2026-11-18). Aliases such as ``jev-latest``
# move between releases and silently invalidate tuned thresholds.
JEV_DEFAULT_MODEL = "jev-1.14.0"
_TRUTHY = frozenset({"1", "true", "yes", "on"})


class JEVConfig(Contract):
    """Live TypeSafe System One settings. There is deliberately no mock switch.

    Mock providers exist for tests and offline evaluation only and must be
    constructed explicitly in code. A disabled or unconfigured JEV produces a
    typed unavailable result, never a synthesised verdict.
    """

    enabled: bool = False
    api_key: SecretStr = Field(default=SecretStr(""))
    endpoint: str = Field(default=JEV_DEFAULT_ENDPOINT, pattern=r"^https://[^\s]+$")
    model: str = Field(default=JEV_DEFAULT_MODEL, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    timeout_seconds: float = Field(default=5.0, gt=0, le=30, allow_inf_nan=False)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_retry_after_seconds: float = Field(default=2.0, ge=0, le=10, allow_inf_nan=False)
    max_response_bytes: int = Field(default=262144, ge=1024, le=1048576)
    # Client-side guard mirroring the vendor's 32 MiB body rule; kept conservative.
    max_request_bytes: int = Field(default=1048576, ge=1024, le=8388608)
    # Per-process concurrency cap; a fleet-wide quota remains the backend's job.
    max_concurrency: int = Field(default=8, ge=1, le=128)
    acquire_timeout_seconds: float = Field(default=2.0, ge=0.1, le=10.0, allow_inf_nan=False)

    @property
    def has_credentials(self) -> bool:
        return bool(self.api_key.get_secret_value().strip())

    @property
    def is_usable(self) -> bool:
        return self.enabled and self.has_credentials

    @classmethod
    def from_env(cls) -> JEVConfig:
        """Read the backend's ``JEV_*`` names; ``TYPESAFE_API_KEY`` is the SDK's name."""
        import os

        key = os.environ.get("JEV_API_KEY", "").strip() or os.environ.get(
            "TYPESAFE_API_KEY", ""
        ).strip()
        return cls(
            enabled=os.environ.get("JEV_ENABLED", "false").strip().lower() in _TRUTHY,
            api_key=SecretStr(key),
            endpoint=os.environ.get("JEV_ENDPOINT", "").strip() or JEV_DEFAULT_ENDPOINT,
            model=os.environ.get("JEV_MODEL", "").strip() or JEV_DEFAULT_MODEL,
        )
