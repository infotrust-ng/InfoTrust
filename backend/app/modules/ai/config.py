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
