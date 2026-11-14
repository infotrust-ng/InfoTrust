from pydantic import Field, SecretStr
from .schemas import Contract

class GeminiConfig(Contract):
    api_key: SecretStr
    model: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    timeout_seconds: float = Field(default=10, gt=0, le=60, allow_inf_nan=False)
    max_output_tokens: int = Field(default=4096, ge=256, le=8192)
    max_response_bytes: int = Field(default=131072, ge=1024, le=1048576)

    @classmethod
    def from_env(cls):
        import os
        return cls(api_key=os.environ["GEMINI_API_KEY"], model=os.environ["GEMINI_MODEL"])
