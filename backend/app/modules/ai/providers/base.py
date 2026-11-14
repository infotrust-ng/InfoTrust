from typing import Protocol
from ..schemas import TextInput, ModelTriage

class ProviderError(RuntimeError):
    """Sanitized execution failure, never a verification label."""
    def __init__(self, code: str, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)

class TextProvider(Protocol):
    provider: str
    model: str
    model_version: str | None
    mock: bool
    def triage(self, request: TextInput) -> ModelTriage: ...
